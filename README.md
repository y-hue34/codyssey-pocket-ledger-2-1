# 나만의 용돈 기입장

Python 표준 라이브러리만 사용하는 파일 기반 콘솔 가계부입니다. 거래를 추가하고 검색·수정·삭제하며 월별 지출과 예산을 확인할 수 있습니다. Python 3.10 이상에서 실행합니다.

## 실행 방법

저장소 루트에서 다음 명령을 실행합니다. 별도 패키지 설치는 필요하지 않습니다.

~~~sh
python -m budget_app -help
python -m budget_app add
python -m budget_app list -limit 10
~~~

`add`는 날짜, 타입, 카테고리, 금액, 메모, 태그를 순서대로 입력받습니다. 날짜는 `YYYY-MM-DD`, 타입은 `income` 또는 `expense`, 금액은 양수 정수입니다. 카테고리가 없으면 먼저 `category add`로 등록하세요.

기본 저장 위치는 실행한 폴더의 `data`입니다. `-data-dir`로 다른 폴더를 지정할 수 있습니다. 명령별 도움말은 `python -m budget_app search -help`처럼 확인합니다. 옵션은 `-month` 형태를 기본으로 설명하며 `--month` 형태도 지원합니다.

~~~sh
python -m budget_app -data-dir my-data category list
python -m budget_app list -limit 5 -data-dir my-data
~~~

## 주요 명령

~~~sh
python -m budget_app category list
python -m budget_app category add -name coffee
python -m budget_app category remove -name coffee
python -m budget_app list -limit 20
python -m budget_app search -from 2024-01-01 -to 2024-01-31 -category food -type expense -q 점심 -tag meal
python -m budget_app budget set -month 2024-01 -amount 500000
python -m budget_app budget get -month 2024-01
python -m budget_app summary -month 2024-01 -top 3
~~~

`list`의 기본 한도는 20건입니다. 검색 조건은 함께 적용되며 날짜의 양 끝을 포함합니다. `summary`는 수입, 지출, 잔액, 지출 카테고리 순위와 설정된 예산의 사용률을 출력합니다. 지출이 예산보다 크면 초과 경고를 표시합니다.

수정은 옵션 방식으로 고정했습니다. `list`에서 확인한 실제 거래 ID를 `TX_ID` 자리에 넣습니다. 수정할 필드만 지정할 수 있고, 메모와 태그는 빈 문자열로 지웁니다.

~~~sh
python -m budget_app update -id TX_ID -amount 12000 -memo 점심 -tags meal,work
python -m budget_app delete -id TX_ID
~~~

카테고리 삭제는 거래 또는 반복 규칙에서 사용 중이면 거부됩니다. 먼저 해당 거래를 수정하거나 반복 규칙을 삭제하세요.

## CSV 가져오기와 내보내기

~~~sh
python -m budget_app import -from examples/import.csv
python -m budget_app export -out january.csv -month 2024-01
python -m budget_app export -out period.csv -from 2024-01-01 -to 2024-01-31
~~~

내보내기는 월 또는 날짜 범위 중 하나가 필요합니다. 시작일이나 종료일 하나만 지정해도 됩니다. 가져오기는 전체 행을 검증한 뒤 반영합니다. 한 행이라도 잘못되면 거래 파일은 변경되지 않습니다. 가져온 행에는 새 ID가 부여되므로 같은 파일을 다시 가져오면 중복 거래가 생깁니다.

CSV는 UTF-8 헤더를 사용합니다. 가져오기는 UTF-8 BOM도 허용합니다. 쉼표나 줄바꿈이 포함된 필드는 CSV 규칙에 맞게 따옴표로 감쌉니다.

가져오기 예시는 [examples/import.csv](examples/import.csv)에 있습니다.

| 열 | 필수 | 형식 |
| --- | --- | --- |
| `date` | Y | `YYYY-MM-DD` |
| `type` | Y | `income` 또는 `expense` |
| `category` | Y | 등록된 카테고리명 |
| `amount` | Y | 양수 정수 |
| `memo` | N | 문자열 |
| `tags` | N | 쉼표로 구분한 문자열 |

~~~csv
date,type,category,amount,memo,tags
2024-01-15,expense,food,15000,점심,"meal,work"
~~~

## 저장 파일과 안전성

| 파일 | JSONL 한 줄 예시 |
| --- | --- |
| `transactions.jsonl` | 거래 ID, 타입, 날짜, 금액, 카테고리, 메모, 태그, 생성 시각 |
| `categories.jsonl` | `{"name":"food"}` |
| `budgets.jsonl` | `{"month":"2024-01","amount":500000}` |
| `recurring.jsonl` | 반복 규칙 ID, 타입, 카테고리, 금액, 매월 일자, 메모, 태그 |

첫 실행 시 파일을 생성하고 `food`, `transport`, `rent`, `salary`, `other` 카테고리를 준비합니다. 기존 카테고리 파일이 비어 있으면 자동으로 다시 채우지 않습니다.

거래는 날짜와 생성 시각 순으로 저장합니다. `reverse_lines`가 파일 끝에서 블록을 읽고 `yield`로 줄을 반환해 목록과 검색을 최신순으로 스트리밍합니다. `-limit`에 도달하면 읽기를 멈춥니다. 요약도 한 줄씩 누적합니다. 대량 CSV는 일정 크기의 정렬 파일을 만들고 제한된 수씩 병합합니다.

### CSV와 JSONL 선택

| 형식 | 장점 | 단점 |
| --- | --- | --- |
| CSV | 표 계산 프로그램에서 열기 쉽고 고정 열의 교환에 적합 | 중첩 값과 태그 목록을 별도로 인코딩해야 하며 따옴표와 줄바꿈 처리가 필요 |
| JSONL | 한 줄에 독립 JSON 객체를 저장하고 태그 배열과 정수 타입을 그대로 보존 | 스프레드시트에서 바로 보기 어렵고 필드명이 반복돼 파일이 커질 수 있음 |

내부 저장은 태그 배열의 타입 보존과 줄 단위 읽기를 위해 JSONL을 선택했습니다. 외부 교환에는 표 계산 도구에서 다루기 쉬운 CSV를 사용합니다. JSONL도 파일 전체를 다시 쓰는 갱신 비용은 남으므로 쓰기가 잦은 대규모 서비스에는 데이터베이스를 검토해야 합니다.

### 10만 건 확장성 측정

동일한 합성 거래 100,000건을 날짜순 JSONL로 만든 뒤 같은 검색 결과를 전체 리스트로 적재하는 경우와 한 건씩 누적하는 경우를 비교했습니다. Windows, Python 3.12.10에서 실행한 [측정 원본](docs/scale-benchmark.json)을 기준으로 합니다. 파일 크기는 16,488,895바이트(약 15.73 MiB)였습니다.

| 작업 | 시간 | Python 할당 최고치 | 결과 |
| --- | ---: | ---: | --- |
| 전체 리스트 적재 후 합산 | 4.432초 | 53.46 MiB | 100,000건, 149,950,000원 |
| 스트리밍 전체 합산 | 3.916초 | 0.23 MiB | 100,000건, 149,950,000원 |
| 최신 20건 조회 | 0.002초 | 0.15 MiB | 20건 |

전체 합산의 최고 할당량은 약 233배 작았고 약 99.57% 감소했습니다. `tracemalloc`으로 측정한 Python 할당량이며 프로세스 전체 메모리나 운영체제 파일 캐시는 포함하지 않습니다. 시간은 추적기를 켠 단일 실행 결과로, 디스크와 환경에 따라 달라집니다. 최신 20건은 전체 합산과 작업량이 다릅니다.

병목과 한계는 다음과 같습니다.

- 전체 적재는 거래 수 N에 비례해 메모리가 늘어납니다. `search()`는 줄을 순차 생성하므로 조회 중 거래 객체를 누적하지 않습니다. 역방향 읽기 블록은 64 KiB입니다. 조건이 드물면 `-limit`이 있어도 최악에는 100,000건을 검사합니다.
- 월 요약은 파일 전체를 읽고 카테고리별 합계를 유지합니다. 시간은 O(N), 추가 메모리는 카테고리 수에 비례합니다. 인덱스가 없어 검색 조건으로 디스크 읽기를 건너뛰지 못합니다.
- CSV 가져오기는 4,096건씩 정렬하고 최대 32개 파일씩 병합합니다. 100,000건이면 최초 정렬 파일 25개가 생깁니다. 전체 정렬 객체를 한꺼번에 보관하는 대신 청크와 병합 상태를 유지하며, 임시 디스크 공간과 병합 읽기·쓰기가 필요합니다. 더 큰 입력은 여러 병합 단계를 거칩니다.
- 추가·수정·삭제는 원자적 교체를 위해 기존 파일을 읽고 다시 씁니다. 단건 쓰기 비용은 N에 비례하고 100,000건을 개별 추가하면 누적 비용이 커집니다. 대량 입력에는 CSV 일괄 가져오기를 사용하세요. 빈번한 갱신이나 동시 사용이 필요하면 인덱스와 트랜잭션을 제공하는 저장소가 적합합니다.

재현 명령은 다음과 같습니다. 임시 폴더의 합성 데이터만 사용하며 사용자 장부는 변경하지 않습니다.

~~~sh
python scripts/bench_scale.py -count 100000 -out docs/scale-benchmark.json
~~~

수정·삭제·가져오기는 같은 폴더의 임시 파일에 기록하고 `flush`, `fsync` 후 `os.replace`로 교체합니다. 쓰기 잠금은 동시 실행의 덮어쓰기를 막습니다. 프로세스가 비정상 종료해 `.write.lock`이 남았다면 실행 중인 작업이 없는지 확인한 뒤 해당 잠금 파일만 제거하세요. 손상된 JSONL은 오류를 표시하고 원본을 보존합니다.

### 백업과 반복 거래

~~~sh
python -m budget_app backup
python -m budget_app recurring add
python -m budget_app recurring list
python -m budget_app recurring run -month 2024-02
python -m budget_app recurring remove -id RULE_ID
~~~

백업은 `data/backups` 아래 UTC 시각이 포함된 ZIP으로 저장합니다. 복구할 때는 ZIP을 새 폴더에 풀고 `-data-dir`로 그 폴더를 지정해 확인하세요. 반복 규칙은 실행한 월에만 생성됩니다. 해당 월에 없는 날짜는 말일로 조정합니다. 같은 규칙과 월을 다시 실행하면 기존 거래를 건너뜁니다. 생성된 거래를 삭제한 후 재실행하면 다시 생성됩니다.

## 구조와 설계

| 모듈 | 책임 |
| --- | --- |
| `budget_app/cli.py` | 인자 파싱, 대화형 입력, 출력과 종료 코드 |
| `budget_app/models.py` | `Transaction`, `RecurringRule` 데이터 클래스와 입력 검증 |
| `budget_app/storage.py` | JSONL 읽기, 역방향 제너레이터, 원자적 교체, 잠금과 백업 |
| `budget_app/repositories.py` | 거래·카테고리·예산·반복 규칙 저장소 |
| `budget_app/service.py` | CRUD, 검색, 요약, CSV와 반복 규칙 업무 로직 |
| `budget_app/decorators.py` | 공통 오류 처리와 선택적 실행 시간 측정 |

`Transaction`은 타입 힌트와 데이터 클래스로 필드 계약을 표현합니다. `Filters`는 기간과 타입을 검증하고, 서비스의 `search()`는 `Iterator[Transaction]`으로 검색 결과를 전달합니다. 저장소의 `latest()`는 파일을 전부 메모리에 올리지 않고 거래를 한 건씩 전달합니다.

`handle_errors` 데코레이터는 CLI 오류를 원인과 해결 힌트로 바꾸고 종료 코드 1을 반환합니다. 인자 오류는 2, 정상 종료는 0입니다. `timed`는 `main`과 `summary`에 적용되며 환경변수 `BUDGET_APP_TIMING=1`일 때 실행 시간을 표준 오류로 출력합니다.

## 검증

~~~sh
python -m unittest discover -s tests -v
python scripts/demo.py
~~~

테스트는 임시 폴더에서 CLI, CRUD, 검색, 예산 초과, CSV 왕복과 실패 시 원본 보존, 4,200건 스트리밍, 잠금, 백업, 반복 거래를 확인합니다. `scripts/demo.py`는 실제 명령을 실행하고 [콘솔 실행 기록](docs/demo-transcript.md)을 갱신합니다. 예시 데이터는 실제 개인정보를 포함하지 않습니다.
