from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from ledger.deps import DbSession
from ledger.schemas import FinancialStatements, MonthlySummary, TrialBalance
from ledger.services import reports

router = APIRouter(tags=["帳簿・財務諸表"])


@router.get("/trial-balance", response_model=TrialBalance)
def get_trial_balance(
    db: DbSession,
    end_date: Annotated[
        date | None, Query(description="この日までの仕訳で集計する（指定がなければすべて）")
    ] = None,
):
    return reports.trial_balance(db, end_date=end_date)


@router.get("/financial-statements", response_model=FinancialStatements)
def get_financial_statements(
    db: DbSession,
    start_date: Annotated[date | None, Query(description="損益計算書の開始日")] = None,
    end_date: Annotated[
        date | None, Query(description="損益計算書の終了日・貸借対照表の基準日")
    ] = None,
):
    return reports.financial_statements(db, start_date=start_date, end_date=end_date)


@router.get("/monthly-summary", response_model=list[MonthlySummary])
def get_monthly_summary(db: DbSession):
    return reports.monthly_summary(db)
