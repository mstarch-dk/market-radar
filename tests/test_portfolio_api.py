"""The portfolio editor's API on the synthetic world: add, check, edit, delete and restore trades, with
validation that blocks errors and asks to confirm warnings."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import world
from fakes import LOCAL
from radar import api, userstore
from radar.portfolios import trades
from radar.reporting import dashboard
from radar.sources import fxrates, ingest
from world import IDX

DAY = IDX[200].date().isoformat()
S3_CLOSE = 100 * 1.0008 ** 200


@pytest.fixture
def client(tmp_data, monkeypatch):
    world.install(tmp_data, monkeypatch)
    monkeypatch.setattr(ingest, "update_prices", lambda tickers, progress=None: {})
    api.reset()
    dashboard.reset()
    return TestClient(api.app, base_url=LOCAL)


def _tx(**kw):
    return {"symbol": "S3", "date": DAY, "type": "BUY", "quantity": 10, "price": round(S3_CLOSE, 2)} | kw


def _pid(client, name: str) -> int:
    return next(p["id"] for p in client.get("/api/portfolios").json() if p["name"] == name)


def test_price_check_prefills_and_flags_a_hundredfold_price(client):
    pc = client.get("/api/portfolio/price-check", params={"symbol": "s3", "date": DAY}).json()
    assert pc["close"] == pytest.approx(S3_CLOSE) and pc["currency"] == "USD" and pc["verdict"] == "ok"
    pc = client.get("/api/portfolio/price-check", params={"symbol": "S3", "date": DAY, "price": S3_CLOSE * 100}).json()
    assert pc["verdict"] == "x100" and "pence" in pc["message"]


def test_add_shows_up_in_positions(client):
    r = client.post("/api/portfolio/transactions", json=_tx(fee=5, portfolio_id=_pid(client, "ASK")))
    assert r.status_code == 200 and r.json()["tx"]["source"] == "manual"
    pos = {p["symbol"]: p for p in client.get("/api/portfolio/positions").json()["total"]}
    assert pos["S3"]["quantity"] == 10 and pos["S3"]["avg_price"] == pytest.approx(round(S3_CLOSE, 2) + 0.5)
    assert {t["symbol"]: t["status"] for t in client.get("/api/context").json()["tickers"]}["S3"] == "holding"
    assert pos["S3"]["currency"] == "USD" and pos["S3"]["value_dkk"] == pytest.approx(pos["S3"]["value"] * 6.5)


def test_value_dkk_is_missing_without_a_rate(client, monkeypatch):
    client.post("/api/portfolio/transactions", json=_tx(portfolio_id=_pid(client, "ASK")))
    monkeypatch.setattr(fxrates, "fx_to_dkk", lambda closes, ccy: None)
    s3 = next(p for p in client.get("/api/portfolio/positions").json()["total"] if p["symbol"] == "S3")
    assert s3["value"] is not None and s3["value_dkk"] is None


def test_errors_block_and_warnings_need_confirmation(client):
    r = client.post("/api/portfolio/transactions", json=_tx(type="SELL"))          # nothing held yet
    assert r.status_code == 422 and r.json()["detail"]["issues"][0]["field"] == "quantity"
    r = client.post("/api/portfolio/transactions", json=_tx(date="2999-01-01"))
    assert r.status_code == 422 and "future" in r.json()["detail"]["message"]
    r = client.post("/api/portfolio/transactions", json=_tx(symbol="NOPE"))
    assert r.status_code == 422 and r.json()["detail"]["issues"][0]["field"] == "symbol"
    r = client.post("/api/portfolio/transactions", json=_tx(price=S3_CLOSE * 100))   # GBp-style slip
    assert r.status_code == 422 and r.json()["detail"]["issues"][0]["level"] == "warning"
    assert client.post("/api/portfolio/transactions", json=_tx(price=S3_CLOSE * 100, confirm=True)).status_code == 200


def test_validate_previews_the_effect_without_saving(client):
    client.post("/api/portfolio/transactions", json=_tx(quantity=10, price=100))
    chk = client.post("/api/portfolio/validate", json=_tx(quantity=10, price=200)).json()
    assert chk["effect"]["before"] == {"quantity": 10, "avg_price": 100}
    assert chk["effect"]["after"]["quantity"] == 20 and chk["effect"]["after"]["avg_price"] == pytest.approx(150)
    assert len(client.get("/api/portfolio/transactions", params={"symbol": "S3"}).json()) == 1   # nothing saved


def test_edit_delete_and_restore(client):
    tx = client.post("/api/portfolio/transactions", json=_tx()).json()["tx"]
    r = client.put(f"/api/portfolio/transactions/{tx['id']}", json=_tx(quantity=4))
    assert r.status_code == 200 and r.json()["tx"]["quantity"] == 4
    gone = client.delete(f"/api/portfolio/transactions/{tx['id']}").json()
    assert client.get("/api/portfolio/transactions", params={"symbol": "S3"}).json() == []
    back = client.post("/api/portfolio/transactions/restore", json=gone)
    assert back.status_code == 200 and back.json()["id"] == tx["id"] and back.json()["quantity"] == 4
    assert client.post("/api/portfolio/transactions/restore", json=gone).status_code == 409


def test_editing_a_buy_away_cannot_leave_a_later_sale_oversold(client):
    buy = client.post("/api/portfolio/transactions", json=_tx(quantity=10)).json()["tx"]
    later = IDX[220].date().isoformat()
    client.post("/api/portfolio/transactions", json=_tx(type="SELL", quantity=8, date=later, price=round(100 * 1.0008 ** 220, 2)))
    r = client.put(f"/api/portfolio/transactions/{buy['id']}", json=_tx(quantity=5))
    assert r.status_code == 422 and r.json()["detail"]["issues"][0]["field"] == "quantity"


def test_a_purchase_sold_the_same_day_can_still_be_edited(client):
    """An edited buy keeps its place among the day's trades, so a sale the same day still has it to sell; the edit
    is saved. Lowering the quantity below the sale is still refused."""
    same_day = IDX[205].date().isoformat()
    buy = client.post("/api/portfolio/transactions", json=_tx(quantity=10, date=same_day)).json()["tx"]
    client.post("/api/portfolio/transactions", json=_tx(type="SELL", quantity=10, date=same_day))
    check = client.post("/api/portfolio/validate", params={"id": buy["id"]}, json=_tx(quantity=10, date=same_day, fee=3))
    assert check.status_code == 200 and check.json()["effect"]["after"]["quantity"] == 0
    r = client.put(f"/api/portfolio/transactions/{buy['id']}", json=_tx(quantity=10, date=same_day, fee=3))
    assert r.status_code == 200 and r.json()["tx"]["fee"] == 3
    assert client.put(f"/api/portfolio/transactions/{buy['id']}",
                      json=_tx(quantity=10, date=same_day, fee=4)).json()["tx"]["fee"] == 4
    assert client.put(f"/api/portfolio/transactions/{buy['id']}",
                      json=_tx(quantity=4, date=same_day, fee=4)).status_code == 422


def test_a_share_sold_and_bought_again_the_same_day_has_the_new_cost(client):
    """The day's trades count in the stored order: the sale takes out the old shares, so the position is the new
    ones, at their price and from that day."""
    again = IDX[205].date().isoformat()
    for row in (_tx(quantity=10, price=100.0), _tx(type="SELL", quantity=10, price=120.0, date=again),
                _tx(quantity=10, price=130.0, date=again)):
        assert client.post("/api/portfolio/transactions", json=row).status_code == 200
    pos, _ = trades.positions(pd.DataFrame(userstore.transactions()))
    s3 = pos.set_index("symbol").loc["S3"]
    assert s3["avg_price"] == pytest.approx(130.0) and s3["first_trade"] == again


def test_portfolios_and_csv_export(client):
    pension = client.post("/api/portfolios", json={"name": "Pension", "kind": "pension"}).json()
    assert {p["name"] for p in client.get("/api/portfolios").json()} >= {"ASK", "frie midler", "Pension"}
    assert client.post("/api/portfolios", json={"name": "Pension"}).status_code == 409
    assert client.post("/api/portfolio/transactions", json=_tx(portfolio_id=9999)).status_code == 422
    client.post("/api/portfolio/transactions", json=_tx(portfolio_id=pension["id"]))
    csv = client.get("/api/portfolio/export.csv")
    assert csv.headers["content-type"].startswith("text/csv") and "S3," in csv.text and "Pension" in csv.text


def test_cli_add_list_export(client):
    from typer.testing import CliRunner

    from radar import cli

    r = CliRunner().invoke(cli.app, ["portfolio", "add", "buy", "s3", "10", str(round(S3_CLOSE, 2)), "--date", DAY])
    assert r.exit_code == 0 and "S3: 0 → 10 shares" in r.output
    r = CliRunner().invoke(cli.app, ["portfolio", "add", "SELL", "S3", "50", "100", "--date", DAY])
    assert r.exit_code != 0 and "Not saved" in r.output
    assert "S3" in CliRunner().invoke(cli.app, ["portfolio", "list"]).output
    assert "S3," in CliRunner().invoke(cli.app, ["portfolio", "export"]).output


def test_move_rows_to_another_account_and_back(client):
    ask, fm = _pid(client, "ASK"), _pid(client, "frie midler")
    a = client.post("/api/portfolio/transactions", json=_tx(portfolio_id=ask)).json()["tx"]["id"]
    b = client.post("/api/portfolio/transactions", json=_tx(portfolio_id=ask, quantity=5)).json()["tx"]["id"]
    r = client.post("/api/portfolio/transactions/move", json={"ids": [a, b], "portfolio_id": fm}).json()
    assert {t["id"] for t in r["moved"]} == {a, b} and all(t["portfolio_id"] == fm for t in r["moved"])
    assert r["previous"] == {str(a): ask, str(b): ask}
    again = client.post("/api/portfolio/transactions/move", json={"ids": [a], "portfolio_id": fm}).json()
    assert again["moved"] == [] and again["previous"] == {}                        # already there: nothing moved
    client.post("/api/portfolio/transactions/move", json={"ids": [a, b], "portfolio_id": ask})     # undo
    assert {t["portfolio_id"] for t in client.get("/api/portfolio/transactions").json() if t["id"] in (a, b)} == {ask}
    assert client.post("/api/portfolio/transactions/move", json={"ids": [a], "portfolio_id": 9999}).status_code == 404
    assert client.post("/api/portfolio/transactions/move", json={"ids": [999999], "portfolio_id": fm}).status_code == 404
    assert client.post("/api/portfolio/transactions/move", json={"ids": [], "portfolio_id": fm}).status_code == 422


def test_move_refuses_to_separate_a_purchase_from_its_sale(client):
    ask, fm = _pid(client, "ASK"), _pid(client, "frie midler")
    buy = client.post("/api/portfolio/transactions", json=_tx(portfolio_id=ask, quantity=10)).json()["tx"]
    later = IDX[220].date().isoformat()
    sale = client.post("/api/portfolio/transactions", json=_tx(
        portfolio_id=ask, type="SELL", quantity=4, date=later,
        price=round(100 * 1.0008 ** 220, 2))).json()["tx"]
    before = client.get("/api/portfolio/transactions").json()

    r = client.post("/api/portfolio/transactions/move", json={"ids": [buy["id"]], "portfolio_id": fm})

    assert r.status_code == 422
    assert "Not moved" in r.json()["detail"]["message"]
    assert "sold 4" in r.json()["detail"]["message"]
    assert r.json()["detail"]["issues"][0]["field"] == "portfolio"
    assert client.get("/api/portfolio/transactions").json() == before
    assert {t["id"]: t["portfolio_id"] for t in before if t["id"] in (buy["id"], sale["id"])} == {buy["id"]: ask, sale["id"]: ask}


def test_move_purchase_and_sale_together_and_back(client):
    ask, fm = _pid(client, "ASK"), _pid(client, "frie midler")
    later = IDX[220].date().isoformat()
    buy = client.post("/api/portfolio/transactions", json=_tx(portfolio_id=ask, quantity=10)).json()["tx"]["id"]
    sale = client.post("/api/portfolio/transactions", json=_tx(
        portfolio_id=ask, type="SELL", quantity=4, date=later,
        price=round(100 * 1.0008 ** 220, 2))).json()["tx"]["id"]

    moved = client.post("/api/portfolio/transactions/move", json={"ids": [buy, sale], "portfolio_id": fm})
    assert moved.status_code == 200
    assert {t["portfolio_id"] for t in moved.json()["moved"]} == {fm}

    undo = client.post("/api/portfolio/transactions/move/undo", json={"previous": moved.json()["previous"]})
    assert undo.status_code == 200
    assert {t["id"] for t in undo.json()["moved"]} == {buy, sale}
    rows = client.get("/api/portfolio/transactions").json()
    assert {t["id"]: t["portfolio_id"] for t in rows if t["id"] in (buy, sale)} == {buy: ask, sale: ask}


def _move_purchase_and_sale_across_accounts(client):
    ask, fm = _pid(client, "ASK"), _pid(client, "frie midler")
    third = client.post("/api/portfolios", json={"name": "Third", "kind": "other"}).json()["id"]
    later = IDX[220].date().isoformat()
    buy = client.post("/api/portfolio/transactions", json=_tx(portfolio_id=ask, quantity=10)).json()["tx"]["id"]
    other_buy = client.post("/api/portfolio/transactions", json=_tx(portfolio_id=fm, quantity=10)).json()["tx"]["id"]
    sale = client.post("/api/portfolio/transactions", json=_tx(
        portfolio_id=fm, type="SELL", quantity=4, date=later,
        price=round(100 * 1.0008 ** 220, 2))).json()["tx"]["id"]
    moved = client.post("/api/portfolio/transactions/move", json={"ids": [buy, sale], "portfolio_id": third})
    assert moved.status_code == 200
    return ask, fm, third, buy, other_buy, sale, moved.json()


def test_move_purchase_and_sale_across_accounts_and_back(client):
    ask, fm, third, buy, other_buy, sale, moved = _move_purchase_and_sale_across_accounts(client)
    positions = client.get("/api/portfolio/positions").json()
    assert positions["warnings"] == {}
    assert next(p for p in positions["total"] if p["symbol"] == "S3")["quantity"] == 16
    quantities = {p["portfolio_id"]: p["quantity"] for p in positions["by_portfolio"] if p["symbol"] == "S3"}
    assert quantities == {fm: 10, third: 6}

    undo = client.post("/api/portfolio/transactions/move/undo", json={"previous": moved["previous"]})
    assert undo.status_code == 200
    assert {t["id"] for t in undo.json()["moved"]} == {buy, sale}
    rows = client.get("/api/portfolio/transactions").json()
    assert {t["id"]: t["portfolio_id"] for t in rows if t["id"] in (buy, other_buy, sale)} == {buy: ask, other_buy: fm, sale: fm}


def test_refused_undo_changes_nothing(client):
    ask, fm, third, buy, _, sale, _ = _move_purchase_and_sale_across_accounts(client)
    later = IDX[240].date().isoformat()
    extra = client.post("/api/portfolio/transactions", json=_tx(
        portfolio_id=third, type="SELL", quantity=6, date=later,
        price=round(100 * 1.0008 ** 240, 2)))
    assert extra.status_code == 200
    before = client.get("/api/portfolio/transactions").json()
    previous = {str(sale): fm, str(buy): ask}  # the first group alone would succeed

    undo = client.post("/api/portfolio/transactions/move/undo", json={"previous": previous})

    assert undo.status_code == 422
    assert "Not moved" in undo.json()["detail"]["message"]
    assert "sold 6" in undo.json()["detail"]["message"]
    assert client.get("/api/portfolio/transactions").json() == before
