"""The fields (rubrikker) of SKAT's forskuds- and årsopgørelse for shares and securities, filled from the tax
estimate's own rows (no second calculation): each realised sale, dividend and lager amount goes in one field by its
tax class, the country of its ISIN (DK or not) and whether the account is a Danish depot. Pure: rows in, fields out.

Every security the radar holds is listed (traded on a regulated market or an MTF), so the fields for unlisted shares,
advisers' commissions and old losses are never filled: they are named as not in the radar, not 0. A field whose
part can't be placed or valued (no ISIN, no depot said, the withholding tax not entered, a gain unknown) is missing
(None) with the reason, never a partial sum; a field nothing goes in is 0. An estimate, not tax advice."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from dataclasses import field as _field

SHARE_DIV_CLASSES = ("stock", "pl_fund", "dk_distributing")   # dividends that are share income
REALISED_CLASSES = ("stock", "dk_distributing")              # taxed on realisation

# (field, section, label): the order and wording of the form, shortened
FIELDS: tuple[tuple[str, str, str], ...] = (
    ("501", "dk_withheld", "Udbytte af danske noterede aktier og fonde i dansk depot (før udbytteskat)"),
    ("505", "dk_withheld", "Udbytte af danske noterede aktier og fonde, ikke i felt 501 (før udbytteskat)"),
    ("310", "dk_withheld", "Udbytte af danske unoterede aktier i dansk depot"),
    ("316", "dk_withheld", "Udbytte af danske unoterede aktier og fra kontoførende investeringsforeninger"),
    ("502", "dk_not_withheld", "Gevinst/tab på danske noterede aktier og fonde med realisation (tab med minus)"),
    ("624", "dk_not_withheld", "Udbytte uden udbytteskat og provisioner videregivet gennem rådgiver"),
    ("312", "dk_not_withheld", "Gevinst/tab på danske unoterede aktier"),
    ("345", "dk_not_withheld", "Gevinst/tab på danske aktiebaserede investeringsselskaber, lager (tab med minus)"),
    ("509", "foreign_withheld", "Udbytte af udenlandske noterede aktier og fonde i dansk depot (før udbytteskat)"),
    ("503", "foreign_withheld", "Udbytte af udenlandske noterede aktier og fonde, ikke i felt 509 (før udbytteskat)"),
    ("313", "foreign_withheld", "Udbytte af udenlandske unoterede aktier uden for dansk depot"),
    ("540", "foreign_tax", "Udenlandsk udbytteskat på aktierne i felt 509"),
    ("539", "foreign_tax", "Udenlandsk udbytteskat på aktier uden for dansk depot"),
    ("504", "foreign_not_withheld", "Gevinst/tab på udenlandske noterede aktier (tab med minus)"),
    ("314", "foreign_not_withheld", "Gevinst/tab på udenlandske unoterede aktier og beviser"),
    ("375", "foreign_not_withheld", "Gevinst/tab på udenlandske aktiebaserede investeringsselskaber, lager (tab med minus)"),
    ("849", "losses", "Fremført tab på noterede aktier fra tidligere år"),
    ("890", "losses", "Fremført tab 2002-2005 på unoterede aktier og visse beviser"),
)
NOT_TRACKED = {"310", "316", "624", "312", "313", "314", "890"}
NOT_TRACKED_WHY = "not in the radar: it holds only listed securities and no adviser commissions or old losses"


@dataclass
class Field:
    field: str
    section: str
    label: str
    amount: float | None = 0.0
    status: str = "ok"                       # ok | missing | not_tracked
    parts: list[dict] = _field(default_factory=list)
    missing: list[str] = _field(default_factory=list)


@dataclass
class Placement:
    fields: list[Field]
    capital: dict                            # funds off the positive list: capital income, not in these fields
    elsewhere: list[dict]                    # amounts that go in a field outside this section (named, not summed)
    actions: list[dict]                      # what to enter so a missing field gets an amount


def _country(isin: str | None) -> str | None:
    return str(isin)[:2].upper() if isin else None


def _isin_action(sym: str) -> dict:
    return {"kind": "isin_missing", "severity": "blocks", "symbol": sym,
            "message": f"{sym}: enter its ISIN, so its fields on the forskuds- and årsopgørelse can be told (Danish "
                       "or foreign)"}


class _Board:
    """The fields being filled, what goes outside them and what to do."""

    def __init__(self, isins: Mapping[str, str | None], depots: Mapping[int, str | None],
                 countries_503: Iterable[str] | None):
        self.out = {f: Field(f, s, label) for f, s, label in FIELDS}
        for k in NOT_TRACKED:
            self.out[k].amount, self.out[k].status = None, "not_tracked"
        self.isins, self.depots = isins, depots
        self.special = set(countries_503) if countries_503 is not None else None
        self.capital: dict = {"amount": 0.0, "parts": [], "missing": []}
        self.elsewhere: list[dict] = []
        self.actions: list[dict] = []

    def put(self, fs: list[str], part: dict, value: float | None, why: list[str]) -> None:
        """Add `value` to the one field in `fs`; with several candidates (or no value) every one is missing."""
        if len(fs) == 1 and value is not None:
            f = self.out[fs[0]]
            f.parts.append(part | {"amount": value})
            if f.amount is not None:
                f.amount += value
            return
        for k in fs:
            f = self.out[k]
            f.amount, f.status = None, "missing"
            f.parts.append(part | {"amount": value})
            f.missing += [w for w in why if w not in f.missing]

    def to_capital(self, part: dict, value: float | None, why: str) -> None:
        self.capital["parts"].append(part | {"amount": value})
        if value is None:
            self.capital["amount"] = None
            self.capital["missing"].append(why)
        elif self.capital["amount"] is not None:
            self.capital["amount"] += value

    def country(self, sym: str, danish: bool = False) -> tuple[str | None, list[str]]:
        """DK, another ISIN country, or None (with the reason, and the action) when the ISIN is missing."""
        c = "DK" if danish else _country(self.isins.get(sym))
        if c is not None:
            return c, []
        self.actions.append(_isin_action(sym))
        return None, [f"{sym}: no ISIN, so it can't be told whether it is Danish"]

    def depot(self, pid: int | None) -> tuple[str | None, list[str]]:
        d = self.depots.get(pid) if pid is not None else None
        if d is not None:
            return d, []
        self.actions.append({"kind": "depot_missing", "severity": "blocks", "portfolio_id": pid,
                             "message": "Set whether the account is a Danish depot, so its dividends can be placed "
                                        "in fields 501/505 and 509/503"})
        return None, ["an account's depot isn't set (Danish or foreign)"]

    def sale(self, s: dict) -> None:
        if s.get("tax_class") not in REALISED_CLASSES:
            return
        part = {"symbol": s["symbol"], "portfolio_id": s.get("portfolio_id"), "kind": "realised",
                "date": s.get("date")}
        c, why = self.country(s["symbol"], s["tax_class"] == "dk_distributing")
        if s.get("gain") is None:
            why.append(f"{s['symbol']} sold {s.get('date')}: the gain is unknown")
        self.put(["502"] if c == "DK" else ["504"] if c else ["502", "504"], part, s.get("gain"), why)

    def lager(self, x: dict) -> None:
        part = {"symbol": x["symbol"], "portfolio_id": x.get("portfolio_id"), "kind": "lager"}
        if x.get("tax_class") == "fund":
            self.to_capital(part, x.get("gain"), f"{x['symbol']}: lager unknown")
            return
        if x.get("tax_class") != "pl_fund":
            return
        c, why = self.country(x["symbol"])
        if x.get("gain") is None:
            why.append(f"{x['symbol']}: lager unknown")
        self.put(["345"] if c == "DK" else ["375"] if c else ["345", "375"], part, x.get("gain"), why)

    def dividend(self, d: dict, unbooked: bool = False) -> bool:
        """Place one dividend before the tax withheld (and that tax); False when the tax withheld isn't entered.
        An `unbooked` one (the prices show it, no row does) makes its fields missing."""
        sym, k = d["symbol"], d.get("tax_class")
        part = {"symbol": sym, "portfolio_id": d.get("portfolio_id"), "kind": "dividend", "date": d.get("date")}
        wh = None if unbooked else d.get("withholding_tax")
        gross = None if wh is None else float(d["amount"]) + float(wh)
        if k == "fund":
            self.to_capital(part, gross, f"{sym} dividend {d.get('date')}: " + (
                "not booked" if unbooked else "the tax withheld isn't entered"))
            return wh is not None or unbooked
        if k not in SHARE_DIV_CLASSES:
            return True
        c, why = self.country(sym, k == "dk_distributing")
        depot, why2 = self.depot(d.get("portfolio_id"))
        why += why2
        if unbooked:
            why.append(f"{sym} went ex-dividend {d.get('date')} while held, but no dividend is booked")
        elif wh is None:
            why.append(f"{sym} dividend {d.get('date')}: the tax withheld isn't entered, so the amount before tax "
                       "isn't known")
        if c == "DK":
            self.put(["501"] if depot == "dk" else ["505"] if depot == "foreign" else ["501", "505"], part, gross, why)
        elif c is None:
            self.put(["501", "505", "509", "503", "540", "539"], part, gross, why)
        elif depot == "dk" and self.special is None:
            self.put(["509", "503", "540"], part, gross,
                     [*why, "the field 503 country list isn't verified in config/tax_dk.yaml"])
        elif depot == "dk" and c in (self.special or set()):
            self.put(["503"], part, gross, why)
            self.elsewhere.append(part | {"amount": wh, "what": "withholding tax",
                                          "note": f"{c}: the dividend goes in 503; the tax withheld is entered "
                                                  "elsewhere (see the field's help on skat.dk)"})
        else:
            div_f, tax_f = (["509"], ["540"]) if depot == "dk" else (["503"], ["539"]) if depot == "foreign" \
                else (["509", "503"], ["540", "539"])
            self.put(div_f, part, gross, why)
            self.put(tax_f, part | {"kind": "withholding"}, None if wh is None else float(wh), why)
        return wh is not None or unbooked

    def carried_in(self, listed_loss_in: float | None) -> None:
        f = self.out["849"]
        f.amount = listed_loss_in
        if listed_loss_in is None:
            f.status = "missing"
            f.missing.append("what is carried in is unknown: enter it under Losses carried in")
        elif listed_loss_in:
            f.parts.append({"kind": "carried_in", "amount": listed_loss_in})


def place(sales: Iterable[dict], dividends: Iterable[dict], lager: Iterable[dict], listed_loss_in: float | None, *,
          isins: Mapping[str, str | None], depots: Mapping[int, str | None],
          countries_503: Iterable[str] | None, unbooked: Iterable[dict] = ()) -> Placement:
    """The fields for one person and year from the estimate's rows: `sales` (symbol, portfolio_id, gain,
    tax_class), `dividends` (symbol, portfolio_id, amount credited, withholding_tax or None, tax_class), `lager`
    (symbol, portfolio_id, gain, tax_class) and the listed-share loss carried in (None: unknown). `isins` gives each
    symbol's ISIN, `depots` each account's depot (dk, foreign or None), `countries_503` the ISIN countries whose
    dividends go in 503 (None: the list isn't verified, so a foreign dividend in a Danish depot can't be placed);
    `unbooked` the dividends the prices show were paid while no row is booked (their fields are missing)."""
    b = _Board(isins, depots, countries_503)
    for s in sales:
        b.sale(s)
    for x in lager:
        b.lager(x)
    unentered = sum(not b.dividend(d) for d in dividends)
    for u in unbooked:
        b.dividend(u, unbooked=True)
    if unentered:
        b.actions.append({"kind": "withholding_missing", "severity": "blocks",
                          "message": f"{unentered} dividend(s) have no tax withheld entered: enter it from the "
                                     "broker's dividend note (0 if none was withheld), so fields 501/509/540 get an "
                                     "amount"})
    b.carried_in(listed_loss_in)
    for f in b.out.values():
        if f.amount is not None:
            f.amount = round(f.amount, 2)
    return Placement([b.out[k] for k, _, _ in FIELDS], b.capital, b.elsewhere, b.actions)
