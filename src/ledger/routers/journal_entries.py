from typing import Annotated

from fastapi import APIRouter, Query, Response

from ledger.deps import DbSession
from ledger.limits import JOURNAL_LIST_DEFAULT_LIMIT, JOURNAL_LIST_MAX_LIMIT
from ledger.schemas import JournalEntryCreate, JournalEntryOut, JournalTemplate, ReverseRequest
from ledger.services import journal
from ledger.services.templates import TEMPLATES

router = APIRouter(tags=["仕訳"])


@router.post("/journal-entries", status_code=201, response_model=JournalEntryOut)
def create_journal_entry(payload: JournalEntryCreate, db: DbSession):
    return journal.create_entry(db, payload)


@router.get("/journal-entries", response_model=list[JournalEntryOut])
def list_journal_entries(
    db: DbSession,
    response: Response,
    limit: Annotated[
        int, Query(ge=1, le=JOURNAL_LIST_MAX_LIMIT, description="1回に取得する件数（最大200）")
    ] = JOURNAL_LIST_DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0, description="先頭から飛ばす件数")] = 0,
):
    """仕訳を新しい順に取得する。

    指定がなければ最新の50件を返す（以前は全件を返していた）。
    全件数はレスポンスヘッダー `X-Total-Count` で返す。
    """
    entries, total = journal.list_entries(db, limit=limit, offset=offset)
    # 全件数はヘッダーで返す（本文は今まで通り仕訳の配列のまま）
    response.headers["X-Total-Count"] = str(total)
    return entries


@router.get("/journal-entries/{entry_id}", response_model=JournalEntryOut)
def get_journal_entry(entry_id: int, db: DbSession):
    return journal.get_entry(db, entry_id)


@router.post("/journal-entries/{entry_id}/reverse", status_code=201, response_model=JournalEntryOut)
def reverse_journal_entry(entry_id: int, payload: ReverseRequest, db: DbSession):
    return journal.reverse_entry(db, entry_id, payload)


@router.get("/templates", response_model=list[JournalTemplate])
def list_templates():
    return TEMPLATES
