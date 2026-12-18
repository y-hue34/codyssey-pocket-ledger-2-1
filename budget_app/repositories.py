from collections.abc import Iterable, Iterator
from dataclasses import replace
from heapq import merge
from pathlib import Path
from tempfile import TemporaryDirectory

from .errors import BudgetError
from .models import RecurringRule, Transaction, category_name, positive_amount, validate_month
from .storage import DataDirectory, decode_record, read_records, reverse_lines, write_records


def transaction_records(items: Iterable[Transaction]) -> Iterator[dict]:
    for item in items:
        yield item.record()


def read_transactions(path: Path) -> Iterator[Transaction]:
    for record in read_records(path):
        yield Transaction.from_record(record)


def sort_batch(items: Iterable[Transaction], directory: Path) -> Iterator[Transaction]:
    """큰 가져오기도 일정 크기의 정렬 파일과 제한된 병합으로 처리한다."""
    with TemporaryDirectory(prefix=".sort-", dir=directory) as temp:
        root = Path(temp)
        paths: list[Path] = []
        chunk: list[Transaction] = []
        serial = 0

        def save_chunk() -> None:
            nonlocal serial
            path = root / f"chunk-{serial}.jsonl"
            serial += 1
            write_records(path, transaction_records(sorted(chunk, key=lambda item: item.sort_key)))
            paths.append(path)
            chunk.clear()

        for item in items:
            chunk.append(item)
            if len(chunk) >= 4096:
                save_chunk()
        if chunk:
            save_chunk()
        while len(paths) > 32:
            next_paths = []
            for start in range(0, len(paths), 32):
                group = paths[start:start + 32]
                path = root / f"chunk-{serial}.jsonl"
                serial += 1
                merged = merge(*(read_transactions(p) for p in group), key=lambda item: item.sort_key)
                write_records(path, transaction_records(merged))
                next_paths.append(path)
            paths = next_paths
        yield from merge(*(read_transactions(path) for path in paths), key=lambda item: item.sort_key)


class TransactionRepository:
    def __init__(self, directory: DataDirectory) -> None:
        self.directory = directory

    def ascending(self) -> Iterator[Transaction]:
        previous: tuple[str, int, str] | None = None
        for item in read_transactions(self.directory.transactions):
            if previous is not None and item.sort_key <= previous:
                raise BudgetError("거래 파일의 정렬 또는 ID가 올바르지 않습니다.", "백업을 확인하세요.")
            previous = item.sort_key
            yield item

    def latest(self) -> Iterator[Transaction]:
        previous: tuple[str, int, str] | None = None
        path = self.directory.transactions
        for line in reverse_lines(path):
            item = Transaction.from_record(decode_record(line, path))
            if previous is not None and item.sort_key >= previous:
                raise BudgetError("거래 파일의 정렬 또는 ID가 올바르지 않습니다.", "백업을 확인하세요.")
            previous = item.sort_key
            yield item

    def find(self, transaction_id: str) -> Transaction:
        for item in self.ascending():
            if item.id == transaction_id:
                return item
        raise BudgetError(f"거래 ID를 찾을 수 없습니다. {transaction_id}", "list로 거래 ID를 확인하세요.")

    def add_many(self, items: Iterable[Transaction]) -> None:
        latest_stamp = max((item.created_at for item in self.ascending()), default=0)

        def stamped() -> Iterator[Transaction]:
            nonlocal latest_stamp
            for item in items:
                latest_stamp = max(item.created_at, latest_stamp + 1)
                yield replace(item, created_at=latest_stamp)

        ordered = sort_batch(stamped(), self.directory.path)
        combined = merge(self.ascending(), ordered, key=lambda item: item.sort_key)
        write_records(self.directory.transactions, transaction_records(combined))

    def update(self, original: Transaction, updated: Transaction) -> None:
        remaining = (item for item in self.ascending() if item.id != original.id)
        combined = merge(remaining, (updated,), key=lambda item: item.sort_key)
        write_records(self.directory.transactions, transaction_records(combined))

    def delete(self, transaction_id: str) -> None:
        self.find(transaction_id)
        write_records(self.directory.transactions, transaction_records(
            item for item in self.ascending() if item.id != transaction_id))


class CategoryStore:
    def __init__(self, directory: DataDirectory) -> None:
        self.path = directory.categories

    def all(self) -> set[str]:
        result: set[str] = set()
        for record in read_records(self.path):
            if not isinstance(record.get("name"), str):
                raise BudgetError("카테고리 파일 형식이 올바르지 않습니다.", "백업을 확인하세요.")
            result.add(category_name(record["name"]))
        return result

    def save(self, names: set[str]) -> None:
        write_records(self.path, ({"name": name} for name in sorted(names)))


class BudgetStore:
    def __init__(self, directory: DataDirectory) -> None:
        self.path = directory.budgets

    def all(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for record in read_records(self.path):
            if not isinstance(record.get("month"), str) or not isinstance(record.get("amount"), int):
                raise BudgetError("예산 파일 형식이 올바르지 않습니다.", "백업을 확인하세요.")
            result[validate_month(record["month"])] = positive_amount(record["amount"])
        return result

    def save(self, budgets: dict[str, int]) -> None:
        write_records(self.path, ({"month": month, "amount": amount}
                                  for month, amount in sorted(budgets.items())))


class RecurringStore:
    def __init__(self, directory: DataDirectory) -> None:
        self.path = directory.recurring

    def all(self) -> dict[str, RecurringRule]:
        rules: dict[str, RecurringRule] = {}
        for record in read_records(self.path):
            rule = RecurringRule.from_record(record)
            if rule.id in rules:
                raise BudgetError("반복 규칙 ID가 중복됩니다.", "백업을 확인하세요.")
            rules[rule.id] = rule
        return rules

    def save(self, rules: dict[str, RecurringRule]) -> None:
        write_records(self.path, (rule.record() for rule in rules.values()))
