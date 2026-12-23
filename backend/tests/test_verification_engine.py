
import pytest

from app.services.verification_engine import verify_investigation


def make_execution(
    rows=None,
    columns=None,
    row_count=None,
    truncated=False,
):
    rows = rows if rows is not None else [{"total": 10}]
    columns = columns if columns is not None else ["total"]

    return {
        "success": True,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows) if row_count is None else row_count,
        "truncated": truncated,
        "read_only": True,
    }


def test_valid_simple_select_passes():
    result = verify_investigation(
        sql="SELECT COUNT(*) AS total FROM orders",
        execution=make_execution(),
        allowed_tables=["orders"],
    )

    assert result["status"] == "passed"
    assert result["checks"]["sql_parses"]["status"] == "passed"
    assert result["checks"]["authorized_table_scope"]["status"] == "passed"


def test_unauthorized_table_is_detected():
    result = verify_investigation(
        sql="SELECT * FROM customers",
        execution=make_execution(),
        allowed_tables=["orders"],
    )

    assert result["checks"]["authorized_table_scope"]["status"] == "failed"
    assert result["status"] == "failed"


def test_multiple_statements_are_rejected():
    result = verify_investigation(
        sql="SELECT * FROM orders; SELECT * FROM customers",
        execution=make_execution(),
    )

    assert result["status"] == "failed"
    assert result["checks"]["single_statement"]["status"] == "failed"


def test_join_and_aggregation_risk_is_detected():
    result = verify_investigation(
        sql="""
            SELECT o.customer_id, COUNT(*)
            FROM orders o
            JOIN reviews r ON o.order_id = r.order_id
            GROUP BY o.customer_id
        """,
        execution=make_execution(),
    )

    assert result["checks"]["join_aggregation_risk"]["status"] == "warning"


def test_division_risk_is_detected():
    result = verify_investigation(
        sql="""
            SELECT
                SUM(low_orders) * 100.0 / COUNT(*) AS percentage
            FROM order_summary
        """,
        execution=make_execution(
            rows=[{"percentage": 25.0}],
            columns=["percentage"],
        ),
    )

    assert result["checks"]["division_denominator_risk"]["status"] == "warning"


def test_duplicate_output_columns_are_detected():
    result = verify_investigation(
        sql="SELECT 1 AS score, 2 AS score",
        execution=make_execution(
            rows=[{"score": 1}],
            columns=["score", "score"],
        ),
    )

    assert result["checks"]["column_names_valid"]["status"] == "warning"


def test_row_count_mismatch_fails():
    result = verify_investigation(
        sql="SELECT * FROM orders",
        execution=make_execution(
            rows=[{"id": 1}],
            row_count=5,
        ),
    )

    assert result["checks"]["result_row_count_matches"]["status"] == "failed"
    assert result["status"] == "failed"


def test_truncated_results_generate_warning():
    result = verify_investigation(
        sql="SELECT * FROM orders",
        execution=make_execution(truncated=True),
    )

    assert result["checks"]["result_complete"]["status"] == "warning"
    assert result["status"] == "passed_with_warnings"


def test_empty_results_generate_warning():
    result = verify_investigation(
        sql="SELECT * FROM orders WHERE order_id = 'missing'",
        execution=make_execution(
            rows=[],
            columns=["order_id"],
        ),
    )

    assert result["checks"]["non_empty_result"]["status"] == "warning"
    assert result["status"] == "passed_with_warnings"


def test_non_finite_numeric_values_are_detected():
    result = verify_investigation(
        sql="SELECT 1 AS score",
        execution=make_execution(
            rows=[{"score": float("inf")}],
            columns=["score"],
        ),
    )

    assert result["checks"]["numeric_values_finite"]["status"] == "failed"
    assert result["status"] == "failed"


def test_read_only_execution_must_be_confirmed():
    execution = make_execution()
    execution["read_only"] = False

    result = verify_investigation(
        sql="SELECT * FROM orders",
        execution=execution,
    )

    assert result["checks"]["read_only_execution"]["status"] == "failed"
    assert result["status"] == "failed"


def test_missing_authorized_table_list_is_not_claimed_as_verified():
    result = verify_investigation(
        sql="SELECT * FROM orders",
        execution=make_execution(),
    )

    assert result["checks"]["authorized_table_scope"]["status"] == "not_checked"
