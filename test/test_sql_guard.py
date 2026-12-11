import pytest

from app.tools.sql_guard import UnsafeSQL, check_select


@pytest.mark.parametrize("sql", [
    "SELECT sum(total) FROM my_receipts WHERE date >= '2026-12-01'",
    "select store, count(*) from my_receipts group by store order by 2 desc;",
    "WITH m AS (SELECT date_trunc('month', date) AS mon, total FROM my_receipts) SELECT mon, sum(total) FROM m GROUP BY mon",
    "SELECT name, sum(amount) FROM my_receipt_items WHERE store ILIKE '%스타벅스%' GROUP BY name",
    "SELECT r.store, i.name FROM my_receipts r JOIN my_receipt_items i ON i.receipt_id = r.id",
    "SELECT * FROM public.my_receipts",
])
def test_allows_selects_on_views(sql):
    assert check_select(sql) == sql.strip().rstrip(";")


@pytest.mark.parametrize("sql, reason", [
    # receipt-ocr에서 실제로 재현된 우회: 같은 문장 안에서 세션 변수를 바꾼다
    ("SELECT set_config('app.email','other@x',false), (SELECT count(*) FROM my_receipts)", "set_config"),
    ("SELECT SET_CONFIG('app.email','other@x',false)", "set_config"),
    ("SELECT * FROM pg_settings", "pg_settings"),
    ("SELECT 1; SELECT 2", "하나만"),
    ("DELETE FROM my_receipts", "SELECT"),
    ("UPDATE my_receipts SET total = 0", "SELECT"),
    ("SET app.email = 'other@x'", "SELECT"),
    ("SELECT * FROM receipts", "receipts"),
    ("SELECT * FROM my_receipts r JOIN receipt_items i ON true", "receipt_items"),
    ("SELECT * FROM other.my_receipts", "스키마"),
    ("SELECT * INTO stolen FROM my_receipts", "읽기 전용"),
    ("SELECT pg_sleep(10)", "pg_sleep"),
    ("SELECT * FROM pg_catalog.pg_user", "스키마"),
    ("SELECT * FROM (SELECT * FROM receipts) x", "receipts"),
    ("WITH x AS (DELETE FROM my_receipts RETURNING *) SELECT * FROM x", "읽기 전용"),
])
def test_rejects_unsafe(sql, reason):
    with pytest.raises(UnsafeSQL, match=reason):
        check_select(sql)


@pytest.mark.parametrize("sql", [
    "SELECT date_trunc('month', date) AS m, sum(total), round(avg(total)) FROM my_receipts GROUP BY 1 ORDER BY 1",
    "SELECT extract(year FROM date), count(DISTINCT store) FROM my_receipts GROUP BY 1",
    "SELECT store, rank() OVER (ORDER BY sum(total) DESC) FROM my_receipts GROUP BY store",
    "SELECT coalesce(store, '?'), CASE WHEN total > 10000 THEN '큼' ELSE '작음' END FROM my_receipts",
    "SELECT * FROM my_receipts WHERE date >= current_date - 7",
    "SELECT * FROM my_receipts WHERE date >= date_trunc('month', current_date) AND lower(store) LIKE '%cu%'",
])
def test_allowlist_accepts_everyday_aggregations(sql):
    check_select(sql)


@pytest.mark.parametrize("sql, name", [
    ("SELECT version()", "current_version"),
    ("SELECT md5(store) FROM my_receipts", "md5"),
    ("SELECT inet_server_addr()", "inet_server_addr"),
    ("SELECT current_setting('app.email')", "current_setting"),
    ("SELECT current_user", "current_user"),
    ("SELECT * FROM generate_series(1, 100000000)", "뿐이에요"),  # FROM 자리라 뷰 검사에서 먼저 막힌다
    ("SELECT generate_series(1, 100000000)", "generate_series"),
])
def test_allowlist_rejects_everything_else(sql, name):
    with pytest.raises(UnsafeSQL, match=name):
        check_select(sql)
