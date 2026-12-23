
import pytest

from app.services.sql_executor import execute_readonly_sql
import time

from app.services import sql_executor

REVIEWS = "olist_order_reviews_dataset"
ORDERS = "olist_orders_dataset"


def test_valid_column_accepted():
    result = execute_readonly_sql(
        f"SELECT review_score FROM {REVIEWS} LIMIT 3",
        allowed_tables=[REVIEWS],
    )
    assert result["success"] is True
    assert len(result["rows"]) == 3


def test_invalid_column_rejected():
    with pytest.raises(Exception):
        execute_readonly_sql(
            f"SELECT fake_column FROM {REVIEWS}",
            allowed_tables=[REVIEWS],
        )


def test_valid_aggregate_accepted():
    result = execute_readonly_sql(
        f"SELECT AVG(review_score) AS average_score FROM {REVIEWS}",
        allowed_tables=[REVIEWS],
    )
    assert result["success"] is True
    assert "average_score" in result["columns"]


def test_column_alias_accepted():
    result = execute_readonly_sql(
        f"""
        SELECT review_score AS score
        FROM {REVIEWS}
        ORDER BY score
        LIMIT 3
        """,
        allowed_tables=[REVIEWS],
    )
    assert result["success"] is True


def test_join_with_valid_columns_accepted():
    result = execute_readonly_sql(
        f"""
        SELECT r.order_id, o.customer_id
        FROM {REVIEWS} r
        JOIN {ORDERS} o ON r.order_id = o.order_id
        LIMIT 3
        """,
        allowed_tables=[REVIEWS, ORDERS],
    )
    assert result["success"] is True


def test_unauthorized_join_table_rejected():
    with pytest.raises(ValueError):
        execute_readonly_sql(
            f"""
            SELECT r.order_id
            FROM {REVIEWS} r
            JOIN {ORDERS} o ON r.order_id = o.order_id
            """,
            allowed_tables=[REVIEWS],
        )


def test_multiple_statements_rejected():
    with pytest.raises(ValueError):
        execute_readonly_sql(
            f"SELECT review_score FROM {REVIEWS}; SELECT 1",
            allowed_tables=[REVIEWS],
        )


def test_delete_rejected():
    with pytest.raises(ValueError):
        execute_readonly_sql(
            f"DELETE FROM {REVIEWS}",
            allowed_tables=[REVIEWS],
        )


def test_cte_rejected():
    with pytest.raises(ValueError):
        execute_readonly_sql(
            f"""
            WITH sample AS (
                SELECT review_score FROM {REVIEWS}
            )
            SELECT * FROM sample
            """,
            allowed_tables=[REVIEWS],
        )


def test_result_limit_enforced():
    result = execute_readonly_sql(
        f"SELECT review_score FROM {REVIEWS}",
        allowed_tables=[REVIEWS],
    )
    assert result["row_count"] <= 500
    assert result["truncated"] is True


def test_unknown_authorized_table_rejected():
    with pytest.raises(ValueError):
        execute_readonly_sql(
            f"SELECT review_score FROM {REVIEWS}",
            allowed_tables=["nonexistent_table"],
        )
def test_timeout_covers_warehouse_table_inspection(monkeypatch):
    def slow_table_inspection(con):
        time.sleep(0.05)
        return {REVIEWS}

    monkeypatch.setattr(
        sql_executor,
        "_get_allowed_tables",
        slow_table_inspection,
    )

    monkeypatch.setattr(
        sql_executor,
        "QUERY_TIMEOUT_SECONDS",
        0.01,
    )

    with pytest.raises(
        ValueError,
        match="database-operation limit",
    ):
        sql_executor.execute_readonly_sql(
            f"SELECT review_score FROM {REVIEWS}",
            allowed_tables=[REVIEWS],
        )