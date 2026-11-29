"""テーブルの定義と、保存の直前に必ず行うチェック"""

from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, String, event
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from ledger.db import Base
from ledger.limits import DESCRIPTION_MAX_LENGTH


class Account(Base):
    """勘定科目"""

    __tablename__ = "accounts"
    __table_args__ = (CheckConstraint("normal_side IN ('debit', 'credit')", name="normal_side"),)

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    category: Mapped[str] = mapped_column(String(10))
    # 残高が本来どちら側に出るか（分類の既定値を、科目ごとに上書きできる）
    normal_side: Mapped[str] = mapped_column(String(6))


class JournalEntry(Base):
    """仕訳本体"""

    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(DESCRIPTION_MAX_LENGTH))
    reverses_id: Mapped[int | None] = mapped_column(
        ForeignKey("journal_entries.id"), unique=True, default=None
    )
    import_key: Mapped[str | None] = mapped_column(String(64), unique=True, default=None)
    lines: Mapped[list["JournalLine"]] = relationship(back_populates="entry")


class JournalLine(Base):
    """仕訳明細"""

    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("side IN ('debit', 'credit')", name="side"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # 仕訳ごと・科目ごとに明細を集める処理（元帳・試算表）が多いので、インデックスを付ける
    # （PostgreSQLは外部キーの列に自動でインデックスを作らない）
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account: Mapped[str] = mapped_column(String(50), ForeignKey("accounts.name"), index=True)
    side: Mapped[str] = mapped_column(String(6))
    amount: Mapped[int]
    entry: Mapped[JournalEntry] = relationship(back_populates="lines")


# ===== 保存の直前のチェック（すべての保存経路で必ず通る） =====
class UnbalancedEntryError(ValueError):
    """貸借が一致しない仕訳を保存しようとしたときのエラー"""


class ImmutableEntryError(ValueError):
    """保存済みの仕訳を変更・削除しようとしたときのエラー"""


def ensure_balanced(entry: JournalEntry) -> None:
    debit = sum(line.amount for line in entry.lines if line.side == "debit")
    credit = sum(line.amount for line in entry.lines if line.side == "credit")
    if len(entry.lines) < 2 or debit != credit:
        raise UnbalancedEntryError(
            f"貸借が一致しない仕訳は保存できません（借方 {debit}／貸方 {credit}）"
        )


@event.listens_for(Session, "before_flush")
def check_entries_before_flush(session, flush_context, instances):
    # 保存済みの仕訳は直さずに取消仕訳で打ち消す決まりなので、変更・削除はここで止める
    # （APIに削除・変更の機能はないが、コードの書き間違いでも帳簿が崩れないようにする）
    for obj in session.deleted:
        if isinstance(obj, (JournalEntry, JournalLine)):
            raise ImmutableEntryError(
                "保存済みの仕訳は削除できません。取消仕訳で打ち消してください"
            )
    for obj in session.dirty:
        # dirty には値が実際には変わっていないものも入るので、is_modified で確かめる
        if isinstance(obj, (JournalEntry, JournalLine)) and session.is_modified(obj):
            raise ImmutableEntryError(
                "保存済みの仕訳は変更できません。取消仕訳で打ち消してください"
            )

    # 新しく登録する仕訳の貸借を確認する（APIを通らない取消・CSV取り込みなども含む）
    entries = set()
    for obj in session.new:
        if isinstance(obj, JournalEntry):
            entries.add(obj)
        elif isinstance(obj, JournalLine):
            if obj.entry is None or obj.entry not in session.new:
                raise ImmutableEntryError("明細は、新しい仕訳と一緒にしか登録できません")
            entries.add(obj.entry)
    for entry in entries:
        ensure_balanced(entry)
