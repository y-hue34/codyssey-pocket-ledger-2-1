import argparse
from pathlib import Path
import sys

from .decorators import handle_errors, timed
from .models import Transaction, positive_amount, validate_date, validate_type
from .service import BudgetService, Filters, Summary
from .storage import DataDirectory


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, add_help=False, allow_abbrev=False, **kwargs)
        self.add_argument("-help", "--help", "-h", action="help", help="사용 방법 표시")

    def error(self, message: str) -> None:
        print(f"[오류] {message}\n[힌트] {self.prog} -help를 확인하세요.", file=sys.stderr)
        raise SystemExit(2)


def data_option(parser: Parser, *, root: bool = False) -> None:
    parser.add_argument("-data-dir", "--data-dir", type=Path,
                        default=Path("data") if root else argparse.SUPPRESS,
                        help="저장 폴더, 기본값 ./data")


def option(parser: Parser, name: str, **kwargs) -> None:
    parser.add_argument("-" + name, "--" + name, **kwargs)


def period_options(parser: Parser) -> None:
    option(parser, "from", dest="start", help="시작일 YYYY-MM-DD")
    option(parser, "to", dest="end", help="종료일 YYYY-MM-DD")


def make_parser() -> Parser:
    parser = Parser(prog="python -m budget_app", description="파일 기반 용돈 기입장")
    data_option(parser, root=True)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)

    def command(name: str, help_text: str) -> Parser:
        child = commands.add_parser(name, help=help_text)
        data_option(child)
        return child

    command("add", "대화형으로 거래 추가")
    listing = command("list", "최신 거래 목록")
    option(listing, "limit", default="20", help="최대 출력 건수, 기본값 20")
    search = command("search", "조건으로 거래 검색")
    period_options(search)
    for name in ("category", "type", "q", "tag", "limit"):
        option(search, name, help={"q": "메모 키워드", "limit": "최대 출력 건수"}.get(name, name + " 조건"))
    summary = command("summary", "월별 수입·지출 요약")
    option(summary, "month", required=True, help="조회 월 YYYY-MM")
    option(summary, "top", default="3", help="지출 상위 카테고리 수, 기본값 3")
    update = command("update", "옵션으로 거래 수정")
    option(update, "id", required=True, help="거래 ID")
    for name in ("date", "type", "category", "amount", "memo", "tags"):
        option(update, name, help=name + " 새 값, 빈 메모·태그는 빈 문자열")
    delete = command("delete", "거래 삭제")
    option(delete, "id", required=True, help="거래 ID")
    importing = command("import", "CSV 거래 가져오기")
    option(importing, "from", dest="source", required=True, type=Path, help="입력 CSV 경로")
    exporting = command("export", "기간별 거래 CSV 내보내기")
    option(exporting, "out", required=True, type=Path, help="출력 CSV 경로")
    option(exporting, "month", help="조회 월 YYYY-MM")
    period_options(exporting)

    category = command("category", "카테고리 관리")
    categories = category.add_subparsers(dest="action", required=True, parser_class=Parser)
    for action in ("add", "list", "remove"):
        child = categories.add_parser(action)
        data_option(child)
        if action != "list":
            option(child, "name", help="카테고리명, 생략하면 대화형 입력")
    budget = command("budget", "월 예산 설정·조회")
    budgets = budget.add_subparsers(dest="action", required=True, parser_class=Parser)
    for action in ("set", "get"):
        child = budgets.add_parser(action)
        data_option(child)
        option(child, "month", required=True, help="예산 월 YYYY-MM")
        if action == "set":
            option(child, "amount", required=True, help="양수 정수 금액")
    recurring = command("recurring", "월별 반복 거래 관리")
    rules = recurring.add_subparsers(dest="action", required=True, parser_class=Parser)
    for action in ("add", "list", "remove", "run"):
        child = rules.add_parser(action)
        data_option(child)
        if action == "remove":
            option(child, "id", required=True, help="반복 규칙 ID")
        if action == "run":
            option(child, "month", required=True, help="생성할 월 YYYY-MM")
    command("backup", "저장 파일 ZIP 백업 생성")
    return parser


def print_transaction(item: Transaction) -> None:
    print(f"{item.id} | {item.date} | {item.type:<7} | {item.category:<12} | "
          f"{item.amount:>12} | {item.memo} | {','.join(item.tags)}")


def print_summary(result: Summary) -> None:
    if not result.count:
        print("[데이터 없음] 해당 월의 거래가 없습니다.")
    print(f"총 수입: {result.income}원\n총 지출: {result.expense}원\n잔액: {result.balance}원")
    if result.budget is not None:
        print(f"예산: {result.budget}원 (사용률 {result.usage:.1f}%)")
        if result.expense > result.budget:
            print(f"[경고] 예산을 {result.expense - result.budget}원 초과했습니다.")
    if result.top:
        print(f"\n지출 TOP {len(result.top)}")
        for index, (category, amount) in enumerate(result.top, 1):
            print(f"{index}) {category} {amount}원")


def run(args: argparse.Namespace) -> int:
    service = BudgetService(DataDirectory(args.data_dir))
    if args.command == "add":
        date = validate_date(input("날짜(YYYY-MM-DD): ").strip())
        type = validate_type(input("타입(income/expense): ").strip())
        category = service.require_category(input("카테고리: ").strip(), service.categories.all())
        amount = positive_amount(input("금액(양수): ").strip())
        memo = input("메모(선택): ")
        tags = input("태그(쉼표로 구분, 없으면 엔터): ")
        item = service.add(date=date, type=type, category=category, amount=amount, memo=memo, tags=tags)
        print(f"[저장 완료] id={item.id}")
    elif args.command in ("list", "search"):
        filters = None if args.command == "list" else Filters(
            args.start, args.end, args.category, args.type, args.q, args.tag)
        limit = positive_amount(args.limit) if args.limit is not None else None
        count = 0
        for item in service.search(filters, limit):
            print_transaction(item)
            count += 1
        if not count:
            print("[데이터 없음] 조건에 맞는 거래가 없습니다.")
    elif args.command == "update":
        item = service.update(args.id, date=args.date, type=args.type, category=args.category,
                              amount=args.amount, memo=args.memo, tags=args.tags)
        print(f"[수정 완료] id={item.id}")
    elif args.command == "delete":
        service.delete(args.id)
        print(f"[삭제 완료] id={args.id}")
    elif args.command == "summary":
        print_summary(service.summary(args.month, positive_amount(args.top)))
    elif args.command == "budget":
        if args.action == "set":
            amount = service.set_budget(args.month, args.amount)
            print(f"[저장 완료] {args.month} 예산 {amount}원")
        else:
            amount = service.get_budget(args.month)
            print(f"{args.month} 예산 {amount}원" if amount is not None else "[데이터 없음] 설정된 예산이 없습니다.")
    elif args.command == "category":
        if args.action == "list":
            names = sorted(service.categories.all())
            print("\n".join("- " + name for name in names) if names else "[데이터 없음] 카테고리가 없습니다.")
        else:
            name = args.name if args.name is not None else input("카테고리명: ")
            result = service.add_category(name) if args.action == "add" else service.remove_category(name)
            print(f"[{'저장' if args.action == 'add' else '삭제'} 완료] category={result}")
    elif args.command == "recurring":
        if args.action == "add":
            rule = service.add_recurring(
                day=input("매월 반복일(1~31): ").strip(),
                type=input("타입(income/expense): ").strip(),
                category=input("카테고리: ").strip(), amount=input("금액(양수): ").strip(),
                memo=input("메모(선택): "), tags=input("태그(쉼표로 구분, 없으면 엔터): "))
            print(f"[저장 완료] id={rule.id}")
        elif args.action == "list":
            rules = service.recurring.all()
            for rule in rules.values():
                print(f"{rule.id} | 매월 {rule.day}일 | {rule.type} | {rule.category} | {rule.amount} | {rule.memo}")
            if not rules:
                print("[데이터 없음] 반복 규칙이 없습니다.")
        elif args.action == "remove":
            service.remove_recurring(args.id)
            print(f"[삭제 완료] id={args.id}")
        else:
            print(f"[완료] created={service.run_recurring(args.month)}")
    elif args.command == "backup":
        print(f"[백업 완료] {service.backup()}")
    elif args.command == "import":
        count = service.import_csv(args.source)
        print(f"[완료] imported={count}, skipped=0")
    elif args.command == "export":
        count = service.export_csv(args.out, month=args.month, start=args.start, end=args.end)
        print(f"[완료] {args.out} ({count} records)")
    return 0


@handle_errors
@timed
def main(argv: list[str] | None = None) -> int:
    return run(make_parser().parse_args(argv))
