from collections.abc import Callable
import csv
from functools import wraps
import os
import sys
from time import perf_counter
from typing import ParamSpec, TypeVar

from .errors import BudgetError

P = ParamSpec("P")
R = TypeVar("R")


def handle_errors(func: Callable[P, int]) -> Callable[P, int]:
    """CLI 오류를 사용자 메시지와 종료 코드로 바꾼다."""
    @wraps(func)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> int:
        try:
            return func(*args, **kwargs)
        except BudgetError as exc:
            print(f"[오류] {exc}\n[힌트] {exc.hint}", file=sys.stderr)
        except (OSError, UnicodeError) as exc:
            print(f"[오류] 파일을 처리할 수 없습니다. {exc}\n[힌트] 경로, 권한, UTF-8 인코딩을 확인하세요.", file=sys.stderr)
        except csv.Error as exc:
            print(f"[오류] CSV 형식이 올바르지 않습니다. {exc}\n[힌트] 헤더와 따옴표를 확인하세요.", file=sys.stderr)
        except KeyboardInterrupt:
            print("\n[오류] 입력이 중단되었습니다.\n[힌트] 명령을 다시 실행하세요.", file=sys.stderr)
        except EOFError:
            print("[오류] 입력이 끝났습니다.\n[힌트] 대화형 입력을 다시 실행하세요.", file=sys.stderr)
        return 1
    return wrapped


def timed(func: Callable[P, R]) -> Callable[P, R]:
    """환경변수로 실행 시간 출력을 켤 수 있다."""
    @wraps(func)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
        start = perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            if os.environ.get("BUDGET_APP_TIMING") == "1":
                print(f"[시간] {func.__name__} {(perf_counter() - start) * 1000:.1f}ms", file=sys.stderr)
    return wrapped
