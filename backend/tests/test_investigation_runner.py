
from app.services import investigation_runner


class DummyProposal:
    def __init__(self, sql):
        self.sql = sql

    def model_dump(self):
        return {
            "sql": self.sql,
            "explanation": "Test SQL proposal",
            "tables_used": ["orders"],
            "assumptions": [],
        }


def make_execution(
    success=True,
    truncated=False,
    rows=None,
):
    rows = rows if rows is not None else [{"total": 10}]

    return {
        "success": success,
        "read_only": True,
        "columns": ["total"],
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
    }


def mock_sql_generation(monkeypatch, sql):
    monkeypatch.setattr(
        investigation_runner,
        "generate_sql",
        lambda **kwargs: DummyProposal(sql),
    )


def test_runner_integrates_independent_verification(monkeypatch):
    sql = "SELECT COUNT(*) AS total FROM orders"

    mock_sql_generation(monkeypatch, sql)

    monkeypatch.setattr(
        investigation_runner,
        "execute_readonly_sql",
        lambda *args, **kwargs: make_execution(),
    )

    result = investigation_runner.run_investigation_step(
        business_question="How many orders exist?",
        step_objective="Calculate the total number of orders.",
        relevant_tables=["orders"],
    )

    assert result["success"] is True
    assert result["verification"]["status"] == "passed"
    assert result["verification"]["result_status"] == "complete"
    assert "checks" in result["verification"]
    assert "limitations" in result["verification"]
    assert result["sql_proposal"]["tables_used"] == ["orders"]


def test_runner_preserves_success_with_verification_warnings(monkeypatch):
    sql = """
        SELECT SUM(total) / COUNT(*) AS average
        FROM orders
    """

    mock_sql_generation(monkeypatch, sql)

    monkeypatch.setattr(
        investigation_runner,
        "execute_readonly_sql",
        lambda *args, **kwargs: make_execution(
            rows=[{"average": 25.0}],
        ),
    )

    result = investigation_runner.run_investigation_step(
        business_question="What is the average order value?",
        step_objective="Calculate the average order value.",
        relevant_tables=["orders"],
    )

    assert result["success"] is True
    assert result["verification"]["status"] == "passed_with_warnings"
    assert (
        result["verification"]["checks"]
        ["division_denominator_risk"]["status"]
        == "warning"
    )


def test_runner_fails_when_execution_fails(monkeypatch):
    sql = "SELECT COUNT(*) AS total FROM orders"

    mock_sql_generation(monkeypatch, sql)

    monkeypatch.setattr(
        investigation_runner,
        "execute_readonly_sql",
        lambda *args, **kwargs: {
            **make_execution(success=False),
            "success": False,
        },
    )

    result = investigation_runner.run_investigation_step(
        business_question="How many orders exist?",
        step_objective="Calculate the total number of orders.",
        relevant_tables=["orders"],
    )

    assert result["success"] is False
    assert result["verification"]["status"] == "failed"
    assert (
        result["verification"]["checks"]["query_execution"]["status"]
        == "failed"
    )
