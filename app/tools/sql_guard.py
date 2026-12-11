"""receipt_query SQL 검사기. docs/vision-agent-plan.md "SQL 안전장치".

함수는 허용 목록 방식이다(ALLOWED_FUNCTION_NODES).
진짜 방어선은 DB다: 읽기 전용 role(receipts_ro), 뷰 두 개만 GRANT, set_config의 PUBLIC 실행 권한 회수,
security_barrier 뷰. 이 검사기는 그 앞에 한 겹 더 두는 장치이고, 모델에 고칠 이유를 알려 주는 역할도 한다.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_VIEWS = {"my_receipts", "my_receipt_items"}

# 허용 목록(2026-12-11): 영수증 집계에 필요한 함수만 연다. 목록에 없는 함수는 모두 막는다.
# sqlglot은 함수 이름을 자기 표준 이름으로 바꾸므로(date_trunc → TimestampTrunc) 이름이 아니라 노드 클래스로 고른다.
# sqlglot이 모르는 함수(exp.Anonymous: version(), pg_sleep(), current_setting() 등)는 언제나 막힌다.
ALLOWED_FUNCTION_NODES = {
    # 집계
    "Count", "Sum", "Avg", "Min", "Max", "GroupConcat", "PercentileCont", "PercentileDisc",
    # 창 함수
    "RowNumber", "Rank", "DenseRank",
    # 수
    "Round", "Abs", "Ceil", "Floor", "Greatest", "Least",
    # 문자열
    "Lower", "Upper", "Length", "Trim", "Concat", "Substring", "Replace", "Left", "Right",
    # NULL, 조건, 형 변환
    "Coalesce", "Nullif", "Case", "If", "Cast", "TryCast",
    # 날짜
    "CurrentDate", "CurrentTimestamp", "Extract", "TimestampTrunc", "DateTrunc", "TimeToStr", "DateFromParts",
}
# 문자열 안에 숨겨도 막는다(예: EXECUTE 'select set_config(...)' 같은 우회). 오탐보다 안전을 택한다.
FORBIDDEN_WORDS = ("set_config", "pg_settings")

WRITE_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
               exp.Command, exp.Into, exp.Set, exp.TruncateTable)


class UnsafeSQL(ValueError):
    """모델에 그대로 돌려줄 수 있는 한국어 이유를 담는다."""


def _function_name(node: exp.Func) -> str:
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def check_select(sql: str) -> str:
    """안전하면 끝의 세미콜론을 뗀 SQL을 돌려주고, 아니면 UnsafeSQL을 던진다."""
    lowered = sql.lower()
    for word in FORBIDDEN_WORDS:
        if word in lowered:
            raise UnsafeSQL(f"{word}는 쓸 수 없어요")

    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"SQL을 해석하지 못했어요: {str(e).splitlines()[0]}") from e
    if len(statements) != 1:
        raise UnsafeSQL("SQL 문장은 하나만 쓸 수 있어요")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise UnsafeSQL("SELECT 또는 WITH ... SELECT만 쓸 수 있어요")
    for node in tree.find_all(*WRITE_NODES):
        raise UnsafeSQL(f"읽기 전용이에요: {type(node).__name__.upper()}는 쓸 수 없어요")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if table.db and table.db.lower() != "public":
            raise UnsafeSQL(f"스키마를 지정할 수 없어요: {table.db}.{table.name}")
        if name not in ALLOWED_VIEWS and name not in cte_names:
            raise UnsafeSQL(f"조회할 수 있는 것은 {', '.join(sorted(ALLOWED_VIEWS))}뿐이에요: {table.name}")

    for func in tree.find_all(exp.Func):
        if isinstance(func, exp.Connector):
            continue  # sqlglot은 AND/OR도 Func로 둔다. 함수가 아니라 연산자다
        if type(func).__name__ not in ALLOWED_FUNCTION_NODES:
            raise UnsafeSQL(f"{_function_name(func)} 함수는 쓸 수 없어요. 집계(sum, count, avg 등), "
                            f"날짜(date_trunc, extract), 문자열 함수만 쓸 수 있어요")

    return sql.strip().rstrip(";").strip()
