from dataclasses import asdict, dataclass, field
from calendar import monthrange
from datetime import date
import re
from time import time_ns
from typing import Any, Literal, cast
from uuid import NAMESPACE_URL, uuid4, uuid5

from .errors import BudgetError

TransactionType = Literal["income", "expense"]


def validate_date(value: str) -> str:
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BudgetError("날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).", "예: 2024-01-15") from None
    return value


def validate_month(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise BudgetError("월 형식이 올바르지 않습니다 (YYYY-MM).", "예: 2024-01")
    validate_date(value + "-01")
    return value


def positive_amount(value: str | int) -> int:
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
        raise BudgetError("금액은 양수 정수여야 합니다.", "예: 15000")
    try:
        amount = int(value)
    except ValueError:
        raise BudgetError("금액을 변환할 수 없습니다.", "정수 금액을 입력하세요.") from None
    if amount <= 0:
        raise BudgetError("금액은 양수 정수여야 합니다.", "0보다 큰 정수를 입력하세요.")
    return amount


def validate_type(value: str) -> TransactionType:
    if value not in ("income", "expense"):
        raise BudgetError("거래 타입이 올바르지 않습니다.", "income 또는 expense를 입력하세요.")
    return cast(TransactionType, value)


def category_name(value: str) -> str:
    value = value.strip()
    if not value or len(value) > 40 or any(ord(c) < 32 or c == ',' for c in value):
        raise BudgetError("카테고리 이름이 올바르지 않습니다.", "쉼표와 줄바꿈 없이 1~40자로 입력하세요.")
    return value


def parse_tags(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(tag.strip() for tag in value.split(",") if tag.strip()))


@dataclass(frozen=True)
class Transaction:
    id: str
    type: TransactionType
    date: str
    amount: int
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()
    created_at: int = field(default_factory=time_ns)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not re.fullmatch(r"TX-[0-9A-F]{32}", self.id):
            raise BudgetError("거래 ID 형식이 올바르지 않습니다.", "저장 파일의 거래 ID를 확인하세요.")
        validate_type(self.type)
        validate_date(self.date)
        positive_amount(self.amount)
        if not isinstance(self.amount, int) or isinstance(self.amount, bool):
            raise BudgetError("저장 금액 형식이 올바르지 않습니다.", "양수 정수로 저장하세요.")
        if category_name(self.category) != self.category or not isinstance(self.memo, str):
            raise BudgetError("거래 데이터 형식이 올바르지 않습니다.", "카테고리와 메모를 확인하세요.")
        if not isinstance(self.tags, tuple) or any(not isinstance(tag, str) or not tag for tag in self.tags):
            raise BudgetError("태그 형식이 올바르지 않습니다.", "문자열 태그 목록을 사용하세요.")
        if type(self.created_at) is not int or self.created_at <= 0:
            raise BudgetError("거래 생성 시각이 올바르지 않습니다.", "백업을 확인하세요.")

    @classmethod
    def create(cls, *, type: str, date: str, amount: int, category: str,
               memo: str = "", tags: tuple[str, ...] = ()) -> "Transaction":
        return cls("TX-" + uuid4().hex.upper(), validate_type(type), date, amount, category, memo, tags)

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "Transaction":
        try:
            tags = record.get("tags", [])
            if not isinstance(tags, list):
                raise TypeError
            return cls(record["id"], record["type"], record["date"], record["amount"],
                       record["category"], record.get("memo", ""), tuple(tags), record["created_at"])
        except (KeyError, TypeError, AttributeError):
            raise BudgetError("거래 저장 형식이 올바르지 않습니다.", "백업에서 거래 파일을 확인하세요.") from None

    def record(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def sort_key(self) -> tuple[str, int, str]:
        return self.date, self.created_at, self.id


@dataclass(frozen=True)
class RecurringRule:
    id: str
    type: TransactionType
    category: str
    amount: int
    day: int
    memo: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not re.fullmatch(r"RR-[0-9A-F]{32}", self.id):
            raise BudgetError("반복 규칙 ID가 올바르지 않습니다.", "백업을 확인하세요.")
        if type(self.day) is not int or not 1 <= self.day <= 31:
            raise BudgetError("반복일은 1~31 사이 정수여야 합니다.", "예: 15")
        Transaction("TX-" + "0" * 32, self.type, "2000-01-01", self.amount,
                    self.category, self.memo, self.tags)

    @classmethod
    def create(cls, *, type: str, category: str, amount: int, day: int,
               memo: str = "", tags: tuple[str, ...] = ()) -> "RecurringRule":
        return cls("RR-" + uuid4().hex.upper(), validate_type(type), category, amount, day, memo, tags)

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "RecurringRule":
        try:
            tags = record.get("tags", [])
            if not isinstance(tags, list):
                raise TypeError
            return cls(record["id"], record["type"], record["category"], record["amount"],
                       record["day"], record.get("memo", ""), tuple(tags))
        except (KeyError, TypeError, AttributeError):
            raise BudgetError("반복 규칙 파일 형식이 올바르지 않습니다.", "백업을 확인하세요.") from None

    def record(self) -> dict[str, Any]:
        return asdict(self)

    def occurrence(self, month: str) -> Transaction:
        validate_month(month)
        year, number = map(int, month.split("-"))
        day = min(self.day, monthrange(year, number)[1])
        transaction_id = "TX-" + uuid5(NAMESPACE_URL, f"budget-app:{self.id}:{month}").hex.upper()
        return Transaction(transaction_id, self.type, f"{month}-{day:02d}", self.amount,
                           self.category, self.memo, self.tags)
