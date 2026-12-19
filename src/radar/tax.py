"""The tax estimate for an income year (Danish rules; an estimate, not tax advice: the årsopgørelse wins).

For each real account: an aktiesparekonto or a pension account is one pool, lager-taxed on its whole return
(value at year end − value at the start − money in + money out) at the year's rate, with a losing year's negative
tax carried forward. For each tax person, over all their frie midler accounts together (SKAT's average is per
person): realised gains on shares by the average-cost method in DKK, dividends, lager on positive-list funds
(share income), lager on funds off the list (capital income), the loss rules and the progression limit.

Values are at traded closes (dividends are income, not price), in DKK at each day's rate; a trade's DKK rate is
its own, else Yahoo's that day. Carried amounts are chained from each account's first year; an opening entered by
hand is the årsopgørelse's figure and replaces the chain from its year (so a year without rules before it doesn't
leave every later year unknown). A year without verified rules gives the bases and no tax; a holding the radar
can't classify is named with its value and left out; a missing value is missing, never 0: a dividend the prices say
was paid on a holding but isn't booked leaves the dividends unknown, and an unclassified holding the capital
income. Computed live, nothing written. The arithmetic is in model/tax.py, the rules in portfolios/taxrules.py,
the classes in portfolios/taxinputs.py."""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import TYPE_CHECKING, Any

import pandas as pd

from . import userstore
from .model import tax as tm
from .model import taxfields
from .portfolios import performance, taxinputs, taxrules
from .sources import positive_list

if TYPE_CHECKING:
    from .market import Market

TAX_KINDS = ("ask", "frie_midler", "pension")
SHARE_CLASSES = ("stock", "dk_distributing")          # realisation, share income
LAGER_CLASSES = ("pl_fund", "fund")                   # lager: share income on the list, capital income off it
DISCLAIMER = "An estimate from the radar's own records, not tax advice: your årsopgørelse wins."
DIV_STEP = 5e-4        # a rise in the dividend factor (adjusted / traded close) above this marks an ex-dividend day
PAY_DAYS = 45          # a dividend is looked for this long after its ex-day; a younger ex-day may be unpaid


def _at(s: pd.Series | None, day: pd.Timestamp) -> float | None:
    """The value at the last session on or before `day`: 0 before the series starts (not held yet), None when
    unknown."""
    if s is None or s.empty or day < s.index[0]:
        return 0.0                                   # zero: nothing held before the first row
    v = s[s.index <= day]
    x = v.iloc[-1]
    return None if pd.isna(x) else float(x)


def _year_end(year: int, last: pd.Timestamp) -> pd.Timestamp:
    return min(pd.Timestamp(year, 12, 31), last)


def _in_year(day, year: int) -> bool:
    return pd.Timestamp(str(day)[:10]).year == year


def _opening(openings: list[dict], year: int, pools: tuple[str, ...], **owner: int) -> dict[str, float] | None:
    """The årsopgørelse's carried amounts into `year` for these pools and this owner (a pool not entered carries 0),
    or None when no opening is entered for that year."""
    rows = [o for o in openings if o["year"] == year and o["pool"] in pools
            and all(o.get(k) == v for k, v in owner.items())]
    if not rows:
        return None
    return {k: sum(o["amount"] for o in rows if o["pool"] == k) for k in pools}


def _carry_note(year: int, broke: int | None) -> str:
    where = f"{broke} has no estimate" if broke is not None else "an earlier year has no estimate"
    return (f"no tax: what is carried into {year} is unknown ({where}): enter what your årsopgørelse for {year - 1} "
            f"carries into {year} under Losses carried in (0 if nothing)")


def _carry_why(year: int, broke: int | None, why: str | None = None) -> str:
    """Why what is carried into `year` is unknown, and the fix, in words."""
    cause = why or (f"there are no tax rules for {broke} in the radar, so it can't count the losses from that year on"
                    if broke is not None else "an earlier year can't be counted")
    return (f"What is carried into {year} is unknown: {cause}. Enter what your årsopgørelse for {year - 1} carries "
            f"into {year} (0 if nothing); it replaces the radar's own count from {year}")


def _act(kind: str, severity: str, message: str, **kw: Any) -> dict:
    """Something you can do about the estimate: `blocks` (no tax without it), `imprecise` (a figure is a bound or
    missing a part) or `info`; what it names (person, account, symbol, day …) is in the other keys."""
    return {"kind": kind, "severity": severity, "message": message} | kw


def _rules(year: int):
    try:
        return taxrules.rules(year)
    except taxrules.NoRules:
        return None


class _Ctx:
    """What every part of one report reads: the rows, books, instruments, the positive list and the market."""

    def __init__(self, market: Market, ports: list[dict]):
        self.market = market
        self.last = pd.Timestamp(market.closes.index[-1])
        self.ports = ports
        self.rows = {p["id"]: userstore.transactions(portfolios=[p["id"]]) for p in ports}
        syms = {r["symbol"] for rs in self.rows.values() for r in rs if r["symbol"]}
        self.inst = taxinputs.fill_instruments(sorted(syms))
        self.years = positive_list.load_years()
        self.kinds = {s: taxinputs.security_kind(s) for s in syms}
        self.books = {p["id"]: performance.book(self.rows[p["id"]], market, "cash") for p in ports}
        self.fx: dict[str, Any] = {}

    def cls(self, sym: str, year: int) -> tuple[str, str | None]:
        return taxinputs.classify(sym, year, self.inst.get(sym), self.years, self.kinds.get(sym))

    def rate(self, row: dict) -> float | None:
        sym = row["symbol"]
        if sym not in self.fx:
            self.fx[sym] = performance.fx_series(self.market, sym)
        return performance.trade_fx(row, self.fx[sym])

    def trade(self, row: dict) -> tm.Trade:
        return tm.Trade(date.fromisoformat(str(row["date"])[:10]), row["type"], float(row["quantity"]),
                        float(row["price"]), float(row.get("fee") or 0.0), self.rate(row), ref=(row["portfolio_id"], row["id"]))

    def first_year(self, pid: int) -> int | None:
        days = [str(r["date"])[:4] for r in self.rows[pid]]
        return int(min(days)) if days else None


# ---------------- aktiesparekonto and pension: one pool per account ----------------

def _pool_rate(kind: str, rules) -> float:
    return rules.ask.rate if kind == "ask" else rules.pension.pal_rate


def _account_pool(c: _Ctx, p: dict, year: int, openings: list[dict]) -> tuple[dict | None, list[str], list[dict], dict]:
    """The pool for `year`, chained from the account's first year or the year of its first entered opening, whatever
    is earlier (negative tax carried; an opening starts the chain in its own year, also when the account has no
    trade then: the value is 0, V_indskud). Also what you can do about it, and the bound when only the carried
    amount is unknown (0 carried in gives at most the tax: negative tax carried in can only lower it)."""
    b = c.books[p["id"]]
    pool = "ask_negative_tax" if p["kind"] == "ask" else "pension_negative_tax"
    first_year = c.first_year(p["id"])
    owned = sorted(o["year"] for o in openings if o["pool"] == pool and o.get("portfolio_id") == p["id"])
    first = min(filter(None, [first_year, *owned]), default=None)
    notes: list[str] = []
    acts: list[dict] = []
    bound: dict[str, Any] = {"kind": "none", "tax": None, "net": None, "assumption": None}
    if first is None or first > year:
        return None, ["no rows in or before this year"], acts, bound
    carried: float | None = 0.0
    broke: int | None = None
    broke_why: str | None = None
    out = None
    for y in range(first, year + 1):
        anchor = _opening(openings, y, (pool,), portfolio_id=p["id"])
        if anchor is not None:
            carried = anchor[pool]                   # the årsopgørelse wins over the chain
            if first_year is None or y < first_year:
                notes.append(f"no trade in {y}: what is carried into {y} is the amount you entered, the values are 0")
        start, end = pd.Timestamp(y - 1, 12, 31), _year_end(y, c.last)
        v0, v1 = (_at(b.value, start), _at(b.value, end)) if b is not None else (0.0, 0.0)
        if b is not None:
            win = (b.value.index > start) & (b.value.index <= end)
            inflow, outflow = float(b.inflow[win].sum()), float(b.outflow[win].sum())
        else:
            inflow = outflow = 0.0
        r = _rules(y)
        if v0 is None or v1 is None or r is None or carried is None:
            why = "no rules for " + str(y) if r is None else f"the account's value at the end of {y - 1 if v0 is None else y} is unknown"
            if y == year:
                out = {"v_start": v0, "v_end": v1, "deposits": inflow, "withdrawals": outflow,
                       "ret": None if v0 is None or v1 is None else v1 - v0 - inflow + outflow,
                       "carried_in": carried, "rate": None if r is None else _pool_rate(p["kind"], r),
                       "gross_tax": None, "used": None, "tax": None, "carried_out": None}
                notes.append(f"no tax: {why}" if carried is not None else _carry_note(year, broke))
                if carried is not None:
                    acts.append(_act("no_rules" if r is None else "value_unknown", "blocks", f"No tax: {why}",
                                     portfolio_id=p["id"], year=year))
                else:
                    acts.append(_act("carried_in_missing", "blocks", f"{p['name']}: " + _carry_why(year, broke, broke_why), year=year,
                                     pool=pool, portfolio_id=p["id"]))
                    if v0 is not None and v1 is not None and r is not None:
                        zero = tm.account_pool(v0, v1, inflow, outflow, 0.0, _pool_rate(p["kind"], r))
                        bound = {"kind": "at_most", "tax": zero.tax, "net": zero.ret,
                                 "assumption": "no negative tax carried in from earlier years"}
            if carried is not None:
                broke = y
                broke_why = (f"there are no tax rules for {y} in the radar, so it can't count the account from that "
                             "year on") if r is None else (f"the account's value at the end of "
                                                           f"{y - 1 if v0 is None else y} is unknown")
            carried = None
            continue
        res = tm.account_pool(v0, v1, inflow, outflow, carried, _pool_rate(p["kind"], r))
        carried = res.carried_out
        if y == year:
            out = {"v_start": v0, "v_end": v1, "deposits": inflow, "withdrawals": outflow, "ret": res.ret,
                   "carried_in": res.carried_in, "rate": res.rate, "gross_tax": res.gross_tax, "used": res.used,
                   "tax": res.tax, "carried_out": res.carried_out}
            bound = {"kind": "exact", "tax": res.tax, "net": res.ret, "assumption": None}
    return out, notes, acts, bound


def _ask_warnings(c: _Ctx, p: dict, year: int) -> list[str]:
    out = []
    b = c.books[p["id"]]
    end = _year_end(year, c.last)
    pos = b.positions if b is not None else pd.DataFrame()
    held = [s for s in pos.columns if (_at(pos[s], end) or 0) > 0]          # zero: an unknown value isn't warned on
    for s in held:
        k, why = c.cls(s, year)
        if p["kind"] == "ask" and k == "fund":
            out.append(f"{s}: not on the {year} positive list, so an aktiesparekonto may not hold it")
        elif p["kind"] == "ask" and k == taxinputs.UNKNOWN and c.kinds.get(s) != "stock":
            out.append(f"{s}: {why}; an aktiesparekonto may hold only shares and positive-list funds")
    jan = [r for r in c.rows[p["id"]] if r["type"] == "FEE" and str(r["date"])[:7] == f"{year}-01"]
    if jan:
        out.append(f"{len(jan)} fee row(s) in January {year}: if one is the account's tax for {year - 1}, book it as "
                   "a withdrawal, or it counts as a loss in the account's return")
    return out


# ---------------- frie midler: one person over all their accounts ----------------

def _lager_rows(c: _Ctx, p: dict, year: int) -> list[dict]:
    """Lager per held fund in a frie midler account for the year."""
    b = c.books[p["id"]]
    if b is None:
        return []
    start, end = pd.Timestamp(year - 1, 12, 31), _year_end(year, c.last)
    out = []
    for sym in b.positions.columns:
        k, _ = c.cls(sym, year)
        if k not in LAGER_CLASSES:
            continue
        s = b.positions[sym]
        v0, v1 = _at(s, start), _at(s, end)
        trades_ = [c.trade(r) for r in c.rows[p["id"]] if r["symbol"] == sym and r["type"] in ("BUY", "SELL")
                   and start < pd.Timestamp(str(r["date"])[:10]) <= end]
        if not trades_ and not v0 and not v1:
            continue
        buys = [t.dkk for t in trades_ if t.kind == "BUY"]
        sales = [t.dkk for t in trades_ if t.kind == "SELL"]
        out.append({"symbol": sym, "tax_class": k, "v_start": v0, "v_end": v1,
                    "buys": None if any(x is None for x in buys) else sum(x for x in buys if x is not None),
                    "sales": None if any(x is None for x in sales) else sum(x for x in sales if x is not None),
                    "gain": tm.lager(v0, v1, buys, sales)})
    return out


def _realised(c: _Ctx, fm: list[dict]) -> dict[int, list[dict]]:
    """Every sale of a share in the person's frie midler accounts, by year, from one average per security."""
    by_sym: dict[str, list[tm.Trade]] = {}
    for p in fm:
        for r in c.rows[p["id"]]:
            if r["type"] in ("BUY", "SELL") and r["symbol"]:
                by_sym.setdefault(r["symbol"], []).append(c.trade(r))
    out: dict[int, list[dict]] = {}
    names = {p["id"]: p["name"] for p in fm}
    for sym, ts in sorted(by_sym.items()):
        rep = tm.replay_dkk(ts)
        for s in rep.sales:
            k, why = c.cls(sym, s.day.year)
            if k in LAGER_CLASSES:
                continue                             # a fund on lager: its sales are in the year's lager
            pid = s.ref[0] if isinstance(s.ref, tuple) else None
            out.setdefault(s.day.year, []).append({
                "symbol": sym, "date": s.day.isoformat(), "portfolio_id": pid, "portfolio": names.get(pid),
                "quantity": s.quantity, "proceeds": s.proceeds, "basis": s.basis, "gain": s.gain, "tax_class": k,
                "reason": why})
        for w in rep.warnings:
            out.setdefault(0, []).append({"warning": f"{sym}: {w}"})
    return out


def _dividends(c: _Ctx, fm: list[dict], year: int) -> list[dict]:
    out = []
    for p in fm:
        for r in c.rows[p["id"]]:
            if r["type"] == "DIVIDEND" and _in_year(r["date"], year):
                k, why = c.cls(r["symbol"], year)
                wh = r.get("withholding_tax")
                out.append({"symbol": r["symbol"], "date": str(r["date"])[:10], "portfolio_id": p["id"],
                            "portfolio": p["name"], "amount": float(r["amount"]),
                            "withholding_tax": None if wh is None else float(wh), "tax_class": k, "reason": why})
    return out


def _missing_dividends(c: _Ctx, fm: list[dict], year: int) -> list[dict]:
    """Dividends the prices say were paid while no DIVIDEND row is booked. An ex-dividend day is a step up in the
    dividend factor (adjusted / traded close) on a day the account held the security (by its trades, so a gap in
    another holding's prices doesn't hide it); a booking on that account from a week before to PAY_DAYS after counts,
    and an ex-day younger than PAY_DAYS may be unpaid, so it is skipped. Each comes with an estimate of the amount in
    DKK from the size of the step (per share: step / (1 + step) × the traded close before), None when a price or rate is
    missing; an estimate to start from, not what was paid (withholding tax and the exact amount are on the broker's note)."""
    raw = c.market.raw_closes()
    if raw is None:
        return []
    booked: dict[tuple[int, str], list[pd.Timestamp]] = {}
    for p in fm:
        for r in c.rows[p["id"]]:
            if r["type"] == "DIVIDEND" and r["symbol"]:
                booked.setdefault((p["id"], r["symbol"]), []).append(pd.Timestamp(str(r["date"])[:10]))
    start, end = pd.Timestamp(year - 1, 12, 31), _year_end(year, c.last)
    wait, before = pd.Timedelta(days=PAY_DAYS), pd.Timedelta(days=7)
    out = []
    for p in fm:
        trades_: dict[str, list[tuple[pd.Timestamp, float]]] = {}
        for r in c.rows[p["id"]]:
            if r["type"] in ("BUY", "SELL") and r["symbol"]:
                q = float(r["quantity"]) * (1 if r["type"] == "BUY" else -1)
                trades_.setdefault(r["symbol"], []).append((pd.Timestamp(str(r["date"])[:10]), q))
        for sym, ts in sorted(trades_.items()):
            if sym not in raw or sym not in c.market.closes:
                continue
            f = (c.market.closes[sym] / raw[sym]).dropna()
            step = f / f.shift(1) - 1
            for d in step[(step > DIV_STEP) & (step.index > start) & (step.index <= end)].index:
                held = sum(q for t, q in ts if t < d)             # held at the close before the ex-day
                if held <= 1e-9 or d > c.last - wait:
                    continue
                if any(d - before <= x <= d + wait for x in booked.get((p["id"], sym), [])):
                    continue
                prev = raw[sym][raw.index < d].dropna()
                rate = c.rate({"symbol": sym, "date": d.date().isoformat()})
                st = float(step.loc[d])
                est = (held * st / (1 + st) * float(prev.iloc[-1]) * rate) if len(prev) and rate else None
                out.append({"tax_class": c.cls(sym, year)[0], "symbol": sym, "portfolio_id": p["id"],
                            "portfolio": p["name"], "date": d.date().isoformat(), "quantity": held,
                            "estimate_dkk": est,
                            "note": f"{sym} in {p['name']}: ex-dividend {d.date()} while held, but no dividend is "
                                    "booked: add it, or the dividends stay unknown"})
    return out


def _positions(c: _Ctx, fm: list[dict], year: int, sales: list[dict], lager: list[dict], divs: list[dict],
               unpaid: list[dict]) -> list[dict]:
    """The year per security and account, from the rows the estimate is built of (no second calculation): what was
    realised (the average-cost sales), the lager gain, the dividends booked and missing, and for a share taxed on
    realisation what is held at the end with its average cost (one average per person, as SKAT counts it) and the
    unrealised gain, which is taxed only when sold. `contribution` is what the security adds to the year's bases."""
    start, end = pd.Timestamp(year - 1, 12, 31), _year_end(year, c.last)
    trades_: dict[str, list[tm.Trade]] = {}
    held: dict[tuple[int, str], float] = {}
    active: set[tuple[int, str]] = set()
    for p in fm:
        for r in c.rows[p["id"]]:
            if r["type"] not in ("BUY", "SELL") or not r["symbol"]:
                continue
            d = pd.Timestamp(str(r["date"])[:10])
            if d > end:
                continue
            trades_.setdefault(r["symbol"], []).append(c.trade(r))
            q = float(r["quantity"]) * (1 if r["type"] == "BUY" else -1)
            held[(p["id"], r["symbol"])] = held.get((p["id"], r["symbol"]), 0.0) + q
            if d > start:
                active.add((p["id"], r["symbol"]))
    keys = active | {k for k, q in held.items() if q > 1e-9} | {(x["portfolio_id"], x["symbol"]) for x in lager}
    keys |= {(d["portfolio_id"], d["symbol"]) for d in divs} | {(u["portfolio_id"], u["symbol"]) for u in unpaid}
    reps = {sym: tm.replay_dkk(ts) for sym, ts in trades_.items()}
    names = {p["id"]: p["name"] for p in fm}
    out = []
    for pid, sym in sorted(keys, key=lambda k: (names.get(k[0], ""), k[1])):
        k, _ = c.cls(sym, year)
        mine = [x for x in sales if x["portfolio_id"] == pid and x["symbol"] == sym]
        gains = [x["gain"] for x in mine]
        realised = None if any(g is None for g in gains) else sum(g for g in gains if g is not None)
        lg = next((x["gain"] for x in lager if x["portfolio_id"] == pid and x["symbol"] == sym), None)
        is_lager = k in LAGER_CLASSES
        my_divs = [d for d in divs if d["portfolio_id"] == pid and d["symbol"] == sym]
        dv = sum(d["amount"] for d in my_divs)
        miss = sum(1 for u in unpaid if u["portfolio_id"] == pid and u["symbol"] == sym)
        q = max(0.0, held.get((pid, sym), 0.0))
        rep = reps.get(sym)
        basis = None
        if q > 1e-9 and rep is not None and rep.cost is not None and rep.quantity > 1e-9:
            basis = rep.cost / rep.quantity * q                    # the person's average, this account's share
        b = c.books.get(pid)
        value = _at(b.positions[sym], end) if b is not None and sym in b.positions.columns else (0.0 if q <= 1e-9 else None)
        unreal = (value - basis) if (not is_lager and k != taxinputs.UNKNOWN and q > 1e-9
                                     and value is not None and basis is not None) else None
        gain = (lg or 0.0) if is_lager and lg is not None or is_lager and q <= 1e-9 else None if is_lager else realised
        contrib = None if k == taxinputs.UNKNOWN or gain is None else gain + sum(_before_tax(d) for d in my_divs)
        out.append({"symbol": sym, "portfolio_id": pid, "portfolio": names.get(pid), "tax_class": k,
                    "treatment": "lager" if is_lager else "unknown" if k == taxinputs.UNKNOWN else "realisation",
                    "income": "capital" if k == "fund" else "unknown" if k == taxinputs.UNKNOWN else "share",
                    "sales": len(mine), "realised": realised if not is_lager else None, "lager": lg if is_lager else None,
                    "dividends": dv, "dividends_missing": miss, "quantity": q, "basis": basis if not is_lager else None,
                    "value": value if q > 1e-9 else 0.0, "unrealised": unreal, "contribution": contrib})
    return out


def _person_year(c: _Ctx, person: dict, fm: list[dict], year: int, openings: list[dict]) -> dict:
    """The person's share and capital income for `year`, the carried losses chained from their first year or the
    year of their first entered opening, whatever is earlier; an opening (either pool) replaces the chain from its
    year, and counts also for a year in which they have no trade."""
    realised = _realised(c, fm)
    firsts = [y for p in fm if (y := c.first_year(p["id"])) is not None]
    mine = sorted(o["year"] for o in openings if o["pool"] in ("listed_loss", "negative_share_income")
                  and o.get("tax_person_id") == person["id"])
    first = min([*filter(None, firsts), *mine], default=year)
    listed: float | None = 0.0
    negative: float | None = 0.0
    broke: int | None = None
    notes: list[str] = [w["warning"] for w in realised.get(0, [])]
    res: dict[str, Any] = {"share_income": None, "capital_income": None, "bases": None, "complete": False}
    for y in range(first, year + 1):
        anchor = _opening(openings, y, ("listed_loss", "negative_share_income"), tax_person_id=person["id"])
        if anchor is not None:                       # the årsopgørelse wins over the chain
            listed, negative = anchor["listed_loss"], anchor["negative_share_income"]
            if not firsts or y < min(firsts):
                notes.append(f"no trade in {y}: what is carried into {y} is the amount you entered")
        sales = realised.get(y, [])
        divs = _dividends(c, fm, y)
        unpaid = _missing_dividends(c, fm, y) if y == year else []
        lager = [dict(row, portfolio_id=p["id"], portfolio=p["name"]) for p in fm for row in _lager_rows(c, p, y)]
        known_sales = [s["gain"] for s in sales if s["tax_class"] in SHARE_CLASSES and s["gain"] is not None]
        share_div = sum(_before_tax(d) for d in divs if d["tax_class"] in (*SHARE_CLASSES, "pl_fund"))
        capital_div = sum(_before_tax(d) for d in divs if d["tax_class"] == "fund")
        pl = [x["gain"] for x in lager if x["tax_class"] == "pl_fund" and x["gain"] is not None]
        capital = sum(x["gain"] for x in lager if x["tax_class"] == "fund" and x["gain"] is not None) + capital_div
        missing = [f"{s['symbol']} sold {s['date']}: gain unknown (a trade's DKK rate is missing)"
                   for s in sales if s["tax_class"] in SHARE_CLASSES and s["gain"] is None]
        missing += [f"{x['symbol']} in {x['portfolio']}: lager unknown (a value or rate is missing)"
                    for x in lager if x["gain"] is None]
        unknown = [f"{s['symbol']} sold {s['date']}: {s['reason']}" for s in sales if s["tax_class"] == taxinputs.UNKNOWN]
        unknown += [f"{d['symbol']} dividend {d['date']}: {d['reason']}" for d in divs if d["tax_class"] == taxinputs.UNKNOWN]
        held_unknown = [u["symbol"] for u in _unknown_holdings(c, fm, y)] if y == year else []
        # capital income can't be told while a holding has no class, or a fund's lager or dividend is missing
        capital_open = (bool(unknown) or bool(held_unknown) or any(u["tax_class"] == "fund" for u in unpaid)
                        or any(x["gain"] is None for x in lager if x["tax_class"] == "fund"))
        r = _rules(y)
        bases = {"realised_gains": sum(g for g in known_sales if g > 0), "realised_losses": -sum(g for g in known_sales if g < 0),
                 "dividends": None if unpaid else share_div, "pl_gains": sum(g for g in pl if g > 0),
                 "pl_losses": -sum(g for g in pl if g < 0), "capital_base": None if capital_open else capital}
        si = None
        if r is not None and listed is not None and negative is not None:
            si = tm.share_income(known_sales, share_div, pl, listed_loss_in=listed, negative_in=negative,
                                 low_rate=r.share_income.low_rate, high_rate=r.share_income.high_rate,
                                 limit=r.share_income.progression_limit, listed_offsets=r.losses.listed_offsets)
            listed, negative = si.listed_loss_out, si.negative_out
        else:
            if listed is not None:
                broke = y
            listed = negative = None
        if y == year:
            rate = person.get("capital_income_rate")
            base = bases["capital_base"]
            who = {"person_id": person["id"]}
            acts: list[dict] = [_act("oversold", "imprecise", w["warning"], **who) for w in realised.get(0, [])]
            if r is None:
                notes.append(f"no tax: no rules for {year} in config/tax_dk.yaml")
                acts.append(_act("no_rules", "blocks", f"No tax rules for {year} in config/tax_dk.yaml: the amounts are "
                                 "shown, no tax", year=year))
            elif si is None:
                notes.append(_carry_note(year, broke))
                acts.append(_act("carried_in_missing", "blocks", f"{person['name']}, frie midler: " + _carry_why(year, broke), year=year,
                                 pool="listed_loss", **who))
            for x in sales:
                if x["tax_class"] in SHARE_CLASSES and x["gain"] is None:
                    acts.append(_act("gain_unknown", "blocks", f"{x['symbol']} sold {x['date']}: the gain is unknown "
                                     "(a trade's DKK rate is missing)", symbol=x["symbol"], date=x["date"],
                                     portfolio_id=x["portfolio_id"]))
                elif x["tax_class"] == taxinputs.UNKNOWN:
                    acts.append(_act("unclassified", "blocks", f"{x['symbol']} sold {x['date']}: {x['reason']}",
                                     symbol=x["symbol"], date=x["date"], portfolio_id=x["portfolio_id"]))
            for x in lager:
                if x["gain"] is None:
                    acts.append(_act("lager_unknown", "blocks", f"{x['symbol']} in {x['portfolio']}: lager unknown "
                                     "(a value or rate is missing)", symbol=x["symbol"], portfolio_id=x["portfolio_id"]))
            for d in divs:
                if d["tax_class"] == taxinputs.UNKNOWN:
                    acts.append(_act("unclassified", "blocks", f"{d['symbol']} dividend {d['date']}: {d['reason']}",
                                     symbol=d["symbol"], date=d["date"], portfolio_id=d["portfolio_id"]))
            for u in unpaid:
                acts.append(_act("dividend_unbooked", "imprecise", u["note"], symbol=u["symbol"], date=u["date"],
                                 portfolio_id=u["portfolio_id"], quantity=u["quantity"], estimate_dkk=u["estimate_dkk"]))
            if base is None:
                notes.append("capital income unknown: a holding has no class, or a fund's lager or dividend is missing")
            elif rate is None and base:
                notes.append("capital income has no tax here: set your marginal rate on capital income")
                acts.append(_act("capital_rate_missing", "imprecise", "Capital income has no tax here: set your "
                                 "marginal rate on capital income", **who))
            elif base < 0:
                notes.append("negative capital income: no tax on it; it lowers the tax on your other income by an "
                             "amount that depends on that income (not in the estimate)")
                acts.append(_act("negative_capital", "info", "Negative capital income: no tax on it; it lowers the "
                                 "tax on your other income by an amount that depends on that income", **who))
            notes += missing + unknown + [f"{s} at the end of {year}: no class, see Not in the estimate" for s in held_unknown]
            notes += [u["note"] for u in unpaid]
            # a bound when one kind of input is missing: losses carried in can only lower the tax (so 0 carried in
            # gives at most), a dividend not booked can only raise it (so the booked ones give at least)
            other_open = bool(missing) or bool(unknown) or bool(held_unknown)
            shown, kind, assumption = si, "none", None
            if si is not None:
                kind = "exact" if not (unpaid or other_open) else "at_least" if not other_open else "none"
                assumption = "only the dividends booked" if kind == "at_least" else None
            elif r is not None:                      # the bridge is shown on 0 carried in, a bound only if that's all
                shown = tm.share_income(known_sales, share_div, pl, listed_loss_in=0.0, negative_in=0.0,
                                        low_rate=r.share_income.low_rate, high_rate=r.share_income.high_rate,
                                        limit=r.share_income.progression_limit, listed_offsets=r.losses.listed_offsets)
                if not unpaid and not other_open:
                    kind, assumption = "at_most", "nothing carried in from earlier years"
            placed = taxfields.place(sales, divs, lager, si.listed_loss_in if si else None,
                                     isins={s: (c.inst.get(s) or {}).get("isin") for s in c.kinds},
                                     depots={p["id"]: p.get("depot") for p in fm},
                                     countries_503=_countries_503(), unbooked=unpaid)
            names = {p["id"]: p["name"] for p in fm}
            for a in placed.actions:
                if a["kind"] == "depot_missing":
                    a["message"] = f"{names.get(a['portfolio_id'])}: " + a["message"]
                acts.append(a | who)
            res = {"share_income": asdict(si) if si else None, "bases": bases,
                   "fields": [asdict(f) for f in placed.fields], "fields_capital": placed.capital,
                   "fields_elsewhere": placed.elsewhere,
                   "capital_income": {"base": base, "rate": rate,
                                      "tax": None if base is None else tm.capital_tax(base, rate)},
                   "realised": sales, "dividends": divs, "lager": lager,
                   "bound": {"kind": kind, "tax": shown.tax if shown and kind != "none" else None,
                             "net": shown.net if shown and kind != "none" else None, "assumption": assumption},
                   "bridge": [{"key": k, "amount": v} for k, v in tm.share_bridge(shown)] if shown else [],
                   "bridge_basis": None if shown is None else "estimate" if si is not None else "carried_in_zero",
                   "bridge_income": asdict(shown) if shown else None,
                   "positions": _positions(c, fm, year, sales, lager, divs, unpaid),
                   "positions_start": _positions(c, fm, year - 1, [], [], [], []),
                   "actions": acts,
                   "complete": si is not None and not missing and not unknown and not unpaid and not capital_open}
    return res | {"notes": notes}


def _before_tax(d: dict) -> float:
    """A dividend before the tax withheld (what share income counts); the amount credited when that isn't entered
    (then a lower bound, and the fields say so)."""
    return d["amount"] + (d.get("withholding_tax") or 0.0)


def _countries_503() -> list[str] | None:
    f = taxrules.fields()
    return None if f is None else list(f.dividend_503_countries)


# ---------------- the report ----------------

def _unknown_holdings(c: _Ctx, ports: list[dict], year: int) -> list[dict]:
    out = []
    end = _year_end(year, c.last)
    for p in ports:
        b = c.books[p["id"]]
        if b is None or p["kind"] != "frie_midler":
            continue
        for sym in b.positions.columns:
            k, why = c.cls(sym, year)
            v = _at(b.positions[sym], end)
            held = v is None or v > 0
            if k == taxinputs.UNKNOWN and held:
                out.append({"symbol": sym, "portfolio_id": p["id"], "portfolio": p["name"], "value_dkk": v,
                            "reason": why})
    return out


def year_report(market: Market, year: int, portfolio_ids: list[int] | None = None,
                person_id: int | None = None) -> dict:
    """The estimate for `year` for your real accounts (or these portfolio ids, or one person's accounts)."""
    last = pd.Timestamp(market.closes.index[-1])
    real = [p for p in userstore.portfolios() if p["mode"] == "real"]
    persons = userstore.tax_persons()
    rules = _rules(year)
    head: dict[str, Any] = {
        "year": year, "asof": last.date().isoformat(), "complete_year": last >= pd.Timestamp(year, 12, 31),
        "rules": {"year": year, "verified": rules.verified.isoformat() if rules.verified else None,
                  "assumed_from": rules.assumed_from, "sources": taxrules.sources(year)} if rules else None,
        "disclaimer": DISCLAIMER, "persons": [], "accounts": [], "unknown": [], "actions": [], "notes": []}
    if year > last.year:
        head["notes"].append(f"{year} hasn't started in the data (prices to {last.date()})")
        return head
    if not head["complete_year"]:
        head["notes"].append(f"{year} isn't over: values as of {last.date()}, so the estimate moves until 31 December")
    if rules is None:
        head["notes"].append(f"no rules for {year} in config/tax_dk.yaml: the bases are shown, no tax")
    elif rules.assumed_from is not None:
        head["notes"].append(f"the rules for {year} are assumed to be those of {rules.assumed_from}, not checked")
    c = _Ctx(market, real)
    openings = userstore.tax_openings()
    chosen = [p for p in real if (portfolio_ids is None or p["id"] in portfolio_ids)
              and (person_id is None or p["tax_person_id"] == person_id)]
    for p in chosen:
        acc: dict[str, Any] = {"id": p["id"], "name": p["name"], "kind": p["kind"], "person_id": p["tax_person_id"],
                               "pool": None, "bound": None, "result": None, "realised": [], "lager": [],
                               "dividends": [], "complete": False, "warnings": [], "notes": []}
        if p["kind"] in ("ask", "pension"):
            acc["pool"], acc["notes"], acts, acc["bound"] = _account_pool(c, p, year, openings)
            acc["complete"] = bool(acc["pool"] and acc["pool"]["tax"] is not None)
            acc["warnings"] = _ask_warnings(c, p, year)
            jan = [r["id"] for r in c.rows[p["id"]] if r["type"] == "FEE" and str(r["date"])[:7] == f"{year}-01"]
            for w in acc["warnings"]:
                fee = bool(jan) and w.startswith(f"{len(jan)} fee row")
                acts.append(_act("ask_fee_january" if fee else "ask_holding", "imprecise" if fee else "info", w,
                                 portfolio_id=p["id"], **({"tx_ids": jan} if fee else {})))
            if p["kind"] == "ask":
                acts.append(_act("ask_settled_by_bank", "info", "The bank works out the aktiesparekonto's tax and takes "
                                 "it from the account: nothing to enter on your forskudsopgørelse", portfolio_id=p["id"]))
            head["actions"] += acts
        elif p["kind"] == "other":
            acc["notes"] = ["kind other: no tax estimate (set the account's kind: aktiesparekonto, frie midler or pension)"]
        elif p["tax_person_id"] is None:
            acc["notes"] = ["no tax person: choose who owns the account"]
        head["accounts"].append(acc)
    for person in persons:
        if person_id is not None and person["id"] != person_id:
            continue
        fm = [p for p in real if p["kind"] == "frie_midler" and p["tax_person_id"] == person["id"]]
        if not fm:
            continue
        py = _person_year(c, person, fm, year, openings)
        for acc in head["accounts"]:
            if acc["kind"] == "frie_midler" and acc["person_id"] == person["id"]:
                acc["realised"] = [s for s in py.get("realised", []) if s["portfolio_id"] == acc["id"]]
                acc["lager"] = [x for x in py.get("lager", []) if x["portfolio_id"] == acc["id"]]
                acc["dividends"] = [d for d in py.get("dividends", []) if d["portfolio_id"] == acc["id"]]
                acc["complete"] = py["complete"]
        for acc in head["accounts"]:
            if acc["kind"] == "frie_midler" and acc["person_id"] == person["id"]:
                acc["result"] = _account_result(c, next(p for p in fm if p["id"] == acc["id"]), year, py)
        head["persons"].append({"id": person["id"], "name": person["name"],
                                "accounts": [p["name"] for p in fm], "share_income": py["share_income"],
                                "bases": py["bases"], "capital_income": py["capital_income"],
                                "bound": py.get("bound"), "bridge": py.get("bridge", []),
                                "bridge_basis": py.get("bridge_basis"), "bridge_income": py.get("bridge_income"),
                                "positions": py.get("positions", []),
                                "fields": py.get("fields", []), "fields_capital": py.get("fields_capital"),
                                "fields_elsewhere": py.get("fields_elsewhere", []),
                                "complete": py["complete"], "notes": py["notes"]})
        head["actions"] += py.get("actions", [])
    head["unknown"] = _unknown_holdings(c, chosen, year)
    for u in head["unknown"]:
        head["actions"].append(_act("unclassified", "blocks", f"{u['symbol']} in {u['portfolio']}: {u['reason']}",
                                    symbol=u["symbol"], portfolio_id=u["portfolio_id"], estimate_dkk=u["value_dkk"]))
    if not head["complete_year"]:
        head["actions"].append(_act("year_open", "info", f"{year} isn't over: values as of {last.date()}; lager and "
                                    "the year's result move until 31 December", year=year))
    head["actions"] = _dedupe(head["actions"])
    return head


def _dedupe(acts: list[dict]) -> list[dict]:
    """One action per thing (an unclassified holding is named by its sale, its dividend and its holding), the
    blocking ones first."""
    seen: set[tuple] = set()
    out = []
    for a in sorted(acts, key=lambda a: ("blocks", "imprecise", "info").index(a["severity"])):
        k = (a["kind"], a.get("symbol"), a.get("portfolio_id"), a.get("person_id"),
             None if a["kind"] == "unclassified" else a.get("date"))
        if k not in seen:
            seen.add(k)
            out.append(a)
    return out


def _account_result(c: _Ctx, p: dict, year: int, py: dict) -> dict:
    """The account's result for the year as a broker shows it (value now - value at the start - buys + sales +
    dividends booked, all DKK; cash rows aren't in it) beside what the tax counts, and the bridge between them: the
    realised gains are against the average cost, so the part of them that arose before 1 January (unrealised then)
    is in the tax figure but not in the year's result, and the year's rise in unrealised gains is the other way
    round. `rest` is what the parts don't explain (a security in two accounts shares one average; a value or rate
    missing)."""
    b = c.books[p["id"]]
    start, end = pd.Timestamp(year - 1, 12, 31), _year_end(year, c.last)
    v0 = _at(b.value, start) if b is not None else 0.0
    v1 = _at(b.value, end) if b is not None else 0.0
    buys: float | None = 0.0
    sells: float | None = 0.0
    for r in c.rows[p["id"]]:
        if r["type"] in ("BUY", "SELL") and r["symbol"] and start < pd.Timestamp(str(r["date"])[:10]) <= end:
            x = c.trade(r).dkk
            if r["type"] == "BUY":
                buys = None if buys is None or x is None else buys + x
            else:
                sells = None if sells is None or x is None else sells + x
    mine = [x for x in py.get("positions", []) if x["portfolio_id"] == p["id"]]
    before = [x for x in py.get("positions_start", []) if x["portfolio_id"] == p["id"]]
    divs = sum(x["dividends"] for x in mine)
    realised, lager = _total(mine, "realised"), _total(mine, "lager")
    u1, u0 = _total(mine, "unrealised"), _total(before, "unrealised")
    result = None
    if v0 is not None and v1 is not None and buys is not None and sells is not None:
        result = v1 - v0 - buys + sells + divs
    parts = None
    if realised is not None and lager is not None and u1 is not None and u0 is not None:
        parts = realised + lager + (u1 - u0) + divs
    return {"v_start": v0, "v_end": v1, "buys": buys, "sales": sells, "dividends": divs, "result": result,
            "realised": realised, "lager": lager, "unrealised_start": u0, "unrealised_end": u1,
            "rest": None if result is None or parts is None else result - parts}


def _total(rows: list[dict], key: str) -> float | None:
    """The sum of a positions column; None when a row that should have it doesn't (a missing value or rate)."""
    need = {"realised": lambda x: x["treatment"] == "realisation" and x["sales"] > 0,
            "lager": lambda x: x["treatment"] == "lager",
            "unrealised": lambda x: x["treatment"] == "realisation" and x["quantity"] > 1e-9}[key]
    vals = [x[key] for x in rows if need(x)]
    return None if any(v is None for v in vals) else float(sum(vals))
