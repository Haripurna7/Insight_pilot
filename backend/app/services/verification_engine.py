
import math

import sqlglot
from sqlglot import exp


def _check(status: str, detail: str) -> dict:
    return {
        "status": status,
        "detail": detail,
    }


def verify_investigation(
    sql: str,
    execution: dict,
    allowed_tables: list[str] | None = None,
) -> dict:
    """
    Perform deterministic SQL structure and result-integrity checks.

    These checks do not prove business semantic correctness,
    join cardinality, or causation.
    """

    checks = {}
    findings = []
    limitations = [
        "Structural verification cannot independently prove that "
        "the SQL answers the intended business question.",
        "Join cardinality, metric definitions, and business causation "
        "require additional analytical validation.",
    ]

    # 1. Parse SQL and validate statement count.
    try:
        statements = sqlglot.parse(sql, read="duckdb")

        if len(statements) != 1 or statements[0] is None:
            return {
                "status": "failed",
                "checks": {
                    "single_statement": _check(
                        "failed",
                        "Exactly one SQL statement is required.",
                    )
                },
                "findings": [
                    "SQL must contain exactly one valid statement."
                ],
                "limitations": limitations,
            }

        query = statements[0]

        checks["sql_parses"] = _check(
            "passed",
            "SQL parsed successfully using the DuckDB dialect.",
        )
        checks["single_statement"] = _check(
            "passed",
            "Exactly one SQL statement was found.",
        )

    except (sqlglot.errors.ParseError, TypeError, ValueError):
        return {
            "status": "failed",
            "checks": {
                "sql_parses": _check(
                    "failed",
                    "SQL could not be parsed.",
                )
            },
            "findings": [
                "The verification engine could not inspect the SQL structure."
            ],
            "limitations": limitations,
        }

    # 2. Validate read-only SQL structure.
    read_only = isinstance(query, (exp.Select, exp.SetOperation))

    checks["read_only_sql_structure"] = _check(
        "passed" if read_only else "failed",
        (
            "The query has a SELECT or set-operation root."
            if read_only
            else "Only SELECT queries are permitted."
        ),
    )

    if query.find(exp.With):
        checks["no_cte"] = _check(
            "failed",
            "Common table expressions are not permitted.",
        )
    else:
        checks["no_cte"] = _check(
            "passed",
            "No common table expression was detected.",
        )

    # 3. Inspect referenced tables and authorized scope.
    actual_tables = set()

    for table in query.find_all(exp.Table):
        if isinstance(table.this, exp.Identifier) and table.name:
            actual_tables.add(table.name.strip().lower())

    checks["warehouse_tables_referenced"] = _check(
        "passed" if actual_tables else "warning",
        (
            f"Referenced tables: {sorted(actual_tables)}."
            if actual_tables
            else "No warehouse table references were detected."
        ),
    )

    if not actual_tables:
        findings.append(
            "The query does not visibly reference a warehouse table."
        )

    if allowed_tables is not None:
        allowed = {
            name.strip().lower()
            for name in allowed_tables
            if isinstance(name, str) and name.strip()
        }

        unauthorized = actual_tables - allowed

        checks["authorized_table_scope"] = _check(
            "failed" if unauthorized else "passed",
            (
                f"Unauthorized tables detected: {sorted(unauthorized)}."
                if unauthorized
                else "All referenced tables are within the supplied scope."
            ),
        )

        if unauthorized:
            findings.append(
                f"Unauthorized table references: {sorted(unauthorized)}."
            )
    else:
        checks["authorized_table_scope"] = _check(
            "not_checked",
            "No authorized table list was supplied.",
        )

    # 4. Identify analytical risk patterns.
    joins = list(query.find_all(exp.Join))
    aggregations = list(query.find_all(exp.AggFunc))
    divisions = list(query.find_all(exp.Div))

    if joins and aggregations:
        checks["join_aggregation_risk"] = _check(
            "warning",
            (
                f"Detected {len(joins)} join(s) and "
                f"{len(aggregations)} aggregate function(s). "
                "Review join cardinality and aggregation grain."
            ),
        )
        findings.append(
            "Join and aggregation patterns require review for "
            "possible row multiplication or incorrect aggregation grain."
        )
    else:
        checks["join_aggregation_risk"] = _check(
            "not_detected",
            "No combined join-and-aggregation pattern was detected.",
        )

    if divisions:
        checks["division_denominator_risk"] = _check(
            "warning",
            f"Detected {len(divisions)} division expression(s).",
        )
        findings.append(
            "Review division expressions for the intended numerator, "
            "denominator, and zero-denominator handling."
        )
    else:
        checks["division_denominator_risk"] = _check(
            "not_detected",
            "No division expressions were detected.",
        )

    # 5. Validate execution metadata.
    if not isinstance(execution, dict):
        return {
            "status": "failed",
            "checks": {
                **checks,
                "execution_metadata": _check(
                    "failed",
                    "Execution metadata is missing or invalid.",
                ),
            },
            "findings": findings + [
                "Execution metadata is missing or invalid."
            ],
            "limitations": limitations,
        }

    checks["query_execution"] = _check(
        "passed" if execution.get("success") is True else "failed",
        (
            "The executor reported successful execution."
            if execution.get("success") is True
            else "The executor did not report successful execution."
        ),
    )

    checks["read_only_execution"] = _check(
        "passed" if execution.get("read_only") is True else "failed",
        (
            "The executor confirmed read-only execution."
            if execution.get("read_only") is True
            else "Read-only execution was not confirmed."
        ),
    )

    # 6. Validate result structure.
    columns = execution.get("columns")
    rows = execution.get("rows")
    row_count = execution.get("row_count")

    structure_valid = (
        isinstance(columns, list)
        and isinstance(rows, list)
    )

    checks["result_structure"] = _check(
        "passed" if structure_valid else "failed",
        (
            "Columns and rows are valid lists."
            if structure_valid
            else "Columns or result rows are not valid lists."
        ),
    )

    if not structure_valid:
        findings.append("Execution result structure is invalid.")

        return {
            "status": "failed",
            "checks": checks,
            "findings": findings,
            "limitations": limitations,
        }

    # 7. Validate column names.
    column_names_valid = all(
        isinstance(column, str) and bool(column.strip())
        for column in columns
    )

    duplicate_columns = []

    if column_names_valid:
        normalized_columns = [
            column.strip().lower()
            for column in columns
        ]

        duplicate_columns = sorted({
            column
            for column in normalized_columns
            if normalized_columns.count(column) > 1
        })

    if not column_names_valid:
        checks["column_names_valid"] = _check(
            "failed",
            "One or more column names are invalid.",
        )
        findings.append("Invalid output column names were detected.")

    elif duplicate_columns:
        checks["column_names_valid"] = _check(
            "warning",
            f"Duplicate output column names: {duplicate_columns}.",
        )
        findings.append(
            "Duplicate output column names may cause ambiguous results."
        )

    else:
        checks["column_names_valid"] = _check(
            "passed",
            "Output column names are valid and unique.",
        )

    checks["columns_returned"] = _check(
        "passed" if columns else "warning",
        (
            f"{len(columns)} result column(s) returned."
            if columns
            else "No result column metadata was returned."
        ),
    )

    # 8. Validate row records independently of numeric values.
    invalid_rows = [
        index
        for index, row in enumerate(rows)
        if not isinstance(row, dict)
    ]

    checks["result_rows_valid"] = _check(
        "failed" if invalid_rows else "passed",
        (
            f"Invalid result row indices: {invalid_rows[:10]}."
            if invalid_rows
            else "All result rows are dictionary records."
        ),
    )

    if invalid_rows:
        findings.append("One or more result rows have an invalid structure.")

    # 9. Validate executor row count.
    row_count_valid = (
        isinstance(row_count, int)
        and not isinstance(row_count, bool)
        and row_count >= 0
    )

    row_count_matches = (
        row_count_valid
        and row_count == len(rows)
    )

    checks["result_row_count_matches"] = _check(
        "passed" if row_count_matches else "failed",
        (
            f"Executor row count ({row_count}) matches "
            f"the returned row count ({len(rows)})."
            if row_count_matches
            else "Executor row count is invalid or does not match returned rows."
        ),
    )

    if not row_count_matches:
        findings.append(
            "Executor row count does not match the returned result rows."
        )

    # 10. Check numeric values.
    invalid_numeric_values = []

    for row_index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue

        for column, value in row.items():
            if isinstance(value, float) and not math.isfinite(value):
                invalid_numeric_values.append(
                    f"row {row_index}, column {column}"
                )

    checks["numeric_values_finite"] = _check(
        "failed" if invalid_numeric_values else "passed",
        (
            f"Non-finite numeric values: {invalid_numeric_values[:10]}."
            if invalid_numeric_values
            else "No non-finite floating-point values were detected."
        ),
    )

    if invalid_numeric_values:
        findings.append("Non-finite numeric values were detected.")

    # 11. Check truncation and empty results.
    truncated = execution.get("truncated") is True

    checks["result_complete"] = _check(
        "warning" if truncated else "passed",
        (
            "The executor truncated the result set."
            if truncated
            else "The executor did not report result truncation."
        ),
    )

    if truncated:
        findings.append(
            "The result set is truncated. Avoid conclusions requiring "
            "the complete result set."
        )

    if not rows:
        checks["non_empty_result"] = _check(
            "warning",
            "The query executed without returning any rows.",
        )
        findings.append(
            "The result is empty. Review filters and investigation scope."
        )
    else:
        checks["non_empty_result"] = _check(
            "passed",
            f"{len(rows)} result row(s) were returned.",
        )

    # 12. Determine overall verification status.
    required_checks = [
        "sql_parses",
        "single_statement",
        "read_only_sql_structure",
        "no_cte",
        "query_execution",
        "read_only_execution",
        "result_structure",
        "result_rows_valid",
        "result_row_count_matches",
        "column_names_valid",
        "numeric_values_finite",
    ]

    if allowed_tables is not None:
        required_checks.append("authorized_table_scope")

    failed = any(
        checks[name]["status"] == "failed"
        for name in required_checks
    )

    warning_statuses = {"warning", "not_checked"}

    has_warnings = any(
        checks.get(name, {}).get("status") in warning_statuses
        for name in [
            "authorized_table_scope",
            "warehouse_tables_referenced",
            "join_aggregation_risk",
            "division_denominator_risk",
            "columns_returned",
            "column_names_valid",
            "result_complete",
            "non_empty_result",
        ]
    )

    if failed:
        status = "failed"
    elif has_warnings:
        status = "passed_with_warnings"
    else:
        status = "passed"

    return {
        "status": status,
        "checks": checks,
        "findings": findings,
        "limitations": limitations,
        "analysis": {
            "referenced_tables": sorted(actual_tables),
            "join_count": len(joins),
            "aggregation_count": len(aggregations),
            "division_count": len(divisions),
            "returned_rows": len(rows),
            "result_truncated": truncated,
        },
    }
