from collections.abc import Iterator
import csv
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from .decorators import timed
from .errors import BudgetError
from .models import (RecurringRule, Transaction, category_name, parse_tags, positive_amount,
                     validate_date, validate_month, validate_type)
from .repositories import BudgetStore, CategoryStore, RecurringStore, TransactionRepository
from .storage import DataDirectory, atomic_text

CSV_FIELDS = ("date", "type", "category", "amount", "memo", "tags")
REQUIRED_FIELDS = {"date", "type", "category", "amount"}


@dataclass(frozen=True)
class Filters:
    start: str | None = None
    end: str | None = None
    category: str | None = None
    type: str | None = None
    query: str | None = None
    tag: str | None = None

    def __post_init__(self) -> None:
        if self.start is not None:
            validate_date(self.start)
        if self.end is not None:
            validate_date(self.end)
        if self.start and self.end and self.start > self.end:
            raise BudgetError("시작일이 종료일보다 늦습니다.", "기간의 시작일과 종료일을 확인하세요.")
        if self.type is not None:
            validate_type(self.type)

    def matches(self, item: Transaction) -> bool:
        return ((not self.start or item.date >= self.start)
                and (not self.end or item.date <= self.end)
                and (self.category is None or item.category == self.category)
                and (self.type is None or item.type == self.type)
                and (not self.query or self.query.casefold() in item.memo.casefold())
                and (not self.tag or self.tag.casefold() in {tag.casefold() for tag in item.tags}))


@dataclass(frozen=True)
class Summary:
    month: str
    count: int
    income: int
    expense: int
    budget: int | None
    top: tuple[tuple[str, int], ...]

    @property
    def balance(self) -> int:
        return self.income - self.expense

    @property
    def usage(self) -> Decimal | None:
        return Decimal(self.expense) * 100 / Decimal(self.budget) if self.budget else None


class BudgetService:
    def __init__(self, directory: DataDirectory) -> None:
        self.directory = directory
        directory.initialize()
        self.transactions = TransactionRepository(directory)
        self.categories = CategoryStore(directory)
        self.budgets = BudgetStore(directory)
        self.recurring = RecurringStore(directory)

    def require_category(self, value: str, available: set[str]) -> str:
        name = category_name(value)
        if name not in available:
            raise BudgetError(f"등록되지 않은 카테고리입니다. {name}", "category list를 확인하거나 category add로 등록하세요.")
        return name

    def add(self, *, date: str, type: str, category: str, amount: str | int,
            memo: str = "", tags: str = "") -> Transaction:
        with self.directory.write_lock():
            name = self.require_category(category, self.categories.all())
            item = Transaction.create(date=validate_date(date), type=type, category=name,
                                      amount=positive_amount(amount), memo=memo, tags=parse_tags(tags))
            self.transactions.add_many((item,))
            item = self.transactions.find(item.id)
        return item

    def search(self, filters: Filters | None = None, limit: int | None = None) -> Iterator[Transaction]:
        criteria = filters or Filters()
        if limit is not None:
            limit = positive_amount(limit)
        count = 0
        for item in self.transactions.latest():
            if criteria.matches(item):
                yield item
                count += 1
                if limit is not None and count >= limit:
                    break

    def update(self, transaction_id: str, **changes: str | None) -> Transaction:
        with self.directory.write_lock():
            original = self.transactions.find(transaction_id)
            fields: dict = {}
            for key, value in changes.items():
                if value is None:
                    continue
                if key == "date":
                    fields[key] = validate_date(value)
                elif key == "type":
                    fields[key] = validate_type(value)
                elif key == "category":
                    fields[key] = self.require_category(value, self.categories.all())
                elif key == "amount":
                    fields[key] = positive_amount(value)
                elif key == "tags":
                    fields[key] = parse_tags(value)
                elif key == "memo":
                    fields[key] = value
                else:
                    raise BudgetError("수정할 수 없는 필드입니다.", "update -help를 확인하세요.")
            if not fields:
                raise BudgetError("수정할 필드가 없습니다.", "update -help에서 수정 옵션을 확인하세요.")
            updated = replace(original, **fields)
            self.transactions.update(original, updated)
        return updated

    def delete(self, transaction_id: str) -> None:
        with self.directory.write_lock():
            self.transactions.delete(transaction_id)

    def add_category(self, value: str) -> str:
        name = category_name(value)
        with self.directory.write_lock():
            names = self.categories.all()
            if name in names:
                raise BudgetError(f"이미 등록된 카테고리입니다. {name}", "다른 이름을 입력하세요.")
            names.add(name)
            self.categories.save(names)
        return name

    def remove_category(self, value: str) -> str:
        name = category_name(value)
        with self.directory.write_lock():
            names = self.categories.all()
            if name not in names:
                raise BudgetError(f"카테고리를 찾을 수 없습니다. {name}", "category list를 확인하세요.")
            if any(item.category == name for item in self.transactions.ascending()):
                raise BudgetError(f"거래에서 사용 중인 카테고리입니다. {name}",
                                  "해당 거래의 카테고리를 update로 변경한 뒤 삭제하세요.")
            if any(rule.category == name for rule in self.recurring.all().values()):
                raise BudgetError(f"반복 규칙에서 사용 중인 카테고리입니다. {name}",
                                  "해당 반복 규칙을 먼저 삭제하세요.")
            names.remove(name)
            self.categories.save(names)
        return name

    def set_budget(self, month: str, amount: str | int) -> int:
        month = validate_month(month)
        amount = positive_amount(amount)
        with self.directory.write_lock():
            budgets = self.budgets.all()
            budgets[month] = amount
            self.budgets.save(budgets)
        return amount

    def get_budget(self, month: str) -> int | None:
        return self.budgets.all().get(validate_month(month))

    def add_recurring(self, *, type: str, category: str, amount: str | int, day: str | int,
                      memo: str = "", tags: str = "") -> RecurringRule:
        day_number = positive_amount(day)
        with self.directory.write_lock():
            name = self.require_category(category, self.categories.all())
            rule = RecurringRule.create(type=type, category=name, amount=positive_amount(amount),
                                        day=day_number, memo=memo, tags=parse_tags(tags))
            rules = self.recurring.all()
            rules[rule.id] = rule
            self.recurring.save(rules)
        return rule

    def remove_recurring(self, rule_id: str) -> None:
        with self.directory.write_lock():
            rules = self.recurring.all()
            if rule_id not in rules:
                raise BudgetError("반복 규칙을 찾을 수 없습니다.", "recurring list로 ID를 확인하세요.")
            del rules[rule_id]
            self.recurring.save(rules)

    def run_recurring(self, month: str) -> int:
        validate_month(month)
        with self.directory.write_lock():
            available = self.categories.all()
            rules = self.recurring.all()
            for rule in rules.values():
                self.require_category(rule.category, available)
            candidates = {item.id: item for item in
                          (rule.occurrence(month) for rule in rules.values())}
            for item in self.transactions.ascending():
                candidates.pop(item.id, None)
            if candidates:
                self.transactions.add_many(candidates.values())
        return len(candidates)

    def backup(self) -> Path:
        with self.directory.write_lock():
            return self.directory.backup()

    @timed
    def summary(self, month: str, top: int = 3) -> Summary:
        month = validate_month(month)
        top = positive_amount(top)
        count = income = expense = 0
        categories: dict[str, int] = {}
        for item in self.transactions.ascending():
            if not item.date.startswith(month + "-"):
                continue
            count += 1
            if item.type == "income":
                income += item.amount
            else:
                expense += item.amount
                categories[item.category] = categories.get(item.category, 0) + item.amount
        ranked = tuple(sorted(categories.items(), key=lambda pair: (-pair[1], pair[0]))[:top])
        return Summary(month, count, income, expense, self.get_budget(month), ranked)

    def import_csv(self, path: Path) -> int:
        count = 0
        with self.directory.write_lock():
            available = self.categories.all()

            def items() -> Iterator[Transaction]:
                nonlocal count
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    reader = csv.DictReader(stream, strict=True)
                    fields = reader.fieldnames or []
                    if len(fields) != len(set(fields)) or not REQUIRED_FIELDS.issubset(fields):
                        raise BudgetError("CSV 헤더가 올바르지 않습니다.",
                                          "date,type,category,amount 헤더를 포함하세요.")
                    try:
                        for row in reader:
                            try:
                                if None in row or any(row.get(key) is None for key in REQUIRED_FIELDS):
                                    raise BudgetError("CSV 열 개수가 올바르지 않습니다.", "헤더와 행의 열을 확인하세요.")
                                item = Transaction.create(
                                    date=validate_date(row["date"].strip()), type=row["type"].strip(),
                                    category=self.require_category(row["category"], available),
                                    amount=positive_amount(row["amount"].strip()), memo=row.get("memo") or "",
                                    tags=parse_tags(row.get("tags") or ""))
                            except BudgetError as exc:
                                raise BudgetError(f"CSV {reader.line_num}행에서 오류가 발생했습니다. {exc}", exc.hint) from None
                            count += 1
                            yield item
                    except csv.Error as exc:
                        raise BudgetError(f"CSV를 읽을 수 없습니다. {exc}", "따옴표와 쉼표 형식을 확인하세요.") from None

            self.transactions.add_many(items())
        return count

    def export_csv(self, path: Path, *, month: str | None = None,
                   start: str | None = None, end: str | None = None) -> int:
        if month and (start or end):
            raise BudgetError("월과 날짜 범위를 함께 사용할 수 없습니다.", "-month 또는 -from/-to를 선택하세요.")
        if not month and not start and not end:
            raise BudgetError("내보낼 기간이 필요합니다.", "-month 또는 -from/-to를 지정하세요.")
        if month:
            validate_month(month)
        filters = Filters(start=start, end=end)
        path = path.expanduser().resolve()
        if path in self.directory.protected_paths():
            raise BudgetError("저장 파일을 CSV로 덮어쓸 수 없습니다.", "다른 출력 경로를 지정하세요.")
        count = 0
        with atomic_text(path, newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for item in self.search(filters):
                if month and not item.date.startswith(month + "-"):
                    continue
                writer.writerow({"date": item.date, "type": item.type, "category": item.category,
                                 "amount": item.amount, "memo": item.memo, "tags": ",".join(item.tags)})
                count += 1
        return count
