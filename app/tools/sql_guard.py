"""receipt_query SQL 검사기. docs/vision-agent-plan.md "SQL 안전장치".

진짜 방어선은 DB다: 읽기 전용 role(receipts_ro), 뷰 두 개만 GRANT, set_config의 PUBLIC 실행 권한 회수,
security_barrier 뷰. 이 검사기는 그 앞에 한 겹 더 두는 장치이고, 모델에 고칠 이유를 알려 주는 역할도 한다.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_VIEWS = {"my_receipts", "my_receipt_items"}

# 세션 변수(app.email)를 바꾸거나 서버 설정, 파일, 다른 DB에 닿는 함수들
FORBIDDEN_FUNCTIONS = {"set_config", "pg_sleep", "dblink", "query_to_xml", "pg_read_file", "pg_ls_dir"}
FORBIDDEN_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink")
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
        name = _function_name(func)
        if name in FORBIDDEN_FUNCTIONS or name.startswith(FORBIDDEN_FUNCTION_PREFIXES):
            raise UnsafeSQL(f"{name} 함수는 쓸 수 없어요")

    return sql.strip().rstrip(";").strip()
