"""Importing trades from broker exports on the synthetic world: reading odd files, matching instruments to
Yahoo symbols, previewing without writing, committing as one import, and undoing it."""
import io
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import world
from fakes import LOCAL
from radar import api, importers, net, ops, userstore
from radar.reporting import dashboard
from radar.sources import ingest
from world import IDX

YAHOO_SEARCH = importers.yahoo_search   # before the fixture below stubs it

D1, D2 = IDX[150].date(), IDX[220].date()
P1, P2 = 100 * 1.0006 ** 150, 100 * 1.0006 ** 220            # S4's closes on those days


@pytest.fixture
def client(tmp_data, monkeypatch):
    world.install(tmp_data, monkeypatch)
    monkeypatch.setattr(ingest, "update_prices", lambda tickers, progress=None: {})
    api.reset()
    dashboard.reset()
    monkeypatch.setattr(importers, "yahoo_search", lambda q: [])     # no network
    return TestClient(api.app, base_url=LOCAL)


def _dk(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def generic_csv() -> bytes:                         # semicolons, decimal commas, Danish words, Windows-1252
    rows = ["Dato;Type;Symbol;Antal;Kurs;Kurtage",
            f"{D1:%d-%m-%Y};Køb;S4;10;{_dk(P1)};29,00",
            f"{D2:%d-%m-%Y};Salg;S4;4;{_dk(P2)};29,00",
            f"{D2:%d-%m-%Y};Udbytte;S4;;12,50;"]
    return "\n".join(rows).encode("cp1252")


def nordnet_tsv() -> bytes:                          # Nordnet-style: UTF-16, tabs, ISIN and portfolio columns
    rows = ["Id\tHandelsdag\tDepot\tTransaktionstype\tVærdipapirer\tISIN\tAntal\tKurs\tSamlede afgifter\tValuta",
            f"901\t{D1:%Y-%m-%d}\tAktiesparekonto\tKØBT\tSome Corp\tUS0000000004\t5\t{_dk(P1)}\t19\tUSD"]
    return ("\n".join(rows)).encode("utf-16")


def _preview(client, body, **params):
    r = client.post("/api/portfolio/import/preview", content=body, params={"filename": "x.csv", **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_number_date_and_symbol_helpers():
    assert importers.parse_number("1.234,56") == 1234.56 and importers.parse_number("1,234.56") == 1234.56
    assert importers.parse_number("1 234,5 DKK") == 1234.5 and importers.parse_number("") is None
    assert importers.parse_date("05.01.2026") == "2026-01-05" and importers.parse_date("20260105") == "2026-01-05"
    assert importers.saxo_to_yahoo("NOVOb:xcse") == "NOVO-B.CO" and importers.saxo_to_yahoo("AAPL:xnas") == "AAPL"
    assert importers.saxo_to_yahoo("ABC:nowhere") is None


def _date_csv(*dates: str) -> bytes:
    rows = ["Date;Type;Symbol;Quantity;Price", *[f"{d};BUY;S4;1;100" for d in dates]]
    return "\n".join(rows).encode()


def _date_rows(*dates: str) -> list[dict]:
    df = importers.read_table(_date_csv(*dates))
    rows, _ = importers.normalize(df, importers.map_columns(list(df.columns), importers.GENERIC))
    return rows


def test_a_date_that_shows_month_first_sets_the_order_for_the_whole_column(client):
    pv = _preview(client, _date_csv("03/14/2025", "03/04/2025"))
    assert [r["date"] for r in pv["rows"]] == ["2025-03-14", "2025-03-04"]


def test_a_date_column_without_order_evidence_still_uses_day_first():
    rows = _date_rows("03/04/2025", "04/05/2025")
    assert [r["date"] for r in rows] == ["2025-04-03", "2025-05-04"]


def test_year_first_dates_keep_their_order_in_a_day_first_column():
    rows = _date_rows("14/03/2025", "2025/04/03", "2025.05.04")
    assert [r["date"] for r in rows] == ["2025-03-14", "2025-04-03", "2025-05-04"]


def test_contradictory_date_orders_are_errors_in_the_preview(client):
    body = _date_csv("03/14/2025", "14/03/2025")
    pv = _preview(client, body)
    assert pv["counts"]["errors"] == 2
    for row in pv["rows"]:
        assert row["date"] is None
        assert any(i["level"] == "error" and i["field"] == "date" and "order" in i["message"]
                   for i in row["issues"])
    r = client.post("/api/portfolio/import/commit", content=body, params={"filename": "x.csv"})
    assert r.status_code == 422


def test_rows_that_are_not_imported_keep_their_reason_when_the_dates_contradict_each_other(client):
    rows = ["Date;Type;Symbol;Quantity;Price;Net amount", "14/03/2025;BUY;S4;1;100;", "03/14/2025;TRANSFER;S4;1;100;",
            "03/04/2025;INTEREST;;;;-25.50", "03/04/2025;DEPOSIT;;;;500"]
    buy, transfer, paid, deposit = _preview(client, "\n".join(rows).encode())["rows"]
    assert "not a buy or sell" in transfer["skip"] and "negative interest" in paid["skip"]
    assert transfer["issues"] == paid["issues"] == []
    for row in (buy, deposit):
        assert row["skip"] is None and [i["field"] for i in row["issues"]] == ["date"]


def test_generic_file_preview_writes_nothing(client):
    pv = _preview(client, generic_csv())
    assert pv["preset"] is None and pv["mapping"]["quantity"] == "Antal" and pv["mapping"]["price"] == "Kurs"
    trades = [r for r in pv["rows"] if not r["skip"]]
    assert [(r["type"], r["quantity"], r["date"]) for r in trades] == [("BUY", 10, D1.isoformat()), ("SELL", 4, D2.isoformat())]
    assert trades[0]["price"] == pytest.approx(round(P1, 2)) and trades[0]["fee"] == 29
    assert "a dividend without a cash amount" in [r for r in pv["rows"] if r["skip"]][0]["skip"]   # not silently dropped
    assert pv["counts"] == {"rows": 3, "new": 2, "duplicates": 0, "skipped": 1, "errors": 0, "warnings": 0}
    assert userstore.transactions(symbol="S4") == []                        # preview only


def test_commit_reimport_and_undo(client):
    r = client.post("/api/portfolio/import/commit", content=generic_csv(), params={"filename": "trades.csv"}).json()
    assert r["added"] == 2 and r["source"] == "csv"
    pos = {p["symbol"]: p for p in client.get("/api/portfolio/positions").json()["total"]}
    assert pos["S4"]["quantity"] == 6
    again = _preview(client, generic_csv())
    assert again["counts"]["duplicates"] == 2 and again["counts"]["new"] == 0
    imp = client.get("/api/portfolio/imports").json()[0]
    assert imp["file_name"] == "trades.csv" and imp["rows_now"] == 2
    assert client.delete(f"/api/portfolio/imports/{imp['id']}").json() == 2
    assert userstore.transactions(symbol="S4") == []


def test_nordnet_preset_isin_matching_and_a_new_portfolio(client, monkeypatch):
    monkeypatch.setattr(importers, "yahoo_search", lambda q: [{"symbol": "S4", "name": "Some Corp", "exchange": "NYSE"}])
    pv = _preview(client, nordnet_tsv())
    assert pv["preset"] == "nordnet" and pv["verified"] is False
    m = pv["symbols"][0]
    assert m["isin"] == "US0000000004" and m["chosen"] == "S4" and m["certain"] is False   # a search hit: confirm it
    row = pv["rows"][0]
    assert row["portfolio"] == "Aktiesparekonto" and row["ext_ref"] == "901" and row["fee"] == 19
    assert pv["new_portfolios"] == ["Aktiesparekonto"]
    r = client.post("/api/portfolio/import/commit", content=nordnet_tsv(),
                    params={"filename": "nordnet.csv", "symbols": json.dumps({"US0000000004": "S4"})})
    assert r.status_code == 200 and r.json()["added"] == 1
    new = userstore.portfolio_by_name("Aktiesparekonto")
    assert new["mode"] == "real" and new["n_tx"] == 1
    assert userstore.mapped_symbol("US0000000004") == "S4"                 # remembered for next time
    monkeypatch.setattr(importers, "yahoo_search", lambda q: [])
    assert _preview(client, nordnet_tsv())["symbols"][0]["candidates"][0]["how"] == "remembered"


def test_a_failed_yahoo_search_is_not_no_match(client, monkeypatch):
    def down(*a, **kw):
        raise ConnectionError("yahoo is down")
    monkeypatch.setattr(importers, "yahoo_search", YAHOO_SEARCH)                     # the real one, over a broken Yahoo
    monkeypatch.setattr(net, "yf", lambda: type("Yf", (), {"Search": staticmethod(down)}))
    m = _preview(client, nordnet_tsv())["symbols"][0]
    assert m["candidates"] == [] and m["search_failed"] is True
    assert any("Yahoo search" in e["message"] for e in ops.events())
    monkeypatch.setattr(importers, "yahoo_search", lambda q: [])
    assert _preview(client, nordnet_tsv())["symbols"][0]["search_failed"] is False   # no match is just no match


def test_excel_and_unknown_symbols_block_the_commit(client):
    buf = io.BytesIO()
    pd.DataFrame({"Date": [D1.isoformat()], "Side": ["BUY"], "Ticker": ["NOPE"], "Qty": [1], "Price": [10]}).to_excel(buf, index=False)
    pv = _preview(client, buf.getvalue(), filename="t.xlsx")
    assert pv["rows"][0]["issues"][0]["field"] == "symbol" and pv["counts"]["errors"] == 1
    r = client.post("/api/portfolio/import/commit", content=buf.getvalue(), params={"filename": "t.xlsx"})
    assert r.status_code == 422 and "errors" in r.json()["detail"]["message"]


def test_a_sale_after_its_buy_in_the_same_file_is_fine_but_an_oversale_is_not(client):
    bad = generic_csv().replace(b";Salg;S4;4;", b";Salg;S4;40;")
    pv = _preview(client, bad)
    sale = [r for r in pv["rows"] if r["type"] == "SELL"][0]
    assert sale["issues"][0]["field"] == "quantity" and pv["counts"]["errors"] == 1


@pytest.mark.parametrize("same_day", [False, True], ids=["later-sale", "same-day"])
@pytest.mark.parametrize("sale_first", [False, True], ids=["buy-first", "sale-first"])
def test_file_row_order_does_not_change_date_based_coverage(client, same_day, sale_first):
    buy_day = D2 if same_day else D1
    rows = [(D2, "SELL", 4, P2), (buy_day, "BUY", 10, P2 if same_day else P1)]
    if not sale_first:
        rows.reverse()
    body = ("Date;Type;Symbol;Quantity;Price\n" + "\n".join(
        f"{day.isoformat()};{kind};S4;{quantity};{price:.2f}" for day, kind, quantity, price in rows) + "\n").encode()
    pv = _preview(client, body)
    assert [(r["type"], r["date"]) for r in pv["rows"]] == [(kind, day.isoformat()) for day, kind, _, _ in rows]
    assert pv["counts"]["errors"] == 0

    r = client.post("/api/portfolio/import/commit", content=body, params={"filename": "ordered.csv"})
    assert r.status_code == 200 and r.json()["added"] == 2
    positions = client.get("/api/portfolio/positions").json()
    assert positions["warnings"] == {}
    assert next(p for p in positions["total"] if p["symbol"] == "S4")["quantity"] == 6


def test_a_later_buy_does_not_cover_an_earlier_sale(client):
    body = (f"Date;Type;Symbol;Quantity;Price\n"
            f"{D2.isoformat()};BUY;S4;10;{P2:.2f}\n"
            f"{D1.isoformat()};SELL;S4;4;{P1:.2f}\n").encode()
    pv = _preview(client, body)
    sale = next(r for r in pv["rows"] if r["type"] == "SELL")
    assert any(i["level"] == "error" and i["field"] == "quantity" for i in sale["issues"])
    r = client.post("/api/portfolio/import/commit", content=body, params={"filename": "uncovered.csv"})
    assert r.status_code == 422


def _stored(client, *trades: tuple) -> list[tuple]:
    """Import these rows (day, type, quantity, price) of S4 and return what is stored, with the average price."""
    body = ("Date;Type;Symbol;Quantity;Price\n" + "\n".join(
        f"{day.isoformat()};{kind};S4;{quantity};{price:.2f}" for day, kind, quantity, price in trades) + "\n").encode()
    r = client.post("/api/portfolio/import/commit", content=body, params={"filename": "day.csv", "confirm": "true"})
    assert r.status_code == 200, r.text
    position = next(p for p in client.get("/api/portfolio/positions").json()["total"] if p["symbol"] == "S4")
    return [(t["type"], t["quantity"]) for t in userstore.transactions(symbol="S4")] + [round(position["avg_price"], 2)]


# the day's trades in the order they were made, on top of 10 shares bought earlier
@pytest.mark.parametrize("day, average", [
    ([("SELL", 10), ("BUY", 5)], P2),                                   # sold all, bought again: a new position
    ([("BUY", 10), ("SELL", 5)], (round(P1, 2) + round(P2, 2)) / 2),    # bought more, then sold some
    ([("BUY", 5), ("SELL", 15), ("BUY", 2)], P2),
], ids=["rebuy", "buy-then-sell", "twice"])
@pytest.mark.parametrize("newest_first", [False, True], ids=["oldest-first", "newest-first"])
def test_a_days_trades_are_stored_in_the_order_they_were_made(client, day, average, newest_first):
    trades = [(D1, "BUY", 10, P1)] + [(D2, kind, quantity, P2) for kind, quantity in day]
    *stored, avg_price = _stored(client, *(reversed(trades) if newest_first else trades))
    assert stored == [("BUY", 10), *day]
    assert avg_price == pytest.approx(average, abs=0.011)


def test_a_new_export_that_repeats_stored_trades_can_hold_a_sale_before_its_purchase(client):
    _stored(client, (D1, "BUY", 10, P1))
    *stored, _ = _stored(client, (D2, "SELL", 12, P2), (D2, "BUY", 5, P2), (D1, "BUY", 10, P1))
    assert stored == [("BUY", 10), ("BUY", 5), ("SELL", 12)]


def test_mapping_can_be_overridden(client):
    body = f"When,What,Sym,N,Px\n{D1.isoformat()},buy,S4,3,{P1:.2f}\n".encode()
    pv = _preview(client, body)
    assert "date" not in pv["mapping"]                                        # "When" isn't a known name
    pv = _preview(client, body, mapping=json.dumps({"date": "When", "type": "What", "symbol": "Sym", "quantity": "N", "price": "Px"}))
    assert pv["counts"]["new"] == 1 and pv["rows"][0]["date"] == D1.isoformat()


def test_saxo_symbols_are_translated(client, monkeypatch):
    monkeypatch.setattr(api.state, "has_prices", lambda s: s == "S4")   # what the preview asks
    body = (f"Trade Date,B/S,Instrument Symbol,Instrument,Amount,Price,Trade ID\n"
            f"{D1:%d-%m-%Y},Bought,S4:xnas,S Four,2,{P1:.2f},T-1\n").encode()
    pv = _preview(client, body)
    assert pv["preset"] == "saxo" and pv["rows"][0]["symbol_in"] == "S4" and pv["rows"][0]["symbol"] == "S4"


def test_a_preset_still_uses_generic_columns_it_does_not_list(client):
    body = f"Dato;Transaktion;Fondsnavn;Symbol;Antal;Kurs\n{D1:%d-%m-%Y};Køb;Some Corp;S4;2;{_dk(P1)}\n".encode("cp1252")
    pv = _preview(client, body)
    assert pv["preset"] == "danske" and pv["mapping"]["symbol"] == "Symbol"
    assert pv["symbols"][0]["chosen"] == "S4" and pv["symbols"][0]["certain"] is True


def danske_xlsx(*rows) -> bytes:
    """Netbank's depot export as it really is laid out (header names, an unnamed currency column, Excel numbers);
    the rows are fictional."""
    cols = ["Handelsdato", "Valørdato", "Værdipapir", "Nom./Stk.", "Kurs", "Moms", "Afreg. beløb", "", "Status",
            "Ordretype", "Depot"]
    buf = io.BytesIO()
    pd.DataFrame([[f"{d:%d.%m.%Y}", f"{d:%d.%m.%Y}", name, qty, px, 0, amt, "DKK", status, kind, "1234567890"]
                  for d, name, qty, px, amt, status, kind in rows], columns=cols).to_excel(buf, index=False)
    return buf.getvalue()


DANSKE = [(D1, "Some Corp", 10, round(P1, 2), -round(10 * round(P1, 2) + 29, 2), "Gennemført", "Markedso. limit"),
          (D2, "Some Corp", -4, round(P2, 2), round(4 * round(P2, 2) - 29, 2), "Gennemført", "Markedsordre"),
          (D2, "Some Corp", 6, 0, 12.5, "Gennemført", "Udbytte"),
          (D2, "Some Corp", 3, round(P2, 2), -100, "Annulleret", "Markedsordre"),
          (D2, "Some Corp", 2, round(P2, 2), 50, "Gennemført", "Markedsordre")]


def test_a_danske_depot_export_reads_direction_status_dividends_and_the_fee(client, monkeypatch):
    from radar.sources import fxrates
    monkeypatch.setattr(fxrates, "currencies", lambda ts: {t: "DKK" for t in ts})     # a Danish listing
    pv = _preview(client, danske_xlsx(*DANSKE), filename="1234567890.xlsx", symbols=json.dumps({"Some Corp": "S4"}))
    assert pv["preset"] == "danske" and pv["mapping"]["quantity"] == "Nom./Stk." and pv["mapping"]["type"] == "Ordretype"
    assert "account" not in pv["mapping"] and "currency" not in pv["mapping"] and not pv["new_portfolios"]
    buy, sale, div, cancelled, odd = pv["rows"]
    assert (buy["type"], buy["quantity"], buy["fee"]) == ("BUY", 10, 29.0)            # the sign says the direction
    assert (sale["type"], sale["quantity"], sale["fee"]) == ("SELL", 4, 29.0)          # the fee from the settled amount
    assert (div["type"], div["amount"], div["skip"]) == ("DIVIDEND", 12.5, None)
    assert "status Annulleret" in cancelled["skip"] and "disagree on buy or sell" in odd["skip"]
    assert "settled" not in buy and not any(i["field"] == "fee" for i in buy["issues"] + sale["issues"])


def test_a_danske_trade_in_a_foreign_listing_has_its_fee_flagged_not_guessed(client):
    pv = _preview(client, danske_xlsx(*DANSKE[:1]), filename="d.xlsx", symbols=json.dumps({"Some Corp": "S4"}))
    buy = pv["rows"][0]                                                                  # S4 trades in USD
    assert buy["fee"] == 0.0 and any(i["field"] == "fee" and "exchange rate" in i["message"] for i in buy["issues"])


# ---------------- numbers: one decimal mark per column, Excel cells as they are (hardening 3.2) ----------------

@pytest.mark.parametrize("values, mark", [
    (["12,50", "1.234,00"], ","),
    (["1,234.5", "7"], "."),
    (["1.234", "12,5"], ","),       # 12,5 settles it: the column uses a decimal comma, so 1.234 is a thousand
    (["1,234", "2.5"], "."),
    (["1.234"], None),              # a lone separator before three digits says nothing
    (["1.234", "2,000"], None),
    (["12,5", "3.75"], None),       # contradicting evidence: decide value by value
])
def test_the_decimal_mark_is_read_from_the_whole_column(values, mark):
    assert importers.infer_decimal(values) == mark


def _generic(prices: list[str]) -> bytes:
    rows = ["Date;Type;Symbol;Quantity;Price"] + [f"{D1.isoformat()};BUY;S4;1;{p}" for p in prices]
    return "\n".join(rows).encode()


def _generic_excel(quantities: list, prices: list[float]) -> bytes:
    buf = io.BytesIO()
    pd.DataFrame({"Date": [D1.isoformat()] * len(quantities), "Type": ["BUY"] * len(quantities),
                  "Symbol": ["S4"] * len(quantities), "Quantity": quantities, "Price": prices}).to_excel(buf, index=False)
    return buf.getvalue()


def test_three_digit_decimal_comma_numbers_are_read_as_decimals():
    assert importers.infer_decimal(["0,125"]) == ","
    assert importers.infer_decimal(["1234,567"]) == ","
    assert importers.parse_number("0,125") == pytest.approx(0.125)
    assert importers.parse_number("1234,567") == pytest.approx(1234.567)
    assert importers.parse_number("1,234,567") == 1234567


def test_fractional_comma_quantity_in_csv_preview_and_commit(client):
    body = "\n".join(["Date;Type;Symbol;Quantity;Price",
                      f"{D1.isoformat()};BUY;S4;0,125;109"]).encode()
    pv = _preview(client, body)
    assert pv["rows"][0]["quantity"] == pytest.approx(0.125)

    r = client.post("/api/portfolio/import/commit", content=body, params={"filename": "fraction.csv"})
    assert r.status_code == 200, r.text
    assert userstore.transactions(symbol="S4")[0]["quantity"] == pytest.approx(0.125)


def test_four_digit_decimal_comma_quantity_in_csv(client):
    body = "\n".join(["Date;Type;Symbol;Quantity;Price",
                      f"{D1.isoformat()};BUY;S4;1234,567;109"]).encode()
    pv = _preview(client, body)
    assert pv["rows"][0]["quantity"] == pytest.approx(1234.567)


def test_three_digit_decimal_comma_quantities_in_excel_text_cells(client):
    pv = _preview(client, _generic_excel(["0,125", "1234,567"], [109, 109]), filename="x.xlsx")
    assert [r["quantity"] for r in pv["rows"]] == pytest.approx([0.125, 1234.567])
    assert all(not any(i["field"] == "quantity" and i["level"] == "warning" for i in r["issues"])
               for r in pv["rows"])


def test_an_ambiguous_comma_quantity_keeps_its_warning(client):
    body = "\n".join(["Date;Type;Symbol;Quantity;Price",
                      f"{D1.isoformat()};BUY;S4;1,234;109"]).encode()
    row = _preview(client, body)["rows"][0]
    assert any(i["level"] == "warning" and i["field"] == "quantity" and "decimal mark" in i["message"]
               for i in row["issues"])


def test_the_preview_checks_an_unknown_symbol_inside_the_price_lock(client, monkeypatch):
    import threading

    from radar import profile

    def unknown(symbol, market=None, refresh=False):
        raise profile.TickerNotFound(f"{symbol}: not on Yahoo")

    monkeypatch.setattr(profile, "ensure_prices", unknown)
    body = _generic(["12,50"]).replace(b";S4;", b";ZZZQ;")
    got: dict = {}
    t = threading.Thread(target=lambda: got.update(pv=_preview(client, body)), daemon=True)
    t.start()
    t.join(10)                         # the route holds the lock and has_prices takes it again: re-entrant
    assert "pv" in got, "the import preview deadlocked on the price lock"


def test_a_generic_file_reads_its_numbers_by_the_columns_convention():
    df = importers.read_table(_generic(["1.234", "12,50"]))
    rows, _ = importers.normalize(df, importers.map_columns(list(df.columns), importers.GENERIC))
    assert [r["price"] for r in rows] == [1234.0, 12.5]
    assert all(not r["ambiguous"] for r in rows)


def test_an_ambiguous_number_is_a_warning_not_a_guess(client):
    pv = _preview(client, _generic(["1.234"]))
    issues = pv["rows"][0]["issues"]
    assert any(i["level"] == "warning" and i["field"] == "price" and "decimal mark" in i["message"] for i in issues)


def test_an_ambiguous_excel_text_number_is_a_warning_not_a_guess(client):
    pv = _preview(client, _generic_excel(["1.234"], [1234.5]), filename="x.xlsx")
    row = pv["rows"][0]
    assert row["quantity"] == 1.234
    assert any(i["level"] == "warning" and i["field"] == "quantity" and "decimal mark" in i["message"]
               for i in row["issues"])


def test_excel_numbers_do_not_set_the_decimal_mark_for_text_cells():
    quantities = ["1.234", "12,5", 123.5, 1.234]
    prices = [1234.5, 2345.5, 3456.5, 4567.5]
    df = importers.read_table(_generic_excel(quantities, prices), "x.xlsx")
    rows, _ = importers.normalize(df, importers.map_columns(list(df.columns), importers.GENERIC))
    assert [r["quantity"] for r in rows] == [1234.0, 12.5, 123.5, 1.234]
    assert [r["price"] for r in rows] == prices
    assert all(not r["ambiguous"] for r in rows)


def test_excel_numbers_keep_their_value_with_a_decimal_comma_preset():
    buf = io.BytesIO()
    pd.DataFrame({"Bogføringsdag": [D1.isoformat()], "Type": ["Køb"], "Papir": ["S4"], "Antal": [3],
                  "Kurs": [1234.5]}).to_excel(buf, index=False)
    df = importers.read_table(buf.getvalue(), "t.xlsx")
    comma = next(k for k, p in importers.presets().items() if p.get("decimal") == ",")
    mapping = {"date": "Bogføringsdag", "type": "Type", "symbol": "Papir", "quantity": "Antal", "price": "Kurs"}
    rows, _ = importers.normalize(df, mapping, comma)
    assert rows[0]["price"] == 1234.5 and rows[0]["quantity"] == 3


def test_a_column_without_evidence_follows_the_rest_of_the_file():
    rows = ["Dato;Type;Symbol;Antal;Kurs", f"{D1:%d-%m-%Y};Køb;S4;10;412,50", f"{D1:%d-%m-%Y};Køb;S4;1.000;400,00"]
    df = importers.read_table("\n".join(rows).encode())
    out, _ = importers.normalize(df, importers.map_columns(list(df.columns), importers.GENERIC))
    assert [r["quantity"] for r in out] == [10, 1000] and not any(r["ambiguous"] for r in out)


def test_an_unreadable_fee_skips_the_row_instead_of_becoming_zero():
    rows = ["Dato;Type;Symbol;Antal;Kurs;Kurtage", f"{D1:%d-%m-%Y};Køb;S4;10;412,50;29,00",
            f"{D1:%d-%m-%Y};Køb;S4;10;412,50;", f"{D1:%d-%m-%Y};Køb;S4;10;412,50;-",
            f"{D1:%d-%m-%Y};Køb;S4;10;412,50;n/a"]
    df = importers.read_table("\n".join(rows).encode())
    out, _ = importers.normalize(df, importers.map_columns(list(df.columns), importers.GENERIC))
    assert [r["fee"] for r in out[:3]] == [29.0, 0.0, 0.0] and not any(r["skip"] for r in out[:3])   # blank or "-"
    assert out[3]["fee"] is None and "unreadable fee" in out[3]["skip"]


# ---------------- the file's currency against the listing's (hardening 3.3) ----------------

@pytest.mark.parametrize("file, quote, fee, fields", [
    ("USD", "USD", 0, []),
    ("usd", "USD", 5, []),
    ("DKK", "USD", 0, ["price"]),
    ("DKK", "USD", 19, ["price", "fee"]),
    ("GBP", "GBp", 0, []),          # pounds vs pence is the ×100 price check's job, not a currency mismatch
    ("GBX", "GBp", 0, []),
    ("", "USD", 0, []),
    ("USD", None, 0, []),           # the listing's currency unknown: nothing to compare
])
def test_a_price_in_another_currency_than_the_listing_is_flagged(file, quote, fee, fields):
    issues = importers.currency_issues(file, quote, "S4", fee)
    assert [i["field"] for i in issues] == fields and all(i["level"] == "warning" for i in issues)


def test_the_preview_flags_a_currency_mismatch(client):
    rows = ["Id\tHandelsdag\tDepot\tTransaktionstype\tVærdipapirer\tISIN\tAntal\tKurs\tSamlede afgifter\tValuta",
            f"901\t{D1:%Y-%m-%d}\tAktiesparekonto\tKØBT\tSome Corp\tUS0000000004\t5\t{_dk(P1)}\t19\tDKK"]
    pv = _preview(client, "\n".join(rows).encode("utf-16"), symbols=json.dumps({"US0000000004": "S4"}))
    fields = {i["field"] for i in pv["rows"][0]["issues"] if "trades in USD" in i["message"] or "fee" in i["message"]}
    assert {"price", "fee"} <= fields
