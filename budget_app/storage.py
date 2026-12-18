from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any, TextIO
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from .errors import BudgetError

DEFAULT_CATEGORIES = ("food", "transport", "rent", "salary", "other")


@contextmanager
def atomic_text(path: Path, *, newline: str | None = None) -> Iterator[TextIO]:
    """같은 폴더에 완전히 쓴 파일만 원본과 교체한다."""
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline=newline,
                                         dir=path.parent, prefix="." + path.name + ".",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_records(path: Path, records: Iterable[dict[str, Any]]) -> None:
    with atomic_text(path, newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


def decode_record(line: str | bytes, path: Path) -> dict[str, Any]:
    try:
        record = json.loads(line)
        if not isinstance(record, dict):
            raise ValueError
        return record
    except (ValueError, UnicodeError):
        raise BudgetError(f"{path.name}의 JSONL 형식이 올바르지 않습니다.",
                          "파일을 보존하고 백업에서 해당 줄을 확인하세요.") from None


def read_records(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield decode_record(line, path)


def reverse_lines(path: Path, block_size: int = 65536) -> Iterator[bytes]:
    """파일 끝부터 블록 단위로 읽어 줄 전체를 역순으로 반환한다."""
    with path.open("rb") as stream:
        position = stream.seek(0, os.SEEK_END)
        tail = b""
        while position:
            size = min(position, block_size)
            position -= size
            stream.seek(position)
            parts = (stream.read(size) + tail).split(b"\n")
            tail = parts[0]
            for line in reversed(parts[1:]):
                if line.strip():
                    yield line.removesuffix(b"\r")
        if tail.strip():
            yield tail.removesuffix(b"\r")


class DataDirectory:
    def __init__(self, directory: Path) -> None:
        self.path = directory.expanduser().resolve()
        self.transactions = self.path / "transactions.jsonl"
        self.categories = self.path / "categories.jsonl"
        self.budgets = self.path / "budgets.jsonl"
        self.recurring = self.path / "recurring.jsonl"
        self.lock_path = self.path / ".write.lock"

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        self.path.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise BudgetError("다른 쓰기 작업이 진행 중입니다.",
                              "잠시 후 다시 시도하세요. 중단된 작업이 없다면 .write.lock을 확인하세요.") from None
        try:
            os.close(fd)
            yield
        finally:
            self.lock_path.unlink(missing_ok=True)

    def initialize(self) -> None:
        if all(path.exists() for path in (self.transactions, self.categories, self.budgets, self.recurring)):
            return
        with self.write_lock():
            if not self.transactions.exists():
                write_records(self.transactions, ())
            if not self.categories.exists():
                write_records(self.categories, ({"name": name} for name in DEFAULT_CATEGORIES))
            if not self.budgets.exists():
                write_records(self.budgets, ())
            if not self.recurring.exists():
                write_records(self.recurring, ())

    def protected_paths(self) -> set[Path]:
        return {path.resolve() for path in (self.transactions, self.categories, self.budgets,
                                              self.recurring, self.lock_path)}

    def backup(self) -> Path:
        folder = self.path / "backups"
        folder.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        destination = folder / f"ledger-{stamp}-{uuid4().hex[:8]}.zip"
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=folder, suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
            with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
                for path in (self.transactions, self.categories, self.budgets, self.recurring):
                    archive.write(path, arcname=path.name)
            with temporary.open("rb+") as stream:
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return destination
