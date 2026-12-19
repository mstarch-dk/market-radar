"""The portfolio X-ray (xray.py) on the noisy synthetic world: the same exposure and risk as a proposal for the same
holdings, unvalued positions left out of every weight, the coverage rules for risk, and cash only where a ledger
says what it is."""
from __future__ import annotations

import pandas as pd
import pytest

from conftest import with_settings
from radar import paths, propose, universe, userstore, xray
from radar.config_schema import check_index_funds
from radar.portfolios import exposure, performance
from radar.portfolios.exposure import DIMS
from radar.sources import constituents
from test_propose import _draft, ask, market  # noqa: F401 - the shared fixtures
from world import IDX


def test_xray_same_as_proposal(market, ask):  # noqa: F811
    """For the same holdings the X-ray and a proposal's "before" agree exactly: the exposure, and every risk figure,
    since each set of holdings is modelled on its own covariance (riskmodel.book_risk), never on one shared with
    the proposal's candidates."""
    with paths.TRANSACTIONS_FILE.open("a", encoding="utf-8") as f:                 # the world's holdings: its CSV
        f.write(f"S3,{IDX[150].date()},BUY,40,{market.closes['S3'].iloc[150]}\n")
    xr = xray.build(market, [ask["id"]])
    ev = propose.evaluate(market, _draft(market, ask)["draft_picks"], offline=True, light=True)
    before = ev["exposure"]["before"]
    for d in DIMS:
        assert {r["key"]: r["weight"] for r in xr["exposure"][d]["rows"] if r["weight"]} == pytest.approx(
            before["weights"][d])
        assert xr["exposure"][d]["coverage"] == before["coverage"][d]
    rb = ev["risk"]["before"]
    for k in ("vol_ann", "beta", "te_ann", "div_ratio", "coverage"):
        assert xr["risk"][k] == pytest.approx(rb[k], rel=1e-12), k
    assert {p["symbol"]: p["share_total"] for p in xr["risk"]["positions"]} == pytest.approx(rb["contributions"])
    assert {p["symbol"] for p in xr["risk"]["positions"]} == {"S1", "S3"}
    assert sum(p["share_total"] for p in xr["risk"]["positions"]) == pytest.approx(1)
    assert 1 < xr["concentration"]["effective_n"] < 2


def test_xray_missing_price_is_unvalued(market, ask):  # noqa: F811
    with paths.TRANSACTIONS_FILE.open("a", encoding="utf-8") as f:                 # the world's holdings: its CSV
        f.write(f"GONE,{IDX[210].date()},BUY,7,50.0\n")
    xr = xray.build(market, [ask["id"]])
    assert xr["totals"]["unvalued"] == [{"symbol": "GONE", "quantity": 7.0, "reason": "no price"}]
    assert "GONE" not in {c["symbol"] for c in xr["classes"]}            # in no weight, never valued at 0
    for d in DIMS:
        assert sum(r["weight"] for r in xr["exposure"][d]["rows"]) == pytest.approx(1)
    assert xr["risk"]["coverage"] == 1 and all(p["symbol"] != "GONE" for p in xr["risk"]["positions"])
    assert any("GONE" in n for n in xr["notes"])


def test_xray_score_tilts_leave_out_names_without_a_score(market, ask):  # noqa: F811
    """The value-weighted score uses only the holdings that have one, and names the rest; a holding without a
    score is never averaged in as 0."""
    notes: list[str] = []
    t = xray.score_tilt("score", {"A": 100.0, "B": 300.0}, {"A": 80.0, "B": None}, pd.Series([40.0, 50.0, 60.0, None]),
                   notes)
    assert t == {"key": "score", "value": 80.0, "median": 50.0, "coverage": 0.25, "missing": ["B"]}
    assert any("1 holding(s) without a momentum score" in n and "B" in n for n in notes)
    none = xray.score_tilt("qv", {"A": 1.0}, {}, pd.Series(dtype=float), [])
    assert none["value"] is None and none["median"] is None and none["coverage"] == 0

    xr = xray.build(market, [ask["id"]])
    assert {t["key"] for t in xr["tilts"]} == {"score", "qv"}
    value = {c["symbol"]: c["value_dkk"] for c in xr["classes"]}
    for t in xr["tilts"]:
        scored = sum(v for s, v in value.items() if s not in t["missing"])
        assert t["coverage"] == pytest.approx(scored / sum(value.values()))
        assert t["value"] is None or 0 <= t["value"] <= 100


def test_xray_low_coverage_hides_risk(market, ask, monkeypatch):  # noqa: F811
    with_settings(monkeypatch, base=market.cfg, risk={"xray": {"min_coverage": 1.01}})
    hidden = xray.build(market, [ask["id"]])
    assert hidden["risk"] is None and any("Risk figures not shown" in n for n in hidden["notes"])
    with_settings(monkeypatch, base=market.cfg, risk={"xray": {"min_coverage": 0.0, "warn_coverage": 1.01}})
    warned = xray.build(market, [ask["id"]])
    assert warned["risk"]["warn"] is True and warned["risk"]["vol_ann"] is not None
    assert all(warned["exposure"][d]["warn"] is True for d in ("sector", "region", "currency"))


def test_xray_cash_lines(market, ask):  # noqa: F811
    implicit = xray.build(market, [ask["id"]])
    assert implicit["totals"]["cash_dkk"] is None
    assert any("No cash ledger" in n and ask["name"] in n for n in implicit["notes"])
    userstore.add_tx({"date": IDX[150].date().isoformat(), "type": "DEPOSIT", "amount": 1_000_000.0,
                      "portfolio_id": ask["id"]})
    ledger = xray.build(market, [ask["id"]])
    rows = userstore.transactions(portfolios=[ask["id"]])
    assert ledger["totals"]["cash_dkk"] == pytest.approx(float(performance.cash_balance(rows, market)[0].iloc[-1]))
    assert 0 < ledger["totals"]["cash_dkk"] < 1_000_000
    assert not any("No cash ledger" in n for n in ledger["notes"])

    userstore.add_tx({"date": IDX[210].date().isoformat(), "type": "WITHDRAW", "amount": 2_000_000.0,
                      "portfolio_id": ask["id"]})
    negative = xray.build(market, [ask["id"]])
    assert negative["totals"]["cash_dkk"] < 0
    assert "The cash ledger is negative: more was bought than paid in" in negative["notes"]


def test_xray_of_nothing_is_a_view_with_a_note(market):  # noqa: F811
    pid = userstore.save_portfolio({"name": "EMPTY", "mode": "real", "kind": "ask"})
    xr = xray.build(market, [pid])
    assert xr["risk"] is None and xr["classes"] == [] and xr["totals"]["invested_dkk"] == 0
    assert xr["selection"] == {"ids": [pid], "names": ["EMPTY"], "scope": None}
    assert xr["totals"] == {"invested_dkk": 0, "cash_dkk": None, "unvalued": []}
    assert xr["notes"] == ["No valued holdings in this selection"]


def test_xray_missing_acwi_weights_says_active_weights_are_unavailable(market, ask, monkeypatch):  # noqa: F811
    monkeypatch.setattr(constituents, "acwi_weights", lambda **_: None)
    xr = xray.build(market, [ask["id"]])
    assert "ACWI's own weights are unknown (no holdings file): active weights not shown" in xr["notes"]
    for d in DIMS:
        rows = xr["exposure"][d]["rows"]
        assert rows and all(r["acwi"] is None and r["active"] is None for r in rows)


def test_xray_unknown_holding_names_the_missing_classification(market, ask, monkeypatch):  # noqa: F811
    with paths.TRANSACTIONS_FILE.open("a", encoding="utf-8") as f:
        f.write(f"S2,{IDX[200].date()},BUY,100,{market.closes['S2'].iloc[200]}\n")
    sectors = universe.sectors

    def without_s2_sector(tickers):
        out = sectors(tickers).copy()
        if "S2" in out.index:
            out.loc["S2", "sector"] = ""
        return out

    monkeypatch.setattr(universe, "sectors", without_s2_sector)
    xr = xray.build(market, [ask["id"]])
    unknown = next(c for c in xr["classes"] if c["symbol"] == "S2")
    assert unknown["class"] == "unknown"
    assert any(n.startswith("S2: neither a known fund nor a stock with a sector") and
               "config/index_funds.yaml" in n for n in xr["notes"])
    missing_share = unknown["value_dkk"] / xr["totals"]["invested_dkk"]
    for d in DIMS:
        assert xr["exposure"][d]["coverage"] == pytest.approx(1 - missing_share)
        assert xr["exposure"][d]["note"] == (
            f"{missing_share:.0%} of the value can't be placed by {d} (funds not looked through, or unknown)")


def test_xray_missing_dkk_rate_is_left_out_of_holdings_and_cash(market, ask):  # noqa: F811
    userstore.add_tx({"date": IDX[150].date().isoformat(), "type": "DEPOSIT", "amount": 1_000.0,
                      "portfolio_id": ask["id"]})
    rows = userstore.transactions(portfolios=[ask["id"]])
    expected_problems = sum(r["type"] in ("BUY", "SELL") for r in rows)
    assert expected_problems > 0
    market.closes = market.closes.drop(columns=["USDDKK=X"])

    xr = xray.build(market, [ask["id"]])
    assert xr["totals"]["invested_dkk"] == 0 and xr["totals"]["cash_dkk"] == 1_000
    assert [(u["symbol"], u["reason"]) for u in xr["totals"]["unvalued"]] == [("S1", "no DKK rate")]
    assert xr["totals"]["unvalued"][0]["quantity"] > 0
    assert f"{ask['name']}: {expected_problems} cash row(s) without a DKK rate are left out of its cash" in xr["notes"]


def test_xray_without_a_historical_book_leaves_realised_risk_missing(market):  # noqa: F811
    pid = userstore.save_portfolio({"name": "FUTURE", "mode": "real", "kind": "ask"})
    userstore.add_tx({"symbol": "S1", "date": (IDX[-1] + pd.Timedelta(days=1)).date().isoformat(), "type": "BUY",
                      "quantity": 2, "price": float(market.closes["S1"].iloc[-1]), "portfolio_id": pid})
    xr = xray.build(market, [pid])
    assert xr["totals"]["invested_dkk"] > 0 and xr["risk"] is not None
    assert xr["risk"]["realised_vol_1y"] is None and xr["risk"]["realised_max_dd_1y"] is None


def test_xray_without_benchmark_return_history_has_no_factor_note(market, ask):  # noqa: F811
    market.closes["ACWI"] = market.closes["ACWI"].where(market.closes.index >= market.closes.index[-10])
    xr = xray.build(market, [ask["id"]])
    assert xr["factors"] is None and xr["risk"] is None
    assert not any("Factor tilts are a regression" in n for n in xr["notes"])
    assert any(n.startswith("Risk figures not shown: none of the invested value") for n in xr["notes"])


def test_xray_world_fund_concentration_has_a_caveat(market, ask):  # noqa: F811
    with paths.TRANSACTIONS_FILE.open("a", encoding="utf-8") as f:
        f.write(f"ACWI,{IDX[200].date()},BUY,3,{market.closes['ACWI'].iloc[200]}\n")
    xr = xray.build(market, [ask["id"]])
    acwi_value = next(c["value_dkk"] for c in xr["classes"] if c["symbol"] == "ACWI")
    assert xr["concentration"]["world_fund_weight"] == pytest.approx(acwi_value / xr["totals"]["invested_dkk"])
    assert 0 < xr["concentration"]["world_fund_weight"] < 1
    assert ("A world or index fund counts as one position in the concentration figures, which understates how spread "
            "out it is") in xr["notes"]


def test_xray_index_fund_notes_include_hedging_and_index_caveats(market, ask, monkeypatch):  # noqa: F811
    with paths.TRANSACTIONS_FILE.open("a", encoding="utf-8") as f:
        for symbol in ("S2", "S3", "S4"):
            f.write(f"{symbol},{IDX[200].date()},BUY,100,{market.closes[symbol].iloc[200]}\n")
    meta = pd.DataFrame({
        "class": ["index_fund", "stock", "fund", "index_fund"],
        "sector": "Technology", "region": "us", "currency": "USD",
        "sector_weights": None, "region_weights": None, "currency_weights": None, "detail_asof": None,
    }, index=pd.Index(["S1", "S2", "S3", "S4"], name="ticker"))
    monkeypatch.setattr(exposure, "ticker_meta", lambda tickers, prices: meta.loc[list(tickers)])
    cfg = check_index_funds({
        "indexes": {"world": {"label": "MSCI World", "countries": "all", "note": "large and mid caps only"},
                    "em": {"label": "MSCI EM", "countries": "all"}},
        "funds": {"S1": {"name": "World", "index": "world", "hedged": "DKK"},
                  "S2": {"name": "Ignored stock", "index": "world"},
                  "S3": {"name": "EM", "index": "em"}}})
    monkeypatch.setattr(xray, "index_funds", lambda: cfg)

    xr = xray.build(market, [ask["id"]])
    assert ("S1: counted as MSCI World (ACWI's holdings in its countries), hedged to DKK; large and mid caps only"
            in xr["notes"])
    assert ("S3: an index fund (MSCI EM), but ACWI's holdings are unknown, so it isn't looked through"
            in xr["notes"])
    assert not any(n.startswith(("S2:", "S4:")) for n in xr["notes"])


def test_xray_cache_reuses_and_invalidates_results(market, ask, monkeypatch, tmp_path):  # noqa: F811
    """A lightweight build stand-in makes cache hits and eviction observable without dozens of full X-rays."""
    calls = []

    def build(m, ids, scope):
        calls.append((tuple(ids), scope))
        return {"ids": list(ids), "scope": scope, "version": userstore.transactions_version(), "call": len(calls)}

    monkeypatch.setattr(xray, "build", build)
    scope = f"tag-{tmp_path}"
    first = xray.cached(market, [ask["id"]], scope)
    assert first["ids"] == [ask["id"]] and first["scope"] == scope and first["call"] == 1
    assert xray.cached(market, [ask["id"]], scope) is first and len(calls) == 1

    userstore.add_tx({"date": IDX[150].date().isoformat(), "type": "DEPOSIT", "amount": 100.0,
                      "portfolio_id": ask["id"]})
    edited = xray.cached(market, [ask["id"]], scope)
    assert edited["call"] == 2 and edited["version"] != first["version"]
    for n in range(33):
        xray.cached(market, [ask["id"]], f"{scope}-{n}")
    rebuilt = xray.cached(market, [ask["id"]], scope)
    assert rebuilt is not edited and rebuilt["call"] == 36 and rebuilt["version"] == edited["version"]
