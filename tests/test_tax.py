"""The tax estimate for a year (tax.py) on the synthetic world: one average per person across their frie midler
accounts, an ETF that leaves the positive list (share income, then capital income and an ASK warning), a fund the
radar can't classify (named with its value, in no estimate), the aktiesparekonto's pool from the book, a year
without rules (bases, no tax), openings carried in and anchoring the chain after a year without rules, dividends
the prices show but nobody booked (unknown, not 0), and the pre-tax numbers unchanged."""
from __future__ import annotations

import openpyxl
import pandas as pd
import pytest

import world
from radar import config, config_schema, tax, userstore
from radar.market import Market
from radar.portfolios import performance, taxrules

HEADER = ["Skattemæssigt hjemsted/Tax residence", "ISIN-kode/-Code", "Navn andelsklasse/Name Shareclass"]
ISIN = "IE00B4L5Y983"
# The world of these tests ends on a fixed day: they trade well into "this year", which a new year hasn't room for.
IDX = pd.bdate_range(end="2026-11-27", periods=world.N)
LAST = IDX[-1]
YEAR = LAST.year
PREV = YEAR - 1


def poslist(tmp_data, sheets: dict[str, list[str]]) -> None:
    wb = openpyxl.Workbook()
    wb.active.title = "Forside"
    for name, isins in sheets.items():
        ws = wb.create_sheet(name)
        ws.append(HEADER)
        for i in isins:
            ws.append(["IE", i, "A fund"])
    wb.save(tmp_data / "positivliste.xlsx")


@pytest.fixture
def market(tmp_data, monkeypatch):
    monkeypatch.setattr(world, "IDX", IDX)
    world.install(tmp_data, monkeypatch)
    poslist(tmp_data, {str(PREV): [ISIN], str(YEAR): ["IE00B6R52259"]})   # THEME1 leaves the list this year
    return Market.load()


def pid(name: str) -> int:
    """A seeded portfolio's id (the store seeds ASK and frie midler on creation)."""
    userstore.connect().close()
    return userstore.portfolio_by_name(name)["id"]


def day(year: int, n: int) -> pd.Timestamp:
    return [d for d in IDX if d.year == year][n]


def px(market, sym, d) -> float:
    return float(market.closes[sym].loc[d])


def buy(portfolio, sym, d, q, market, fee=0.0, kind="BUY"):
    userstore.add_tx({"symbol": sym, "date": d.date().isoformat(), "type": kind, "quantity": q,
                      "price": px(market, sym, d), "fee": fee, "portfolio_id": portfolio})


def test_one_average_per_person_across_frie_midler_accounts(market):
    a = userstore.save_portfolio({"name": "Depot A", "kind": "frie_midler"})
    b = userstore.save_portfolio({"name": "Depot B", "kind": "frie_midler"})
    ask = pid("ASK")
    d1, d2, d3 = day(PREV, 5), day(PREV, 20), day(YEAR, 30)
    buy(a, "S2", d1, 10, market, fee=1)
    buy(b, "S2", d2, 10, market, fee=1)
    buy(ask, "S2", d2, 50, market)                             # the ASK's own: not in the average
    buy(a, "S2", d3, 5, market, fee=1, kind="SELL")
    r = tax.year_report(market, YEAR)
    acc = next(x for x in r["accounts"] if x["name"] == "Depot A")
    (sale,) = acc["realised"]
    cost = (10 * px(market, "S2", d1) + 1 + 10 * px(market, "S2", d2) + 1) * 6.5
    assert sale["basis"] == pytest.approx(cost / 20 * 5)
    assert sale["gain"] == pytest.approx((5 * px(market, "S2", d3) - 1) * 6.5 - cost / 4)
    me = next(p for p in r["persons"] if p["name"] == "Me")
    assert me["share_income"]["realised_gains"] == pytest.approx(sale["gain"])
    lim = taxrules.rules(YEAR).share_income.progression_limit
    assert me["share_income"]["tax"] == pytest.approx(0.27 * min(sale["gain"], lim) + 0.42 * max(0, sale["gain"] - lim))


def test_an_etf_that_leaves_the_positive_list(market):
    fm = pid("frie midler")
    ask = pid("ASK")
    userstore.save_instrument("THEME1", isin=ISIN)
    buy(fm, "THEME1", day(PREV, 3), 20, market)
    buy(ask, "THEME1", day(PREV, 3), 5, market)
    before = tax.year_report(market, PREV)
    (row,) = next(a for a in before["accounts"] if a["name"] == "frie midler")["lager"]
    assert row["tax_class"] == "pl_fund" and row["v_start"] == 0
    assert before["persons"][0]["bases"]["pl_gains"] == pytest.approx(row["gain"])
    assert before["persons"][0]["bases"]["capital_base"] == 0
    now = tax.year_report(market, YEAR)
    (row,) = next(a for a in now["accounts"] if a["name"] == "frie midler")["lager"]
    assert row["tax_class"] == "fund"
    assert now["persons"][0]["bases"]["capital_base"] == pytest.approx(row["gain"])
    assert now["persons"][0]["capital_income"]["tax"] is None                     # no rate given: no guess
    assert any("THEME1: not on the" in w for w in next(a for a in now["accounts"] if a["name"] == "ASK")["warnings"])


def test_a_fund_without_an_isin_is_named_and_left_out(market):
    fm = pid("frie midler")
    buy(fm, "THEME2", day(PREV, 3), 10, market)
    r = tax.year_report(market, YEAR)
    (u,) = r["unknown"]
    assert u["symbol"] == "THEME2" and u["value_dkk"] > 0 and "ISIN" in u["reason"]
    acc = next(a for a in r["accounts"] if a["name"] == "frie midler")
    me = r["persons"][0]
    assert acc["lager"] == [] and me["bases"]["capital_base"] is None                # it could be capital income
    assert me["capital_income"]["base"] is None and me["capital_income"]["tax"] is None and not me["complete"]
    assert any("THEME2 at the end of" in n for n in me["notes"])


def test_the_ask_pool_from_the_book(market):
    ask = pid("ASK")
    userstore.add_tx({"date": day(PREV, 1).date().isoformat(), "type": "DEPOSIT", "amount": 100_000, "portfolio_id": ask})
    buy(ask, "S1", day(PREV, 2), 100, market)
    userstore.add_tx({"date": day(YEAR, 10).date().isoformat(), "type": "DEPOSIT", "amount": 5_000, "portfolio_id": ask})
    r = tax.year_report(market, YEAR)
    pool = next(a for a in r["accounts"] if a["name"] == "ASK")["pool"]
    b = performance.book(userstore.transactions(portfolios=[ask]), market, "cash")
    v0 = float(b.value[b.value.index <= pd.Timestamp(PREV, 12, 31)].iloc[-1])
    v1 = float(b.value.iloc[-1])
    assert pool["v_start"] == pytest.approx(v0) and pool["v_end"] == pytest.approx(v1)
    assert pool["deposits"] == pytest.approx(5_000)
    assert pool["ret"] == pytest.approx(v1 - v0 - 5_000)
    assert pool["tax"] == pytest.approx(max(0.0, pool["ret"]) * 0.17)
    assert not r["complete_year"] and any("isn't over" in n for n in r["notes"])


def test_a_year_without_rules_shows_bases_and_no_tax(market, monkeypatch):
    no_rules_for(YEAR, monkeypatch)
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 5), 4, market, kind="SELL")
    r = tax.year_report(market, YEAR)
    assert r["rules"] is None and any(f"no rules for {YEAR}" in n for n in r["notes"])
    me = r["persons"][0]
    assert me["share_income"] is None and me["bases"]["realised_gains"] > 0 and not me["complete"]


def test_openings_are_carried_in(market):
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 5), 10, market, kind="SELL")
    gain = tax.year_report(market, YEAR)["persons"][0]["share_income"]["realised_gains"]
    me = userstore.tax_persons()[0]["id"]
    userstore.add_tax_opening({"year": PREV, "pool": "listed_loss", "tax_person_id": me, "amount": gain + 100})
    si = tax.year_report(market, YEAR)["persons"][0]["share_income"]
    assert si["listed_loss_in"] == pytest.approx(gain + 100)
    assert si["net"] == 0 and si["listed_loss_out"] == pytest.approx(100)


def no_rules_for(year: int, monkeypatch) -> None:
    raw = config.load_yaml("tax_dk.yaml")
    checked = config_schema.check_tax(raw)
    checked.years.pop(year, None)
    monkeypatch.setattr(taxrules, "load", lambda: checked)


def test_assumed_rules_give_a_tax_and_a_note(market, monkeypatch):
    checked = config_schema.check_tax({"years": {2026: config.load_yaml("tax_dk.yaml")["years"][2026],
                                                 2099: {"assumed_from": 2026}}})
    monkeypatch.setattr(taxrules, "rules", lambda year: checked.years[2099])
    r = tax.year_report(market, YEAR)
    assert r["rules"]["assumed_from"] == 2026 and r["rules"]["verified"] is None
    assert f"the rules for {YEAR} are assumed to be those of 2026, not checked" in r["notes"]


def test_an_opening_anchors_the_chain_after_a_year_without_rules(market, monkeypatch):
    no_rules_for(PREV, monkeypatch)
    fm, ask = pid("frie midler"), pid("ASK")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 5), 10, market, kind="SELL")
    userstore.add_tx({"date": day(PREV, 1).date().isoformat(), "type": "DEPOSIT", "amount": 50_000, "portfolio_id": ask})
    buy(ask, "S1", day(PREV, 2), 50, market)
    r = tax.year_report(market, YEAR)
    me, pool = r["persons"][0], next(a for a in r["accounts"] if a["name"] == "ASK")["pool"]
    assert me["share_income"] is None and pool["tax"] is None                          # the chain broke in PREV
    assert any(f"({PREV} has no estimate)" in n and f"årsopgørelse for {PREV}" in n for n in me["notes"])
    person = userstore.tax_persons()[0]["id"]
    userstore.add_tax_opening({"year": YEAR, "pool": "listed_loss", "tax_person_id": person, "amount": 0})
    userstore.add_tax_opening({"year": YEAR, "pool": "ask_negative_tax", "portfolio_id": ask, "amount": 300})
    r = tax.year_report(market, YEAR)
    si, pool = r["persons"][0]["share_income"], next(a for a in r["accounts"] if a["name"] == "ASK")["pool"]
    assert si is not None and si["listed_loss_in"] == 0 and si["negative_in"] == 0      # the pool not entered: 0
    assert pool["carried_in"] == 300 and pool["tax"] is not None


def test_an_opening_replaces_a_known_chain(market):
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(PREV, 40), 10, market, kind="SELL")
    loss = tax.year_report(market, PREV)["persons"][0]["share_income"]
    chained = tax.year_report(market, YEAR)["persons"][0]["share_income"]
    assert chained["listed_loss_in"] == pytest.approx(loss["listed_loss_out"])
    me = userstore.tax_persons()[0]["id"]
    userstore.add_tax_opening({"year": YEAR, "pool": "listed_loss", "tax_person_id": me, "amount": 1234})
    assert tax.year_report(market, YEAR)["persons"][0]["share_income"]["listed_loss_in"] == 1234   # the årsopgørelse wins


def test_an_opening_from_before_the_first_trade_counts(market):
    """A carried amount entered for a year before the first trade is not skipped: it counts from its year, which
    has no trade of its own, and what is left carries to the next year as after a year with a trade."""
    fm = pid("frie midler")
    buy(fm, "S2", day(YEAR, 5), 10, market)
    buy(fm, "S2", day(YEAR, 30), 10, market, kind="SELL")
    gain = tax.year_report(market, YEAR)["persons"][0]["share_income"]["realised_gains"]
    assert tax.year_report(market, YEAR)["persons"][0]["share_income"]["listed_loss_in"] == 0.0
    me = userstore.tax_persons()[0]["id"]
    userstore.add_tax_opening({"year": PREV, "pool": "listed_loss", "tax_person_id": me, "amount": gain + 100})
    r = tax.year_report(market, YEAR)["persons"][0]
    si = r["share_income"]
    assert si["listed_loss_in"] == pytest.approx(gain + 100) and si["net"] == 0.0
    assert si["listed_loss_out"] == pytest.approx(100.0) and r["bound"]["kind"] == "exact"
    assert si["tax"] == 0.0
    empty = tax.year_report(market, PREV)["persons"][0]
    assert empty["share_income"]["listed_loss_in"] == pytest.approx(gain + 100)
    assert empty["share_income"]["listed_loss_out"] == pytest.approx(gain + 100)
    assert empty["share_income"]["net"] == 0.0 and empty["bound"]["kind"] == "exact"
    assert any(f"no trade in {PREV}" in n for n in empty["notes"])


def test_an_opening_from_before_the_first_ask_trade_counts(market):
    """The same on an aktiesparekonto: negative tax carried in from a year before the first trade lowers the tax,
    and what is left carries to the next year."""
    ask = pid("ASK")
    userstore.add_tx({"date": day(YEAR, 10).date().isoformat(), "type": "DEPOSIT", "amount": 100_000,
                      "portfolio_id": ask})
    buy(ask, "S1", day(YEAR, 12), 80, market)
    userstore.add_tax_opening({"year": PREV, "pool": "ask_negative_tax", "portfolio_id": ask, "amount": 1_234})
    r = tax.year_report(market, YEAR)
    pool = next(a for a in r["accounts"] if a["name"] == "ASK")["pool"]
    assert pool["carried_in"] == pytest.approx(1_234.0)
    assert pool["tax"] == pytest.approx(max(0.0, pool["gross_tax"] - 1_234.0))
    before = tax.year_report(market, PREV)
    empty = next(a for a in before["accounts"] if a["name"] == "ASK")
    assert empty["pool"]["v_start"] == pytest.approx(0.0) and empty["pool"]["v_end"] == pytest.approx(0.0)
    assert empty["pool"]["carried_in"] == pytest.approx(1_234.0)
    assert empty["pool"]["carried_out"] == pytest.approx(1_234.0) and empty["pool"]["tax"] == pytest.approx(0.0)
    assert any(f"no trade in {PREV}" in n for n in empty["notes"])


def test_only_a_year_with_an_entered_amount_says_so(market):
    """The note about a year without a trade is for the year the amount was entered for: not for the years it is
    carried through, and not when nothing was entered."""
    fm, ask = pid("frie midler"), pid("ASK")

    def no_trade() -> tuple[list[str], list[str]]:
        r = tax.year_report(market, YEAR)
        acc = next(a for a in r["accounts"] if a["id"] == ask)
        return ([n for n in r["persons"][0]["notes"] if n.startswith("no trade in")],
                [n for n in acc["notes"] if n.startswith("no trade in")])

    assert no_trade() == ([], [])                    # no trades, nothing entered
    buy(fm, "S2", day(YEAR, 5), 10, market)
    buy(ask, "S2", day(YEAR, 5), 10, market)
    assert no_trade() == ([], [])
    me = userstore.tax_persons()[0]["id"]
    userstore.add_tax_opening({"year": PREV - 1, "pool": "listed_loss", "tax_person_id": me, "amount": 500})
    userstore.add_tax_opening({"year": PREV - 1, "pool": "ask_negative_tax", "portfolio_id": ask, "amount": 500})
    for notes in no_trade():
        assert len(notes) == 1 and notes[0].startswith(f"no trade in {PREV - 1}:")


def test_a_dividend_the_prices_show_but_nobody_booked(market):
    fm = pid("frie midler")
    ex = day(YEAR, 20)
    raw = market.closes.copy()
    raw.loc[raw.index < ex, "S2"] = raw.loc[raw.index < ex, "S2"] / 0.98             # a 2 % dividend on `ex`
    market._raw = raw
    buy(fm, "S2", day(PREV, 5), 10, market)
    r = tax.year_report(market, YEAR)
    me = r["persons"][0]
    assert me["bases"]["dividends"] is None and not me["complete"]
    assert any(f"S2 in frie midler: ex-dividend {ex.date()}" in n for n in me["notes"])
    userstore.add_tx({"symbol": "S2", "date": (ex + pd.Timedelta(days=3)).date().isoformat(), "type": "DIVIDEND",
                      "amount": 25.0, "portfolio_id": fm})
    me = tax.year_report(market, YEAR)["persons"][0]
    assert me["bases"]["dividends"] == pytest.approx(25.0) and not any("ex-dividend" in n for n in me["notes"])


def test_a_dividend_booked_in_one_account_does_not_hide_another(market):
    a = userstore.save_portfolio({"name": "Depot A", "kind": "frie_midler"})
    b = userstore.save_portfolio({"name": "Depot B", "kind": "frie_midler"})
    ex = day(YEAR, 20)
    raw = market.closes.copy()
    raw.loc[raw.index < ex, "S2"] = raw.loc[raw.index < ex, "S2"] / 0.98
    market._raw = raw
    buy(a, "S2", day(PREV, 5), 10, market)
    buy(b, "S2", day(PREV, 5), 100, market)
    userstore.add_tx({"symbol": "S2", "date": (ex + pd.Timedelta(days=3)).date().isoformat(), "type": "DIVIDEND",
                      "amount": 25.0, "portfolio_id": a})

    r = tax.year_report(market, YEAR)
    me = next(p for p in r["persons"] if p["name"] == "Me")
    assert me["bases"]["dividends"] is None and not me["complete"]
    assert me["bound"]["kind"] == "at_least"
    (act,) = [a for a in r["actions"] if a["kind"] == "dividend_unbooked"]
    assert act["portfolio_id"] == b and act["quantity"] == 100
    assert "S2 in Depot B" in act["message"]

    userstore.add_tx({"symbol": "S2", "date": (ex + pd.Timedelta(days=3)).date().isoformat(), "type": "DIVIDEND",
                      "amount": 250.0, "portfolio_id": b})
    after = next(p for p in tax.year_report(market, YEAR)["persons"] if p["name"] == "Me")
    assert after["bound"]["kind"] == "exact" and after["complete"]
    assert after["bases"]["dividends"] == pytest.approx(275.0)


def test_the_payment_window_matches_the_guide():
    assert tax.PAY_DAYS == 45            # quoted as "45 dage" in guide/brugervejledning/skat.md


def test_a_dividend_before_the_holding_is_not_missing(market):
    fm = pid("frie midler")
    ex = day(YEAR, 20)
    raw = market.closes.copy()
    raw.loc[raw.index < ex, "S2"] = raw.loc[raw.index < ex, "S2"] / 0.98
    market._raw = raw
    buy(fm, "S2", ex, 10, market)                                                      # bought on the ex-day: no dividend
    assert tax.year_report(market, YEAR)["persons"][0]["bases"]["dividends"] == 0


def test_pretax_numbers_are_unchanged(market):
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    p = userstore.get_portfolio(fm)
    before = performance.analyze(performance.portfolio_book(p, market), market)
    userstore.save_instrument("S2", isin="US0000000002", tax_class="stock")
    userstore.add_tax_opening({"year": PREV, "pool": "listed_loss", "tax_person_id": p["tax_person_id"], "amount": 1})
    tax.year_report(market, YEAR)
    performance.reset()
    assert performance.analyze(performance.portfolio_book(userstore.get_portfolio(fm), market), market) == before


# ---------------- what the Tax tab explains: bridge, bounds, actions, positions, the year's result ----------------

def test_the_bridge_sums_to_share_income_and_the_bound_is_exact(market):
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S1", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 5), 10, market, kind="SELL")
    buy(fm, "S1", day(YEAR, 8), 4, market, kind="SELL")
    me = tax.year_report(market, YEAR)["persons"][0]
    si = me["share_income"]
    assert me["bound"]["kind"] == "exact" and me["bound"]["tax"] == pytest.approx(si["tax"])
    assert me["bridge_basis"] == "estimate"
    assert sum(s["amount"] for s in me["bridge"]) == pytest.approx(si["net"])


def test_a_losing_year_lifts_the_bridge_to_zero():
    from radar.model import tax as tm
    si = tm.share_income([-500.0], 0.0, [-100.0], listed_loss_in=0, negative_in=50, low_rate=0.27, high_rate=0.42,
                         limit=79_400, listed_offsets=["realised", "dividends", "pl_lager"])
    steps = dict(tm.share_bridge(si))
    assert sum(steps.values()) == pytest.approx(si.net) == 0
    assert steps["pl_losses"] == -100 and steps["negative_carried"] == pytest.approx(100)


def test_unknown_carried_in_gives_at_most_and_names_why(market, monkeypatch):
    no_rules_for(PREV, monkeypatch)
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 5), 10, market, kind="SELL")
    r = tax.year_report(market, YEAR)
    me = r["persons"][0]
    assert me["share_income"] is None and me["bound"]["kind"] == "at_most" and me["bridge_basis"] == "carried_in_zero"
    (act,) = [a for a in r["actions"] if a["kind"] == "carried_in_missing" and a.get("person_id") == me["id"]]
    assert act["severity"] == "blocks" and f"no tax rules for {PREV}" in act["message"] and act["year"] == YEAR
    person = userstore.tax_persons()[0]["id"]
    userstore.add_tax_opening({"year": YEAR, "pool": "listed_loss", "tax_person_id": person, "amount": 1000})
    exact = tax.year_report(market, YEAR)["persons"][0]
    assert exact["bound"]["kind"] == "exact" and exact["share_income"]["tax"] <= me["bound"]["tax"] + 1e-9
    assert not any(a["kind"] == "carried_in_missing" for a in tax.year_report(market, YEAR)["actions"]
                   if a.get("person_id") == person)


def test_an_unbooked_dividend_gives_at_least_with_an_estimate(market):
    fm = pid("frie midler")
    ex = day(YEAR, 20)
    raw = market.closes.copy()
    raw.loc[raw.index < ex, "S2"] = raw.loc[raw.index < ex, "S2"] / 0.98             # a 2 % dividend on `ex`
    market._raw = raw
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 40), 5, market, kind="SELL")
    r = tax.year_report(market, YEAR)
    me = r["persons"][0]
    assert me["bound"]["kind"] == "at_least" and me["bound"]["tax"] == pytest.approx(me["share_income"]["tax"])
    (act,) = [a for a in r["actions"] if a["kind"] == "dividend_unbooked"]
    prev_raw = float(raw["S2"][raw.index < ex].iloc[-1])
    step = 1 / 0.98 - 1
    assert act["severity"] == "imprecise" and act["date"] == ex.date().isoformat() and act["quantity"] == 10
    assert act["estimate_dkk"] == pytest.approx(10 * step / (1 + step) * prev_raw * 6.5)
    userstore.add_tx({"symbol": "S2", "date": (ex + pd.Timedelta(days=3)).date().isoformat(), "type": "DIVIDEND",
                      "amount": act["estimate_dkk"], "portfolio_id": fm})
    after = tax.year_report(market, YEAR)["persons"][0]
    assert after["bound"]["kind"] == "exact" and after["share_income"]["tax"] >= me["bound"]["tax"] - 1e-9


def test_positions_add_up_to_the_bases_and_show_unrealised(market):
    fm = pid("frie midler")
    userstore.save_instrument("THEME1", isin="IE00B6R52259")                         # on this year's list
    buy(fm, "S2", day(PREV, 5), 10, market, fee=2)
    buy(fm, "S2", day(YEAR, 5), 4, market, fee=2, kind="SELL")
    buy(fm, "S1", day(YEAR, 3), 7, market)
    buy(fm, "THEME1", day(YEAR, 2), 5, market)
    userstore.add_tx({"symbol": "S1", "date": day(YEAR, 30).date().isoformat(), "type": "DIVIDEND", "amount": 73.0,
                      "withholding_tax": 27.0, "portfolio_id": fm})
    me = tax.year_report(market, YEAR)["persons"][0]
    rows = {x["symbol"]: x for x in me["positions"]}
    b = me["bases"]
    total = b["realised_gains"] - b["realised_losses"] + b["dividends"] + b["pl_gains"] - b["pl_losses"]
    assert sum(x["contribution"] for x in rows.values()) == pytest.approx(total)
    s2 = rows["S2"]
    assert s2["treatment"] == "realisation" and s2["sales"] == 1 and s2["quantity"] == 6
    cost = (10 * px(market, "S2", day(PREV, 5)) + 2) * 6.5
    assert s2["basis"] == pytest.approx(cost / 10 * 6)
    assert s2["unrealised"] == pytest.approx(s2["value"] - s2["basis"])
    assert rows["THEME1"]["treatment"] == "lager" and rows["THEME1"]["unrealised"] is None
    assert rows["S1"]["dividends"] == 73 and rows["S1"]["contribution"] == 100
    assert rows["S1"]["sales"] == 0


def test_the_years_result_is_bridged_to_the_tax_figures(market):
    fm = pid("frie midler")
    buy(fm, "S2", day(PREV, 5), 10, market)
    buy(fm, "S2", day(YEAR, 5), 4, market, kind="SELL")
    buy(fm, "S1", day(YEAR, 3), 7, market)
    res = next(a for a in tax.year_report(market, YEAR)["accounts"] if a["name"] == "frie midler")["result"]
    assert res["result"] == pytest.approx(res["v_end"] - res["v_start"] - res["buys"] + res["sales"] + res["dividends"])
    assert res["rest"] == pytest.approx(0, abs=1e-6)
    assert res["unrealised_start"] == pytest.approx(res["v_start"] - 10 * px(market, "S2", day(PREV, 5)) * 6.5)


def test_the_ask_bound_and_the_bank_note(market, monkeypatch):
    no_rules_for(PREV, monkeypatch)
    ask = pid("ASK")
    userstore.add_tx({"date": day(PREV, 1).date().isoformat(), "type": "DEPOSIT", "amount": 50_000, "portfolio_id": ask})
    buy(ask, "S1", day(PREV, 2), 50, market)
    r = tax.year_report(market, YEAR)
    acc = next(a for a in r["accounts"] if a["name"] == "ASK")
    assert acc["pool"]["tax"] is None and acc["bound"]["kind"] == "at_most"
    assert acc["bound"]["tax"] == pytest.approx(max(0.0, acc["pool"]["ret"]) * 0.17)
    kinds = {a["kind"] for a in r["actions"] if a.get("portfolio_id") == ask}
    assert {"carried_in_missing", "ask_settled_by_bank"} <= kinds
