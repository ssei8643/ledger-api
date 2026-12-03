"""帳簿・財務諸表の集計（試算表・総勘定元帳・損益計算書・貸借対照表・月別集計）"""

from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ledger.chart_of_accounts import CATEGORY_NORMAL_SIDE, CATEGORY_ORDER
from ledger.errors import NotFoundError, RuleViolationError
from ledger.models import Account, JournalEntry, JournalLine
from ledger.schemas import (
    BalanceSheet,
    FinancialStatements,
    IncomeStatement,
    LedgerRow,
    MonthlySummary,
    StatementItem,
    TrialBalance,
    TrialBalanceRow,
)

# 科目ごとの借方・貸方の合計を求める式
DEBIT_SUM = func.sum(case((JournalLine.side == "debit", JournalLine.amount), else_=0))
CREDIT_SUM = func.sum(case((JournalLine.side == "credit", JournalLine.amount), else_=0))


# ===== 合計残高試算表 =====
def trial_balance(db: Session, end_date: date | None = None) -> TrialBalance:
    """end_date までの仕訳で作る（指定がなければすべて）"""
    stmt = (
        select(JournalLine.account, Account.category, Account.normal_side, DEBIT_SUM, CREDIT_SUM)
        .join(Account, Account.name == JournalLine.account)
        .join(JournalEntry, JournalLine.entry_id == JournalEntry.id)
        .group_by(JournalLine.account, Account.category, Account.normal_side)
    )
    if end_date is not None:
        stmt = stmt.where(JournalEntry.entry_date <= end_date)

    rows = []
    for account, category, normal_side, debit, credit in db.execute(stmt).all():
        diff = debit - credit

        # 本来と逆側に残高が出ていれば警告（科目ごとの残高の向きで判定）
        warning = None
        if normal_side == "debit" and diff < 0:
            warning = f"{account}が貸方残高になっています（通常は借方残高）"
        elif normal_side == "credit" and diff > 0:
            warning = f"{account}が借方残高になっています（通常は貸方残高）"

        rows.append(
            TrialBalanceRow(
                account=account,
                category=category,
                debit_total=debit,
                credit_total=credit,
                debit_balance=max(diff, 0),
                credit_balance=max(-diff, 0),
                warning=warning,
            )
        )

    rows.sort(key=lambda r: (CATEGORY_ORDER.index(r.category), r.account))
    debit_total = sum(r.debit_total for r in rows)
    credit_total = sum(r.credit_total for r in rows)
    debit_balance_total = sum(r.debit_balance for r in rows)
    credit_balance_total = sum(r.credit_balance for r in rows)
    return TrialBalance(
        rows=rows,
        debit_total=debit_total,
        credit_total=credit_total,
        debit_balance_total=debit_balance_total,
        credit_balance_total=credit_balance_total,
        is_balanced=(debit_total == credit_total and debit_balance_total == credit_balance_total),
        warning_count=sum(1 for r in rows if r.warning),
    )


# ===== 総勘定元帳 =====
def account_ledger(db: Session, account_name: str) -> list[LedgerRow]:
    account = db.get(Account, account_name)
    if account is None:
        raise NotFoundError("勘定科目が見つかりません")

    # この科目の明細を、仕訳の日付順に取得（本体と明細を結合）
    stmt = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalLine.entry_id == JournalEntry.id)
        .where(JournalLine.account == account_name)
        .order_by(JournalEntry.entry_date, JournalEntry.id)
    )

    # 1行ずつ残高を計算（科目ごとの残高の向きによって増減の向きが変わる）
    normal_side = account.normal_side
    balance = 0
    rows = []
    for line, entry in db.execute(stmt).all():
        debit = line.amount if line.side == "debit" else 0
        credit = line.amount if line.side == "credit" else 0
        if normal_side == "debit":
            balance += debit - credit
        else:
            balance += credit - debit
        rows.append(
            LedgerRow(
                entry_id=entry.id,
                entry_date=entry.entry_date,
                description=entry.description,
                debit=debit,
                credit=credit,
                balance=balance,
            )
        )
    return rows


# ===== 損益計算書・貸借対照表 =====
PL_CATEGORIES = ["収益", "費用"]
BS_CATEGORIES = ["資産", "負債", "純資産"]


def _account_balances(db: Session, conditions: list) -> list[tuple[str, str, int]]:
    """条件に合う明細を科目ごとに集計し、（科目, 分類, 残高）を返す

    残高は分類の本来の側を正とする（減価償却累計額などの評価勘定はマイナスになる）
    """
    stmt = (
        select(JournalLine.account, Account.category, DEBIT_SUM, CREDIT_SUM)
        .join(Account, Account.name == JournalLine.account)
        .join(JournalEntry, JournalLine.entry_id == JournalEntry.id)
        .where(*conditions)
        .group_by(JournalLine.account, Account.category)
        .order_by(JournalLine.account)
    )
    result = []
    for account, category, debit, credit in db.execute(stmt).all():
        if CATEGORY_NORMAL_SIDE[category] == "debit":
            result.append((account, category, debit - credit))
        else:
            result.append((account, category, credit - debit))
    return result


def financial_statements(
    db: Session, start_date: date | None = None, end_date: date | None = None
) -> FinancialStatements:
    """損益計算書は start_date〜end_date の期間、貸借対照表は end_date 時点で作る"""
    if start_date and end_date and start_date > end_date:
        raise RuleViolationError("開始日は終了日以前の日付にしてください")

    # 損益計算書：期間内の収益・費用（一定期間の流れ）
    pl_conditions = [Account.category.in_(PL_CATEGORIES)]
    # 貸借対照表：基準日までのすべての資産・負債・純資産（ある時点の残高）
    bs_conditions = [Account.category.in_(BS_CATEGORIES)]
    if start_date:
        pl_conditions.append(JournalEntry.entry_date >= start_date)
    if end_date:
        pl_conditions.append(JournalEntry.entry_date <= end_date)
        bs_conditions.append(JournalEntry.entry_date <= end_date)

    groups: dict[str, list[StatementItem]] = {category: [] for category in CATEGORY_ORDER}
    balances = _account_balances(db, pl_conditions) + _account_balances(db, bs_conditions)
    for account, category, amount in balances:
        if amount != 0:
            groups[category].append(StatementItem(account=account, amount=amount))

    def total(items: list[StatementItem]) -> int:
        return sum(i.amount for i in items)

    # 損益計算書：収益 − 費用 ＝ 当期純利益
    total_revenue = total(groups["収益"])
    total_expense = total(groups["費用"])
    net_income = total_revenue - total_expense

    # 前期までの利益：開始日より前の収益 − 費用。
    # 決算整理（利益を元入金に振り替える処理）がまだないので、貸借対照表ではここで純資産に含める
    retained_earnings = 0
    if start_date:
        before = [Account.category.in_(PL_CATEGORIES), JournalEntry.entry_date < start_date]
        for _, category, amount in _account_balances(db, before):
            retained_earnings += amount if category == "収益" else -amount

    # 貸借対照表：資産 ＝ 負債 ＋ 純資産 ＋ 前期までの利益 ＋ 当期純利益
    total_assets = total(groups["資産"])
    total_liabilities_and_equity = (
        total(groups["負債"]) + total(groups["純資産"]) + retained_earnings + net_income
    )

    return FinancialStatements(
        income_statement=IncomeStatement(
            revenues=groups["収益"],
            expenses=groups["費用"],
            total_revenue=total_revenue,
            total_expense=total_expense,
            net_income=net_income,
        ),
        balance_sheet=BalanceSheet(
            assets=groups["資産"],
            liabilities=groups["負債"],
            equity=groups["純資産"],
            retained_earnings=retained_earnings,
            net_income=net_income,
            total_assets=total_assets,
            total_liabilities_and_equity=total_liabilities_and_equity,
            is_balanced=total_assets == total_liabilities_and_equity,
        ),
    )


# ===== 月別の収益・費用 =====
def monthly_summary(db: Session) -> list[MonthlySummary]:
    # データベースでは日付ごとに集計し、月へのまとめはPythonで行う。
    # （日付を文字列にして切り出す方法は、SQLiteとPostgreSQLで書き方や結果が変わるため）
    stmt = (
        select(
            JournalEntry.entry_date,
            Account.category,
            JournalLine.side,
            func.sum(JournalLine.amount),
        )
        .select_from(JournalLine)
        .join(JournalEntry, JournalLine.entry_id == JournalEntry.id)
        .join(Account, Account.name == JournalLine.account)
        .where(Account.category.in_(["収益", "費用"]))
        .group_by(JournalEntry.entry_date, Account.category, JournalLine.side)
    )

    totals: dict[str, dict[str, int]] = {}
    for entry_date, category, side, amount in db.execute(stmt).all():
        t = totals.setdefault(entry_date.strftime("%Y-%m"), {"revenue": 0, "expense": 0})
        if category == "収益":
            t["revenue"] += amount if side == "credit" else -amount
        else:
            t["expense"] += amount if side == "debit" else -amount

    return [
        MonthlySummary(
            month=month,
            revenue=t["revenue"],
            expense=t["expense"],
            net_income=t["revenue"] - t["expense"],
        )
        for month, t in sorted(totals.items())
    ]
