"""격리된 임시 폴더에서 CLI를 실행하고 검증 기록을 만든다."""
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "demo-transcript.md"


def main() -> None:
    lines = ["# 콘솔 실행 기록", "", "임시 저장 폴더에서 실제 CLI를 실행했습니다. 예시 데이터만 사용했습니다.", ""]
    with TemporaryDirectory() as temp:
        root = Path(temp)
        data = root / "data"
        csv_path = root / "export.csv"

        def run(args: list[str], *, input_text: str = "", expected: int = 0) -> str:
            command = [sys.executable, "-X", "utf8", "-m", "budget_app", "-data-dir", str(data), *args]
            result = subprocess.run(command, cwd=ROOT, input=input_text, capture_output=True,
                                    encoding="utf-8", timeout=30)
            if result.returncode != expected:
                raise RuntimeError(f"명령 종료 코드 불일치 {args[0]}: {result.returncode}")
            display = " ".join(args).replace(str(root), "<temp>")
            output = (result.stdout + result.stderr).replace(str(root), "<temp>")
            lines.extend(["~~~text", f"$ python -m budget_app -data-dir <temp>/data {display}"])
            if input_text:
                lines.append("입력값")
                lines.extend(input_text.rstrip("\n").splitlines())
            lines.extend([output.rstrip(), f"exit={result.returncode}", "~~~", ""])
            return result.stdout

        added = run(["add"], input_text="2024-01-15\nexpense\nfood\n15000\n점심\nmeal,work\n")
        transaction_id = re.search(r"TX-[0-9A-F]{32}", added).group()
        run(["list", "-limit", "3"])
        run(["search", "-from", "2024-01-01", "-to", "2024-01-31", "-tag", "meal"])
        run(["budget", "set", "-month", "2024-01", "-amount", "10000"])
        run(["summary", "-month", "2024-01", "-top", "3"])
        run(["category", "add", "-name", "coffee"])
        run(["update", "-id", transaction_id, "-category", "coffee", "-amount", "12000"])
        run(["export", "-out", str(csv_path), "-month", "2024-01"])
        run(["import", "-from", str(csv_path)])
        run(["delete", "-id", transaction_id])
        run(["category", "remove", "-name", "other"])
        run(["recurring", "add"], input_text="31\nexpense\nrent\n50000\n월세\n\n")
        run(["recurring", "run", "-month", "2024-02"])
        run(["recurring", "run", "-month", "2024-02"])
        run(["backup"])
        run(["add"], input_text="2024-13-40\n", expected=1)
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"검증 기록 저장 완료 {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
