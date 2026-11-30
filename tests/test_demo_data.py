from fastapi.testclient import TestClient

from ledger.config import Settings
from ledger.main import create_app
from tests.testdata import SIMPLE_ENTRY


# ===== サンプルデータ =====
def test_サンプルデータを読み込むと財務諸表が作られる(demo_client):
    res = demo_client.post("/demo-data")
    assert res.status_code == 201
    assert res.json()["created"] == 13

    fs = demo_client.get("/financial-statements").json()
    assert fs["income_statement"]["net_income"] == 206420
    assert fs["balance_sheet"]["total_assets"] == 556420
    assert fs["balance_sheet"]["is_balanced"] is True


def test_サンプルデータの試算表は合計と残高がそれぞれ一致する(demo_client):
    demo_client.post("/demo-data")
    tb = demo_client.get("/trial-balance").json()

    # 合計：すべての仕訳の借方・貸方の金額をそのまま足したもの
    assert tb["debit_total"] == tb["credit_total"] == 788920
    # 残高：科目ごとに借方と貸方を差し引いた残りを足したもの
    assert tb["debit_balance_total"] == tb["credit_balance_total"] == 592000
    assert tb["is_balanced"] is True


def test_仕訳があるとサンプルデータは読み込めない(demo_client):
    demo_client.post("/journal-entries", json=SIMPLE_ENTRY)
    assert demo_client.post("/demo-data").status_code == 409


def test_サンプルデータの月別純利益は損益計算書と一致する(demo_client):
    demo_client.post("/demo-data")
    rows = demo_client.get("/monthly-summary").json()
    pl = demo_client.get("/financial-statements").json()["income_statement"]

    assert len(rows) == 1
    assert rows[0]["net_income"] == pl["net_income"]


def test_デモ環境でなければサンプルデータは読み込めない(client):
    assert client.post("/demo-data").status_code == 404
    assert client.get("/journal-entries").json() == []


def test_デモ環境では起動時にサンプルデータが入る(session_factory):
    settings = Settings(demo_mode=True, load_demo_data_on_startup=True)
    app = create_app(settings=settings, session_factory=session_factory)
    with TestClient(app) as c:
        assert len(c.get("/journal-entries").json()) == 13


def test_healthでデモ環境かどうかがわかる(client, demo_client):
    assert client.get("/health").json()["demo_mode"] is False
    assert demo_client.get("/health").json()["demo_mode"] is True
