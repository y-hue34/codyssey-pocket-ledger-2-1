# 콘솔 실행 기록

임시 저장 폴더에서 실제 CLI를 실행했습니다. 예시 데이터만 사용했습니다.

~~~text
$ python -m budget_app -data-dir <temp>/data add
입력값
2024-01-15
expense
food
15000
점심
meal,work
날짜(YYYY-MM-DD): 타입(income/expense): 카테고리: 금액(양수): 메모(선택): 태그(쉼표로 구분, 없으면 엔터): [저장 완료] id=TX-CFC8FB37AE19460DA4A81812C03D6F40
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data list -limit 3
TX-CFC8FB37AE19460DA4A81812C03D6F40 | 2024-01-15 | expense | food         |        15000 | 점심 | meal,work
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data search -from 2024-01-01 -to 2024-01-31 -tag meal
TX-CFC8FB37AE19460DA4A81812C03D6F40 | 2024-01-15 | expense | food         |        15000 | 점심 | meal,work
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data budget set -month 2024-01 -amount 10000
[저장 완료] 2024-01 예산 10000원
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data summary -month 2024-01 -top 3
총 수입: 0원
총 지출: 15000원
잔액: -15000원
예산: 10000원 (사용률 150.0%)
[경고] 예산을 5000원 초과했습니다.

지출 TOP 1
1) food 15000원
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data category add -name coffee
[저장 완료] category=coffee
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data update -id TX-CFC8FB37AE19460DA4A81812C03D6F40 -category coffee -amount 12000
[수정 완료] id=TX-CFC8FB37AE19460DA4A81812C03D6F40
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data export -out <temp>\export.csv -month 2024-01
[완료] <temp>\export.csv (1 records)
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data import -from <temp>\export.csv
[완료] imported=1, skipped=0
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data delete -id TX-CFC8FB37AE19460DA4A81812C03D6F40
[삭제 완료] id=TX-CFC8FB37AE19460DA4A81812C03D6F40
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data category remove -name other
[삭제 완료] category=other
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data recurring add
입력값
31
expense
rent
50000
월세
매월 반복일(1~31): 타입(income/expense): 카테고리: 금액(양수): 메모(선택): 태그(쉼표로 구분, 없으면 엔터): [저장 완료] id=RR-EF52A7AB0CD641FF9DFE911FA97351B7
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data recurring run -month 2024-02
[완료] created=1
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data recurring run -month 2024-02
[완료] created=0
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data backup
[백업 완료] C:\Users\ysk00\AppData\Local\Packages\OpenAI.Codex_2p2nqsd0c76g0\AC\#!sandbox.{23eae1cf-4d16-4ee2-9922-b43e190c31ef}\Temp\tmp10rqelm4\data\backups\ledger-20261218-093524-ab8ff31e.zip
exit=0
~~~

~~~text
$ python -m budget_app -data-dir <temp>/data add
입력값
2024-13-40
날짜(YYYY-MM-DD): [오류] 날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).
[힌트] 예: 2024-01-15
exit=1
~~~
