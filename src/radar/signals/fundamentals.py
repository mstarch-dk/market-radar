"""Kvalitetsscore and værdiscore: a business's quality and its price, from its financial statements (pure functions).

`metrics` gives one stock's quality metrics (four pillars) and value metrics from one source's facts
(fundamentals/store.py) and its market value, with their own sets for banks and insurers (`QUALITY`, `VALUE`);
`score` turns them into percentiles among peers and the scores. The method: guide/laerebog/kvalitetsscore.md.
"""
from __future__ import annotations

import math
from datetime import timedelta

import numpy as np
import pandas as pd

from ..values import num
from . import periods

QUALITY: dict[str, dict[str, tuple[str, ...]]] = {
    "standard": {"profitability": ("fcf_margin", "roic"), "durability": ("gm_stability", "rev_stability"),
                 "balance": ("nd_ebitda", "interest_cover"), "record": ("div_years",)},
    "financial": {"profitability": ("roe",), "durability": ("roe_stability",), "balance": ("equity_assets",),
                  "record": ("div_years",)},
}
VALUE = {"standard": ("fcf_yield", "ebit_ev", "shareholder_yield", "ey_vs_history"),
         "financial": ("bp", "ep", "shareholder_yield", "ep_vs_history")}
LOWER_BETTER = {"gm_stability", "roe_stability", "nd_ebitda"}
PILLARS = ("profitability", "durability", "balance", "record")
ALL_METRICS = sorted({m for s in QUALITY.values() for ms in s.values() for m in ms} | {m for s in VALUE.values()
                                                                                    for m in s})


def _v(x) -> float | None:
    return None if x is None else num(x.value)


def is_financial(industry: str | None, financial_industries) -> bool:
    return bool(industry) and industry in set(financial_industries)


# ---------------- metrics per stock ----------------

def _fresh(v: periods.Value | None, asof: pd.Timestamp, days: int) -> periods.Value | None:
    return v if v is not None and (asof - v.end).days <= days else None


def _years(series: pd.Series, asof: pd.Timestamp, n: int, max_age: int) -> pd.Series:
    """The last `n` fiscal years, when the latest isn't older than `max_age` days."""
    if series.empty or (asof - series.index.max()).days > max_age:
        return pd.Series(dtype="float64")
    return series.sort_index().tail(n)


def _trend(rev: pd.Series) -> tuple[float | None, float | None]:
    """(sign of the trend × R² of log revenue on time, yearly growth first to last year)."""
    if len(rev) < 2 or (rev <= 0).any():
        return None, None
    t = np.array([(d - rev.index[0]).days / 365.25 for d in rev.index])
    y = np.log(rev.to_numpy(dtype=float))
    cagr = float(math.exp((y[-1] - y[0]) / t[-1]) - 1) if t[-1] > 0 else None
    if np.ptp(y) == 0:
        return 0.0, cagr
    slope, icpt = np.polyfit(t, y, 1)
    r2 = 1 - ((y - (slope * t + icpt)) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return float(np.sign(slope) * max(r2, 0.0)), cagr


def dividend_years(dps: dict[int, float] | None, last_year: int, cap: int = 10) -> int | None:
    """Years in a row up to `last_year` with a dividend at least 95% of the year before; 0 for a non-payer (or a
    cut in `last_year`); None without data. The first year of the record counts when paid (nothing to compare)."""
    if not dps or last_year not in dps:
        return None
    n, y = 0, last_year
    while y in dps and dps[y] > 0 and n < cap:
        if y - 1 in dps and dps[y] < 0.95 * dps[y - 1]:
            break                                   # a cut: this year ends the streak
        n += 1
        y -= 1
    return n


def dps_by_year(adj: pd.Series, raw: pd.Series, min_share: float = 0.0005) -> dict[int, float]:
    """Dividends per share per complete calendar year, read from adjusted and traded closes: on an ex-date the
    adjustment factor (adjusted / traded) steps, by the dividend over the close before. Steps under `min_share` of
    the price are rounding. Years at the edges of the history (incomplete) are left out."""
    df = pd.DataFrame({"adj": adj, "raw": raw}).dropna()
    df = df[(df["raw"] > 0) & (df["adj"] > 0)]
    if len(df) < 30:
        return {}
    f = df["adj"] / df["raw"]
    step = 1 - f.shift(1) / f
    # zero: a session without an adjustment step paid nothing
    d = (df["raw"].shift(1) * step).where(step > min_share, 0.0).fillna(0.0)
    years = d.groupby(d.index.year).sum()
    first, last = df.index.min(), df.index.max()
    full = [y for y in years.index if pd.Timestamp(f"{y}-01-07") >= first and pd.Timestamp(f"{y}-12-24") <= last]
    return {int(y): float(years[y]) for y in full}


def metrics(facts: pd.DataFrame, asof, cfg: dict, financial: bool, mcap: float | None,
            price_on=None, dps: dict[int, float] | None = None, known_by=None) -> dict:
    """One stock's metrics. `price_on(day)` gives the share price in the reporting currency on a day (for the
    value metrics' own history), `mcap` today's market value in the reporting currency. Returns {"values": what
    is shown, "rank": oriented so higher is better, "notes", "period_end", "basis"}."""
    return _Metrics(facts, asof, cfg, financial, mcap, price_on, dps, known_by).run()


class _Metrics:
    """One stock's metric state, statement lookups and calculations."""

    def __init__(self, facts: pd.DataFrame, asof, cfg: dict, financial: bool, mcap: float | None,
                 price_on=None, dps: dict[int, float] | None = None, known_by=None):
        self.asof = pd.Timestamp(asof)
        self.facts, self.known_by = periods.view(facts, known_by), None  # resolved once for every lookup below
        self.cfg = cfg
        self.financial = financial
        self.mcap = mcap
        self.price_on = price_on
        self.dps = dps
        self.notes: list[str] = []
        self.rng = cfg.get("ranges") or {}
        self.ttm_age, self.fy_age = cfg["ttm_max_age_days"], cfg["annual_max_age_days"]
        self.fy_items: dict[str, pd.Timestamp] = {}  # cash-flow items read from the latest fiscal year instead

    def ttm(self, item: str) -> periods.Value | None:
        return _fresh(periods.ttm(self.facts, item, self.known_by), self.asof, self.ttm_age)

    def bal(self, item: str, on=None) -> periods.Value | None:
        v = periods.instant(self.facts, item, self.known_by, on)
        return v if on is not None else _fresh(v, self.asof, self.ttm_age)

    def annual(self, item: str) -> pd.Series:
        return _years(periods.annual(self.facts, item, self.known_by), self.asof,
                      self.cfg["stability_years"], self.fy_age)

    def flow(self, item: str) -> periods.Value | None:
        """A cash-flow item's last twelve months; when there is none within `ttm_max_age_days` (a company whose
        cash flow statement comes only for the full year), its latest fiscal year within `annual_max_age_days`."""
        v = self.ttm(item)
        if v is not None:
            return v
        fy = periods.annual(self.facts, item, self.known_by).dropna()
        if fy.empty or (self.asof - fy.index[-1]).days > self.fy_age:
            return None
        self.fy_items[item] = fy.index[-1]
        return periods.Value(float(fy.iloc[-1]), fy.index[-1], "fy")

    def check(self, key: str, v: float | None) -> float | None:
        lo_hi = self.rng.get(key)
        if v is not None and lo_hi and not lo_hi[0] <= v <= lo_hi[1]:
            self.notes.append(f"{key} {v:.3g} outside {lo_hi[0]}–{lo_hi[1]}: left out")
            return None
        return v

    def run(self) -> dict:
        rev, ebit, cfo, capex = self.ttm("revenue"), self.ttm("operating_income"), self.flow("cfo"), self.flow("capex")
        ni, pretax, tax, dna, interest = (self.ttm("net_income"), self.ttm("pretax"), self.ttm("income_tax"),
                                         self.ttm("dna"), self.ttm("interest"))
        assets, cl, cash = self.bal("total_assets"), self.bal("current_liabilities"), self.bal("cash")
        equity = self.bal("equity")
        latest = periods.latest_end(self.facts, self.known_by)
        if rev is None and latest is not None and (self.asof - latest).days > self.ttm_age:
            self.notes.append(f"latest report ends {latest:%d %b %Y}, more than {self.ttm_age} days ago: left out")
        debt_parts = [self.bal("debt_current"), self.bal("debt_noncurrent")]
        debt = _debt(self.facts, debt_parts) if assets is not None else None
        if assets is not None:
            if debt is None:
                self.notes.append("debt reported before but not on the latest balance sheet: net debt, interest cover and "
                                  "EV left out")
            elif all(_v(x) is None for x in debt_parts):
                self.notes.append("no debt line in any report: counted as no debt")
        # zero: debt is known here (a line is reported, or none ever was); the part not reported is none
        debt_c = _v(debt_parts[0]) or 0.0
        cash_v = _v(cash)
        other = sum(_v(self.bal(i)) or 0.0 for i in ("minority", "preferred"))  # zero: most filers have neither

        self.vals: dict[str, float | None] = {m: None for m in ALL_METRICS}
        self.nd_rank: float | None = None  # net cash ties as best, debt without EBITDA as worst
        self.vals |= {"rev_cagr": None, "ev_ebit": None, "pe": None, "pb": None, "fcf": None, "ebitda": None}

        # --- quality (each value read once: a fact whose value doesn't parse counts as missing)
        r_, ebit_v, ni_v, cfo_v, capex_v = _v(rev), _v(ebit), _v(ni), _v(cfo), _v(capex)
        assets_v, equity_v, cl_v = _v(assets), _v(equity), _v(cl)
        fcf = cfo_v - capex_v if cfo_v is not None and capex_v is not None else None
        fcf_rev = r_
        if fcf is not None and cfo is not None and capex is not None and {"cfo", "capex"} & self.fy_items.keys():
            # a fiscal year's FCF: both parts from that year, set against that year's revenue
            fcf_rev = num(periods.annual(self.facts, "revenue", self.known_by).get(cfo.end))
            if cfo.end != capex.end:
                fcf = None
        self.vals["fcf"] = fcf
        self.ebit_v, self.ni_v, self.assets_v, self.equity_v, self.cl_v = ebit_v, ni_v, assets_v, equity_v, cl_v
        self.equity, self.assets, self.pretax, self.tax = equity, assets, pretax, tax
        self.dna, self.interest, self.debt_c = dna, interest, debt_c
        self.fcf, self.fcf_rev, self.debt, self.cash_v, self.other = fcf, fcf_rev, debt, cash_v, other

        self.quality()
        self.value()

        if self.fy_items:
            self.notes.append(f"cash flow ({', '.join(sorted(self.fy_items))}) from the fiscal year ending "
                              f"{max(self.fy_items.values()):%d %b %Y}: no 12-month figure within {self.ttm_age} days")
        rank = {}
        for m in ALL_METRICS:
            v = self.nd_rank if m == "nd_ebitda" else self.vals.get(m)
            rank[m] = None if v is None else (-v if m in LOWER_BETTER else v)
        ends = [x.end for x in (rev, ebit, cfo, ni) if x is not None]
        return {"values": self.vals, "rank": rank, "notes": self.notes,
                "period_end": max(ends).date().isoformat() if ends else None,
                "basis": next((x.basis for x in (rev, ni) if x is not None), None)}

    def quality(self) -> None:
        vals = self.vals
        if self.financial:
            eq = self.equity_v
            eq_ago = self.bal("equity", on=self.asof - timedelta(days=300))
            eq_ago_v = _v(eq_ago)
            eq_avg = eq
            if eq is not None and self.equity is not None and eq_ago is not None and eq_ago_v is not None \
                    and eq_ago.end < self.equity.end - timedelta(days=250):
                eq_avg = (eq + eq_ago_v) / 2
            vals["roe"] = self.check("roe", self.ni_v / eq_avg
                                     if self.ni_v is not None and eq_avg and eq_avg > 0 else None)
            ni_y, eq_y = self.annual("net_income"), self.annual("equity")
            roe_y = (ni_y / eq_y.reindex(ni_y.index)).dropna()
            roe_y = roe_y[eq_y.reindex(roe_y.index) > 0]
            if len(roe_y) >= self.cfg["min_fy_points"]:
                vals["roe_stability"] = float(roe_y.std(ddof=1) * 100)
            if self.equity_v is not None and self.assets_v is not None and self.assets_v > 0:
                vals["equity_assets"] = self.equity_v / self.assets_v
        else:
            if self.fcf is not None and self.fcf_rev and self.fcf_rev > 0:
                vals["fcf_margin"] = self.check("fcf_margin", self.fcf / self.fcf_rev)
            if (self.ebit_v is not None and self.assets is not None and self.assets_v is not None
                    and self.cash_v is not None and self.cl_v is not None):
                ic = self.assets_v - self.cash_v - (self.cl_v - self.debt_c)
                ago = self.assets.end - timedelta(days=300)
                a0 = self.bal("total_assets", on=ago)
                ic0: float | None = None
                if a0 is not None and (self.assets.end - a0.end).days <= 430:
                    a0_v = _v(a0)
                    c0, l0 = _v(self.bal("cash", on=ago)), _v(self.bal("current_liabilities", on=ago))
                    if a0_v is not None and c0 is not None and l0 is not None:
                        # zero: current debt not reported a year ago is none (as for today's capital)
                        ic0 = a0_v - c0 - (l0 - (_v(self.bal("debt_current", on=ago)) or 0.0))
                ic_avg = (ic + ic0) / 2 if ic0 is not None and ic0 > 0 else ic
                p, t = _v(self.pretax), _v(self.tax)
                rate = min(max(t / p, 0.0), 0.40) if p and p > 0 and t is not None else 0.25
                vals["roic"] = self.check("roic", self.ebit_v * (1 - rate) / ic_avg if ic_avg and ic_avg > 0 else None)
            rev_y = self.annual("revenue")
            gp_y, cogs_y = self.annual("gross_profit"), self.annual("cost_of_revenue")
            margin = (gp_y / rev_y.reindex(gp_y.index)) if not gp_y.empty else \
                ((rev_y - cogs_y.reindex(rev_y.index)) / rev_y) if not cogs_y.empty else pd.Series(dtype="float64")
            margin = margin.dropna()
            basis = "gross"
            if len(margin) < self.cfg["min_fy_points"]:
                op_y = self.annual("operating_income")
                margin, basis = (op_y / rev_y.reindex(op_y.index)).dropna(), "operating"
            margin = margin[(margin >= -1) & (margin <= 1)]
            if len(margin) >= self.cfg["min_fy_points"]:
                vals["gm_stability"] = float(margin.std(ddof=1) * 100)
                if basis == "operating":
                    self.notes.append("no cost of revenue reported: margin stability on the operating margin")
            rev_y = rev_y.dropna()
            if len(rev_y) >= self.cfg["min_fy_points"]:
                vals["rev_stability"], vals["rev_cagr"] = _trend(rev_y)
            # zero: without D&A, EBITDA is taken as EBIT, a floor: leverage on it reads worse, never better
            ebitda = self.ebit_v + (_v(self.dna) or 0.0) if self.ebit_v is not None else None
            vals["ebitda"] = ebitda
            if self.debt is not None and self.cash_v is not None and ebitda is not None:
                nd = self.debt - self.cash_v
                vals["nd_ebitda"] = self.check("nd_ebitda", nd / ebitda) if ebitda > 0 else None
                if nd <= 0:
                    self.nd_rank = -1.0                       # net cash: best, tied
                elif ebitda <= 0:
                    self.nd_rank = 99.0                       # debt and no earnings to carry it: worst
                    self.notes.append("net debt with negative EBITDA")
                else:
                    self.nd_rank = vals["nd_ebitda"]
            if self.ebit_v is not None:
                cap = self.cfg["interest_cover_cap"]
                interest_v = _v(self.interest)
                i = abs(interest_v) if interest_v is not None else None  # Yahoo's sign varies by company
                if self.ebit_v <= 0:
                    vals["interest_cover"] = 0.0
                elif i:
                    vals["interest_cover"] = min(self.ebit_v / i, cap)
                elif self.debt is not None and self.assets_v is not None and self.debt <= 0.05 * self.assets_v:
                    vals["interest_cover"] = float(cap)       # next to no debt, no interest line
        vals["div_years"] = dividend_years(self.dps, self.asof.year - 1)

    def value(self) -> None:
        vals = self.vals
        if self.mcap is None or self.mcap <= 0:
            if self.mcap is None:
                self.notes.append("no market value (price, shares or exchange rate missing): value metrics left out")
        else:
            vals["shareholder_yield"] = self.check("shareholder_yield", _shy(self.flow, self.mcap))
            if self.financial:
                if self.equity_v is not None and self.equity_v > 0:
                    vals["bp"] = self.equity_v / self.mcap
                    vals["pb"] = self.mcap / self.equity_v
                if self.ni_v is not None:
                    vals["ep"] = self.ni_v / self.mcap
                    vals["pe"] = self.mcap / self.ni_v if self.ni_v > 0 else None
                    vals["ep_vs_history"] = _own_history(self.facts, "net_income", None, vals["ep"], self.price_on,
                                                         self.asof, self.cfg, self.known_by)
            else:
                if self.fcf is not None:
                    vals["fcf_yield"] = self.check("fcf_yield", self.fcf / self.mcap)
                if self.ebit_v is not None and self.debt is not None and self.cash_v is not None:
                    ev = self.mcap + self.debt - self.cash_v + self.other
                    if ev > 0:
                        vals["ebit_ev"] = self.check("ebit_ev", self.ebit_v / ev)
                        vals["ev_ebit"] = ev / self.ebit_v if self.ebit_v > 0 else None

                        if vals["ebit_ev"] is not None:
                            vals["ey_vs_history"] = _own_history(self.facts, "operating_income", True, vals["ebit_ev"],
                                                                 self.price_on, self.asof, self.cfg, self.known_by)
                    else:
                        self.notes.append("enterprise value ≤ 0 (more cash than market value and debt): EBIT/EV left out")


DEBT = ("debt_current", "debt_noncurrent")


def _debt(facts, parts: list[periods.Value | None]) -> float | None:
    """Total debt from the balance lines found (`parts`). With none found it is 0 only when the company has never
    reported a debt line (a debt-free company files none); one that has, but not on this balance sheet (a renamed
    tag, a stale balance), has unknown debt: None, never 0."""
    known = [x for x in (_v(p) for p in parts) if x is not None]
    if known:
        return sum(known)
    return None if any(periods.instant(facts, i) is not None for i in DEBT) else 0.0


def _shy(flow, mcap: float) -> float | None:
    d, b, i = flow("dividends_paid"), flow("buybacks"), flow("issuance")
    if d is None and b is None and i is None:
        return None
    # zero: one part is reported (checked above); a part not reported is none paid or issued
    return ((_v(d) or 0.0) + (_v(b) or 0.0) - (_v(i) or 0.0)) / mcap


def _own_history(facts, item: str, ev_based: bool | None, now: float | None, price_on, asof, cfg,
                 known_by) -> float | None:
    """Today's yield (EBIT/EV, or E/P for financials) as a percentile of the company's own fiscal year-ends over
    `ey_history_years` (market value from that day's price and shares); None with fewer than
    `ey_history_min_points` points, today included."""
    if now is None or price_on is None:
        return None
    fy = periods.annual(facts, item, known_by)
    fy = fy[fy.index >= asof - pd.DateOffset(years=cfg["ey_history_years"])]
    hist = []
    for end, flow in fy.items():
        px = price_on(end)
        sh = periods.instant(facts, "shares", known_by, on=end + timedelta(days=60))
        if px is None or sh is None or abs((sh.end - end).days) > 100:
            continue
        mc = px * sh.value
        if ev_based:
            d = _debt(facts, [periods.instant(facts, i, known_by, on=end) for i in DEBT])
            c = _v(periods.instant(facts, "cash", known_by, on=end))
            if c is None or d is None:
                continue
            ev = mc + d - c
            if ev <= 0:
                continue
            hist.append(flow / ev)
        elif mc > 0:
            hist.append(flow / mc)
    if len(hist) + 1 < cfg["ey_history_min_points"]:
        return None
    return 100.0 * sum(h < now for h in hist) / len(hist)


# ---------------- percentiles and scores ----------------

def score(table: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Percentiles, pillars and scores for a table with columns ticker, set (standard | financial), sector, member
    (counts as a peer) and `rank_<metric>`. Returns one row per ticker: pct_/basis_/peers_<metric>,
    q_<pillar>, quality, value, qv, q_n, v_n."""
    min_peers = cfg["min_sector_peers"]
    out = pd.DataFrame(index=table["ticker"])
    t = table.set_index("ticker")
    members = t[t["member"]]
    is_member = t["member"].astype(bool)
    for m in ALL_METRICS:
        col = f"rank_{m}"
        if col not in t:
            continue
        vals = pd.to_numeric(t[col], errors="coerce")
        have = members.assign(_v=pd.to_numeric(members[col], errors="coerce")).dropna(subset=["_v"])
        by_set = {k: np.sort(g["_v"].to_numpy()) for k, g in have.groupby("set")}
        by_sector = {k: np.sort(g["_v"].to_numpy()) for k, g in have[have["sector"].astype(bool)]
                     .groupby(["set", "sector"])}
        pct, basis, peers = {}, {}, {}
        for tk, v in vals.dropna().items():
            kind, sector = t.at[tk, "set"], t.at[tk, "sector"]
            sect = by_sector.get((kind, sector)) if sector else None
            use, b = (sect, "sector") if sect is not None and len(sect) >= min_peers else (by_set.get(kind), "universe")
            n = 0 if use is None else len(use)
            below = 0 if use is None else int(np.searchsorted(use, v, side="left"))   # strictly below
            if not is_member[tk]:            # not a member: ranked against the members, itself included
                n += 1
            if n < 2:
                continue
            pct[tk], basis[tk], peers[tk] = 100.0 * below / n, b, n
        out[f"pct_{m}"] = pd.Series(pct, dtype="float64")
        out[f"basis_{m}"] = pd.Series(basis, dtype="object")
        out[f"peers_{m}"] = pd.Series(peers, dtype="float64")

    qcfg, wq = cfg["quality"], cfg["quality"]["weights"]
    rows = []
    for tk, row in t.iterrows():
        kind = row["set"]
        pillars = {}
        for p, ms in QUALITY[kind].items():
            vals = [out.at[tk, f"pct_{m}"] for m in ms if f"pct_{m}" in out and pd.notna(out.at[tk, f"pct_{m}"])]
            pillars[p] = float(np.mean(vals)) if vals else None
        have = {p: v for p, v in pillars.items() if v is not None}
        ok = len(have) >= qcfg["min_pillars"] and all(p in have for p in qcfg.get("required", []))
        quality = sum(have[p] * wq[p] for p in have) / sum(wq[p] for p in have) if ok else None
        vcfg = cfg["financial_value" if kind == "financial" else "value"]
        comps = {m: out.at[tk, f"pct_{m}"] for m in VALUE[kind] if f"pct_{m}" in out and pd.notna(out.at[tk, f"pct_{m}"])}
        ok_v = len(comps) >= vcfg["min_components"] and any(m in comps for m in vcfg.get("required_any", []))
        wv = vcfg["weights"]
        value = sum(comps[m] * wv[m] for m in comps) / sum(wv[m] for m in comps) if ok_v else None
        rows.append({"ticker": tk, **{f"q_{p}": pillars.get(p) for p in PILLARS},
                     "quality": None if quality is None else round(quality, 1),
                     "value": None if value is None else round(value, 1),
                     "qv": round((quality + value) / 2, 1) if quality is not None and value is not None else None,
                     "q_n": len(have), "v_n": len(comps)})
    return out.join(pd.DataFrame(rows).set_index("ticker"))
