from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.data = str(Path(self.temp.name) / "data")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def cli(self, *args: str, input: str = "", code: int = 0) -> subprocess.CompletedProcess[str]:
        result = subprocess.run([sys.executable, "-X", "utf8", "-m", "budget_app", "-data-dir", self.data, *args],
                                cwd=ROOT, input=input, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_help_and_errors(self) -> None:
        for args in (("-help",), ("add", "-help"), ("category", "add", "-help"),
                     ("budget", "set", "-help"), ("export", "-help")):
            self.assertIn("usage:", self.cli(*args).stdout)
        bad = self.cli("add", input="2024-13-40\n", code=1)
        self.assertIn("[힌트]", bad.stderr)
        self.assertIn("[오류]", self.cli("delete", "-id", "missing", code=1).stderr)
        self.assertIn("[힌트]", self.cli("summary", code=2).stderr)
        self.assertIn("[오류]", self.cli("export", "-out", "unused.csv", code=1).stderr)

    def test_full_workflow(self) -> None:
        output = self.cli("add", input="2024-01-15\nexpense\nfood\n15000\n점심\nmeal,work\n").stdout
        transaction_id = re.search(r"TX-[0-9A-F]{32}", output).group()
        self.assertIn(transaction_id, self.cli("list", "-limit", "3").stdout)
        self.assertIn(transaction_id, self.cli("search", "-from", "2024-01-01", "-to", "2024-01-31",
                                                "-category", "food", "-type", "expense", "-q", "점심", "-tag", "meal").stdout)
        self.cli("budget", "set", "--month", "2024-01", "--amount", "10000")
        self.assertIn("10000원", self.cli("budget", "get", "-month", "2024-01").stdout)
        summary = self.cli("summary", "-month", "2024-01", "-top", "3").stdout
        self.assertIn("사용률 150.0%", summary)
        self.assertIn("[경고]", summary)
        self.cli("category", "add", input="coffee\n")
        self.assertIn("coffee", self.cli("category", "list").stdout)
        self.cli("update", "--id", transaction_id, "-category", "coffee", "-amount", "12000")
        self.cli("category", "remove", "-name", "coffee", code=1)
        with TemporaryDirectory() as temp:
            csv_path = str(Path(temp) / "export.csv")
            self.assertIn("1 records", self.cli("export", "-out", csv_path, "-month", "2024-01").stdout)
            self.assertIn("imported=1", self.cli("import", "--from", csv_path).stdout)
        self.cli("delete", "--id", transaction_id)
        self.assertNotIn(transaction_id, self.cli("list").stdout)
        self.assertIn("삭제 완료", self.cli("category", "remove", "-name", "other").stdout)
