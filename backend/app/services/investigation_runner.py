
import sqlglot
from sqlglot import exp

from app.services.sql_generator import generate_sql
from app.services.sql_executor import execute_readonly_sql
from app.services.verification_engine import verify_investigation


def run_investigation_step(
    business_question: str,
    step_objective: str,
    relevant_tables: list[str],
) -> dict:
    """
    Generate, validate, execute, and independently verify
    one investigation step.

    Verification checks structural integrity and result consistency.
    They do not prove business semantic correctness or causation.
    """

    # 1. Validate incoming request.
    if not isinstance(business_question, str) or not business_question.strip():
        raise ValueError("Business question is required.")

    if not isinstance(step_objective, str) or not step_objective.strip():
        raise ValueError("Investigation step objective is required.")

    if not isinstance(relevant_tables, list) or not relevant_tables:
        raise ValueError("At least one relevant table is required.")

    if not all(
        isinstance(table, str) and table.strip()
        for table in relevant_tables
    ):
        raise ValueError("Every relevant table must have a valid name.")

    normalized_tables = [
        table.strip().lower()
        for table in relevant_tables
    ]

    if len(set(normalized_tables)) != len(normalized_tables):
        raise ValueError("Duplicate table names are not permitted.")

    # 2. Generate SQL using Gemini.
    proposal = generate_sql(
        business_question=business_question,
        step_objective=step_objective,
        relevant_tables=relevant_tables,
    )

    # 3. Independently validate generated SQL structure and scope.
    try:
        statements = sqlglot.parse(proposal.sql, read="duckdb")
    except (sqlglot.errors.ParseError, TypeError, ValueError) as exc:
        raise ValueError("Generated SQL could not be parsed.") from exc

    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Generated SQL must contain exactly one statement.")

    query = statements[0]

    if not isinstance(query, (exp.Select, exp.SetOperation)):
        raise ValueError("Only read-only SELECT queries are permitted.")

    if query.find(exp.With):
        raise ValueError("Common table expressions are not permitted.")

    actual_tables = set()

    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise ValueError("Table functions are not permitted.")

        if table.catalog or table.db:
            raise ValueError("Qualified table references are not permitted.")

        if not table.name:
            raise ValueError("Invalid table reference.")

        actual_tables.add(table.name.strip().lower())

    if not actual_tables:
        raise ValueError("Generated SQL does not reference a warehouse table.")

    allowed_tables = set(normalized_tables)
    unauthorized_tables = actual_tables - allowed_tables

    if unauthorized_tables:
        raise ValueError(
            "Generated SQL references tables outside this step's scope: "
            f"{sorted(unauthorized_tables)}"
        )

    # 4. Execute SQL with independent table-scope enforcement.
    execution = execute_readonly_sql(
        proposal.sql,
        allowed_tables=relevant_tables,
    )

    # 5. Run the independent verification engine.
    verification = verify_investigation(
        sql=proposal.sql,
        execution=execution,
        allowed_tables=relevant_tables,
    )

    verification_passed = verification["status"] != "failed"

    # 6. Preserve the existing result status for frontend compatibility.
    rows = execution.get("rows", [])
    truncated = execution.get("truncated", False)

    if truncated:
        result_status = "truncated"
    elif not rows:
        result_status = "empty"
    else:
        result_status = "complete"

    # 7. Preserve existing response fields and add detailed verification.
    return {
        "success": (
            execution.get("success") is True
            and verification_passed
        ),
        "business_question": business_question,
        "step_objective": step_objective,
        "sql_proposal": {
            **proposal.model_dump(),
            "tables_used": sorted(actual_tables),
        },
        "execution": execution,
        "verification": {
            "status": verification["status"],
            "checks": verification["checks"],
            "result_status": result_status,
            "warnings": verification["findings"],
            "findings": verification["findings"],
            "limitations": verification["limitations"],
            "analysis": verification.get("analysis", {}),
        },
    }
