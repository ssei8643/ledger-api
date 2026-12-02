from fastapi.testclient import TestClient

from ledger.config import Settings
from ledger.main import create_app
from ledger.schemas import JournalEntryCreate
from ledger.services import journal
from tests.testdata import SIMPLE_ENTRY


def start_demo_app(session_factory):
    """デモ環境（DEMO_MODE=1）としてアプリを起動する"""
    app = create_app(settings=Settings(demo_mode=True), session_factory=session_factory)
    return TestClient(app)


# ===== サンプルデータ（デモ環境では起動時に自動で入る） =====
def test_デモ環境では起動時にサンプルデータが入り財務諸表が作られる(session_factory):
    with start_demo_app(session_factory) as c:
        assert len(c.get("/journal-entries").json()) == 13
        fs = c.get("/financial-statements").json()
    assert fs["income_statement"]["net_income"] == 206420
    assert fs["balance_sheet"]["total_assets"] == 556420
    assert fs["balance_sheet"]["is_balanced"] is True


def test_サンプルデータの試算表は合計と残高がそれぞれ一致する(session_factory):
    with start_demo_app(session_factory) as c:
        tb = c.get("/trial-balance").json()
    # 合計：すべての仕訳の借方・貸方の金額をそのまま足したもの
    assert tb["debit_total"] == tb["credit_total"] == 788920
    # 残高：科目ごとに借方と貸方を差し引いた残りを足したもの
    assert tb["debit_balance_total"] == tb["credit_balance_total"] == 592000
    assert tb["is_balanced"] is True


def test_サンプルデータの月別純利益は損益計算書と一致する(session_factory):
    with start_demo_app(session_factory) as c:
        rows = c.get("/monthly-summary").json()
        pl = c.get("/financial-statements").json()["income_statement"]
    assert len(rows) == 1
    assert rows[0]["net_income"] == pl["net_income"]


def test_仕訳がすでにあればデモ環境でもサンプルデータは入らない(db, session_factory):
    journal.create_entry(db, JournalEntryCreate(**SIMPLE_ENTRY))
    with start_demo_app(session_factory) as c:
        assert len(c.get("/journal-entries").json()) == 1


def test_デモ環境でなければサンプルデータは入らない(client):
    assert client.get("/journal-entries").json() == []


def test_サンプルデータを入れるAPIはない(client, session_factory):
    assert client.post("/demo-data").status_code == 404
    with start_demo_app(session_factory) as c:
        assert c.post("/demo-data").status_code == 404
