"""SKAT's fields for shares and securities (model/taxfields.py, through tax.year_report): each sale, dividend and
lager amount in the one field its class, ISIN country and depot give; a part that can't be placed or valued makes
its fields missing with the reason (never a partial sum or 0); fields the radar can't hold are named, not 0; the
fields add up to the estimate's own bases; dividends count before the tax withheld."""
from __future__ import annotations

import pytest

from radar import tax, userstore
from radar.model import taxfields as tf
from test_tax import ISIN, PREV, buy, day, pid
from test_tax import market as market  # noqa: F401  (the fixture)

DK, US, IE, ES = "DK0062498333", "US0378331005", "IE00B4L5Y983", "ES0113900J37"


def by(fields) -> dict:
    return {f.field if hasattr(f, "field") else f["field"]: f for f in fields}


def sale(sym, gain, cls="stock", pid_=1):
    return {"symbol": sym, "portfolio_id": pid_, "gain": gain, "tax_class": cls, "date": "2025-05-01"}


def div(sym, amount, wh, cls="stock", pid_=1):
    return {"symbol": sym, "portfolio_id": pid_, "amount": amount, "withholding_tax": wh, "tax_class": cls,
            "date": "2025-04-01"}


ISINS = {"NOVO": DK, "AAPL": US, "IEFUND": IE, "SAN": ES, "DKPL": "DK0060189041"}


def test_each_amount_goes_in_its_field():
    p = tf.place([sale("NOVO", 100.0), sale("AAPL", -40.0), sale("DKFUND", 7.0, "dk_distributing")],
                 [div("NOVO", 73.0, 27.0), div("AAPL", 85.0, 15.0), div("SAN", 81.0, 19.0),
                  div("IEFUND", 10.0, 0.0, "pl_fund")],
                 [{"symbol": "IEFUND", "portfolio_id": 1, "gain": 500.0, "tax_class": "pl_fund"},
                  {"symbol": "DKPL", "portfolio_id": 1, "gain": -20.0, "tax_class": "pl_fund"}],
                 300.0, isins=ISINS, depots={1: "dk"}, countries_503=["ES"])
    f = by(p.fields)
    assert f["501"].amount == 100.0                     # before the Danish 27 %
    assert f["502"].amount == 107.0                     # a Danish share and a Danish distributing fund
    assert f["504"].amount == -40.0                     # a loss with minus
    assert f["509"].amount == 110.0                     # AAPL 100 + IEFUND 10, before tax
    assert f["540"].amount == 15.0
    assert f["503"].amount == 100.0                     # Spain goes in 503 ...
    assert [e["symbol"] for e in p.elsewhere] == ["SAN"]     # ... its tax isn't put in 540
    assert f["375"].amount == 500.0 and f["345"].amount == -20.0
    assert f["849"].amount == 300.0
    assert f["505"].amount == 0.0 and f["539"].amount == 0.0
    assert all(f[k].status == "not_tracked" and f[k].amount is None for k in tf.NOT_TRACKED)
    assert p.actions == []


def test_what_cant_be_placed_is_missing_never_a_partial_sum():
    p = tf.place([sale("NOISIN", 50.0)], [div("AAPL", 85.0, None), div("NOVO", 73.0, 27.0, pid_=2)], [], None,
                 isins=ISINS, depots={1: "dk", 2: None}, countries_503=["ES"])
    f = by(p.fields)
    assert f["502"].amount is None and f["504"].amount is None and "no ISIN" in f["502"].missing[0]
    assert f["509"].amount is None and f["540"].amount is None          # the tax withheld isn't entered
    assert f["501"].amount is None and f["505"].amount is None          # the depot isn't said
    assert f["849"].status == "missing"
    assert {a["kind"] for a in p.actions} == {"isin_missing", "withholding_missing", "depot_missing"}


def test_a_dividend_the_prices_show_but_nobody_booked_leaves_its_fields_missing():
    p = tf.place([], [], [], 0.0, isins=ISINS, depots={1: "dk"}, countries_503=["ES"],
                 unbooked=[{"symbol": "AAPL", "portfolio_id": 1, "tax_class": "stock", "date": "2025-02-07"}])
    f = by(p.fields)
    assert f["509"].amount is None and f["540"].amount is None and "no dividend is booked" in f["509"].missing[0]
    assert f["501"].amount == 0.0 and not any(a["kind"] == "withholding_missing" for a in p.actions)


def test_a_foreign_dividend_waits_for_a_verified_503_list():
    p = tf.place([], [div("AAPL", 85.0, 15.0)], [], 0.0, isins=ISINS, depots={1: "dk"}, countries_503=None)
    f = by(p.fields)
    assert f["509"].amount is None and f["503"].amount is None and "503" in f["509"].missing[0]


def test_funds_off_the_list_are_capital_income_outside_the_fields():
    p = tf.place([], [div("OFF", 9.0, 1.0, "fund")], [{"symbol": "OFF", "portfolio_id": 1, "gain": 30.0,
                                                        "tax_class": "fund"}],
                 0.0, isins={"OFF": "LU0000000000"}, depots={1: "dk"}, countries_503=[])
    assert p.capital["amount"] == 40.0
    assert all(f.amount in (0.0, None) for f in p.fields)


def test_the_year_report_fills_the_fields_from_its_own_rows(market):
    fm = pid("frie midler")
    userstore.save_portfolio({"depot": "dk"}, fm)
    userstore.save_instrument("S1", isin=DK)
    userstore.save_instrument("S2", isin=US)
    userstore.save_instrument("THEME1", isin=ISIN)
    buy(fm, "S1", day(PREV, 3), 10, market)
    buy(fm, "S2", day(PREV, 3), 10, market)
    buy(fm, "THEME1", day(PREV, 3), 10, market)
    buy(fm, "S1", day(PREV, 40), 4, market, kind="SELL")
    buy(fm, "S2", day(PREV, 40), 4, market, kind="SELL")
    userstore.add_tx({"symbol": "S2", "date": day(PREV, 30).date().isoformat(), "type": "DIVIDEND", "amount": 85.0,
                      "withholding_tax": 15.0, "portfolio_id": fm})
    r = tax.year_report(market, PREV)
    me = r["persons"][0]
    f = by(me["fields"])
    acc = next(a for a in r["accounts"] if a["name"] == "frie midler")
    gains = {s["symbol"]: s["gain"] for s in acc["realised"]}
    assert f["502"]["amount"] == pytest.approx(gains["S1"], abs=0.01)
    assert f["504"]["amount"] == pytest.approx(gains["S2"], abs=0.01)
    assert f["375"]["amount"] == pytest.approx(acc["lager"][0]["gain"], abs=0.01)
    assert f["540"]["amount"] == 15.0
    b = me["bases"]
    if b["dividends"] is not None:                       # booked before tax: 100, not the 85 credited
        assert b["dividends"] == pytest.approx(100.0)
        assert f["509"]["amount"] == pytest.approx(100.0)
    realised = (f["502"]["amount"] or 0) + (f["504"]["amount"] or 0)
    assert realised == pytest.approx(b["realised_gains"] - b["realised_losses"], abs=0.02)


def test_a_dividend_row_keeps_its_withholding_tax(market):
    fm = pid("frie midler")
    tid = userstore.add_tx({"symbol": "S2", "date": "2025-01-02", "type": "DIVIDEND", "amount": 85.0,
                            "withholding_tax": 15.0, "portfolio_id": fm})
    assert userstore.get_tx(tid)["withholding_tax"] == 15.0
    text = userstore.export_transactions_csv()
    assert "withholding_tax" in text.splitlines()[0]
    userstore.import_transactions_csv(text)
    (row,) = [t for t in userstore.transactions(portfolios=[fm]) if t["type"] == "DIVIDEND"]
    assert row["withholding_tax"] == 15.0
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):          # only a dividend has a tax withheld
        userstore.add_tx({"date": "2025-01-02", "type": "DEPOSIT", "amount": 5.0, "withholding_tax": 1.0,
                          "portfolio_id": fm})

