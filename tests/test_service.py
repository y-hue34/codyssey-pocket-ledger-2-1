import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from budget_app.errors import BudgetError
from budget_app.models import Transaction, positive_amount, validate_date, validate_month
from budget_app.service import BudgetService, Filters
from budget_app.storage import DataDirectory, atomic_text, reverse_lines


class ServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.directory = DataDirectory(self.root / "data")
        self.service = BudgetService(self.directory)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def add(self, date="2024-01-15", type="expense", category="food", amount=15000,
            memo="점심", tags="meal,work") -> Transaction:
        return self.service.add(date=date, type=type, category=category, amount=amount, memo=memo, tags=tags)

    def test_initialization_and_validation(self) -> None:
        for path in (self.directory.transactions, self.directory.categories, self.directory.budgets,
                     self.directory.recurring):
            self.assertTrue(path.exists())
        self.assertIn("food", self.service.categories.all())
        for value in ("2024-13-40", "2024-2-01", "2023-02-29"):
            with self.assertRaises(BudgetError):
                validate_date(value)
        for value in ("0", "-1", "1.5", True):
            with self.assertRaises(BudgetError):
                positive_amount(value)
        with self.assertRaises(BudgetError):
            validate_month("2024-13")
        with self.assertRaises(BudgetError):
            self.add(category="missing")
        with self.assertRaises(BudgetError):
            self.add(type="other")

    def test_crud_sort_and_filters(self) -> None:
        newer = self.add("2024-02-01", memo="Coffee", tags="Meal,work")
        older = self.add("2024-01-01", type="income", category="salary", amount=3000000)
        self.assertEqual([x.id for x in self.service.search()], [newer.id, older.id])
        self.assertEqual([x.id for x in self.service.search(limit=1)], [newer.id])
        filters = Filters(start="2024-02-01", end="2024-02-29", category="food", type="expense", query="coffee", tag="meal")
        self.assertEqual(list(self.service.search(filters)), [newer])
        updated = self.service.update(older.id, date="2024-03-01", amount="3100000", memo="", tags="")
        self.assertEqual(list(self.service.search())[0], updated)
        self.assertEqual(updated.tags, ())
        self.service.delete(newer.id)
        self.assertEqual(list(self.service.search()), [updated])
        for operation in (lambda: self.service.delete(newer.id),
                          lambda: self.service.update(newer.id, memo="x"),
                          lambda: self.service.update(older.id)):
            with self.assertRaises(BudgetError):
                operation()

    def test_summary_budget_and_categories(self) -> None:
        self.service.add_category("coffee")
        self.add(amount=120, category="coffee")
        self.add(amount=80, category="food")
        self.add(type="income", category="salary", amount=500)
        self.service.set_budget("2024-01", 100)
        result = self.service.summary("2024-01", 1)
        self.assertEqual((result.income, result.expense, result.balance), (500, 200, 300))
        self.assertEqual(result.top, (("coffee", 120),))
        self.assertEqual(result.usage, 200)
        self.assertEqual(self.service.summary("2024-02").count, 0)
        with self.assertRaises(BudgetError):
            self.service.remove_category("coffee")
        self.service.add_category("unused")
        self.service.remove_category("unused")
        self.assertNotIn("unused", self.service.categories.all())

    def test_same_date_uses_creation_order(self) -> None:
        first = self.add(memo="첫 번째")
        second = self.add(memo="두 번째")
        self.assertEqual([item.id for item in self.service.search()], [second.id, first.id])

    def test_csv_round_trip_and_failed_import_is_atomic(self) -> None:
        original = self.add(memo='점심, "메뉴"\n기록', tags="meal,work")
        export = self.root / "export.csv"
        self.assertEqual(self.service.export_csv(export, month="2024-01"), 1)
        with export.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(rows[0]["memo"], original.memo)
        self.assertEqual(self.service.import_csv(export), 1)
        self.assertEqual(len(list(self.service.search())), 2)
        bad = self.root / "bad.csv"
        bad.write_text("date,type,category,amount\n2024-01-01,expense,food,10\n2024-01-02,expense,missing,20\n", encoding="utf-8")
        before = self.directory.transactions.read_bytes()
        with self.assertRaises(BudgetError):
            self.service.import_csv(bad)
        self.assertEqual(self.directory.transactions.read_bytes(), before)
        for kwargs in ({}, {"month": "2024-01", "start": "2024-01-01"},
                       {"start": "2024-02-01", "end": "2024-01-01"}):
            with self.assertRaises(BudgetError):
                self.service.export_csv(export, **kwargs)
        with self.assertRaises(BudgetError):
            self.service.export_csv(self.directory.transactions, month="2024-01")

    def test_large_import_and_reverse_stream(self) -> None:
        source = self.root / "large.csv"
        with source.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["date", "type", "category", "amount", "memo", "tags"])
            for index in range(4200):
                writer.writerow([f"2024-01-{index % 28 + 1:02d}", "expense", "food", index + 1, "기록", ""])
        self.assertEqual(self.service.import_csv(source), 4200)
        latest = self.service.search()
        previous = next(latest).sort_key
        count = 1
        for item in latest:
            self.assertLess(item.sort_key, previous)
            previous = item.sort_key
            count += 1
        self.assertEqual(count, 4200)
        lines = self.root / "lines.txt"
        lines.write_text("가나다\n라마바\n끝", encoding="utf-8")
        self.assertEqual([x.decode() for x in reverse_lines(lines, 5)], ["끝", "라마바", "가나다"])

    def test_atomic_failure_lock_and_corruption(self) -> None:
        item = self.add()
        original = self.directory.transactions.read_bytes()
        with patch("budget_app.storage.os.replace", side_effect=OSError("test")):
            with self.assertRaises(OSError):
                self.service.update(item.id, memo="changed")
        self.assertEqual(self.directory.transactions.read_bytes(), original)
        self.assertFalse(self.directory.lock_path.exists())
        with self.directory.write_lock():
            with self.assertRaises(BudgetError):
                self.service.delete(item.id)
        self.directory.transactions.write_text("{broken\n", encoding="utf-8")
        with self.assertRaises(BudgetError):
            list(self.service.search())

    def test_recurring_and_backup(self) -> None:
        rule = self.service.add_recurring(type="expense", category="rent", amount=50000, day=31, memo="월세")
        with self.assertRaises(BudgetError):
            self.service.remove_category("rent")
        self.assertEqual(self.service.run_recurring("2024-02"), 1)
        self.assertEqual(self.service.run_recurring("2024-02"), 0)
        self.assertEqual(next(self.service.search()).date, "2024-02-29")
        self.service.remove_recurring(rule.id)
        self.service.set_budget("2024-02", 60000)
        archive = self.service.backup()
        with ZipFile(archive) as backup:
            self.assertEqual(set(backup.namelist()), {"transactions.jsonl", "categories.jsonl", "budgets.jsonl", "recurring.jsonl"})
            self.assertIn(b"50000", backup.read("transactions.jsonl"))

    def test_atomic_text_does_not_replace_on_exception(self) -> None:
        path = self.root / "file.txt"
        path.write_text("original", encoding="utf-8")
        with self.assertRaises(ValueError):
            with atomic_text(path) as stream:
                stream.write("partial")
                raise ValueError("stop")
        self.assertEqual(path.read_text(encoding="utf-8"), "original")
