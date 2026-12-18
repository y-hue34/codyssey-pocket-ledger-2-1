"""격리된 임시 폴더에서 스트리밍과 전체 적재의 비용을 비교한다."""
import argparse
from datetime import date, timedelta
import gc
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from budget_app.models import Transaction
from budget_app.service import BudgetService
from budget_app.storage import DataDirectory, write_records


def measure(operation: Callable[[], dict]) -> dict:
    gc.collect()
    tracemalloc.start()
    start = perf_counter()
    try:
        result = operation()
        elapsed = perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"seconds": round(elapsed, 3), "peak_python_bytes": peak, **result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-count", type=int, default=100000)
    parser.add_argument("-out", type=Path)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("-count는 양수여야 합니다.")
    with TemporaryDirectory() as temp:
        directory = DataDirectory(Path(temp) / "data")
        service = BudgetService(directory)
        start = perf_counter()
        first_day = date(2024, 1, 1)

        def records():
            for i in range(args.count):
                day = first_day + timedelta(days=i * 360 // args.count)
                item = Transaction(f"TX-{i + 1:032X}", "expense", day.isoformat(),
                                   1000 + i % 1000, "food", "sample", ("meal",), i + 1)
                yield item.record()

        write_records(directory.transactions, records())
        seed_seconds = round(perf_counter() - start, 3)

        def materialized() -> dict:
            items = list(service.search())
            return {"count": len(items), "amount": sum(item.amount for item in items)}

        def streamed() -> dict:
            count = amount = 0
            for item in service.search():
                count += 1
                amount += item.amount
            return {"count": count, "amount": amount}

        def limited() -> dict:
            count = amount = 0
            for item in service.search(limit=20):
                count += 1
                amount += item.amount
            return {"count": count, "amount": amount}

        full = measure(materialized)
        stream = measure(streamed)
        limit = measure(limited)
        if (full["count"], full["amount"]) != (stream["count"], stream["amount"]):
            raise RuntimeError("전체 적재와 스트리밍 결과가 다릅니다.")
        if limit["count"] != min(args.count, 20):
            raise RuntimeError("제한 조회 건수가 다릅니다.")
        report = {
            "python": platform.python_version(), "os": platform.system(),
            "records": args.count, "file_bytes": directory.transactions.stat().st_size,
            "seed_seconds": seed_seconds, "materialized": full,
            "streamed": stream, "limit_20": limit,
        }
    output = json.dumps(report, ensure_ascii=False, indent=2)
    print(output)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
