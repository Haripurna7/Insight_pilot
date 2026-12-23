
import math
import threading
import uuid
from datetime import date, datetime, time
from decimal import Decimal

import duckdb
import sqlglot
from sqlglot import exp

from app.config import settings


MAX_RESULT_ROWS = 500
MAX_SQL_LENGTH = 20_000
QUERY_TIMEOUT_SECONDS = 30

ALLOWED_FUNCTIONS = {
    "CAST",
    "COUNT",
    "COUNT_IF",
    "SUM",
    "AVG",
    "MIN",
    "MAX",
    "ROUND",
    "ABS",
    "CEIL",
    "CEILING",
    "FLOOR",
    "GREATEST",
    "LEAST",
    "COALESCE",
    "NULLIF",
    "LOWER",
    "UPPER",
    "TRIM",
    "LTRIM",
    "RTRIM",
    "LENGTH",
    "CHAR_LENGTH",
    "SUBSTR",
    "SUBSTRING",
    "CONCAT",
    "CONCAT_WS",
    "REPLACE",
    "DATE_DIFF",
    "DATEDIFF",
    "DATE_TRUNC",
    "DATE_PART",
    "STRFTIME",
    "STRPTIME",
    "YEAR",
    "MONTH",
    "DAY",
    "MEDIAN",
    "QUANTILE_CONT",
    "QUANTILE_DISC",
    "STDDEV",
    "STDDEV_SAMP",
    "STDDEV_POP",
    "VARIANCE",
    "VAR_SAMP",
    "VAR_POP",
}

DUCKDB_SECURITY_CONFIG = {
    "enable_external_access": "false",
    "autoinstall_known_extensions": "false",
    "autoload_known_extensions": "false",
    "memory_limit": "1GB",
    "threads": "2",
    "max_temp_directory_size": "512MB",
}


def _json_safe(value):
    """Convert DuckDB values into JSON-compatible Python values."""

    if value is None:
        return None

    if isinstance(value, (datetime, date, time)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, uuid.UUID):
        return str(value)

    if isinstance(value, float) and not math.isfinite(value):
        return None

    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")

    if isinstance(value, dict):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]

    if hasattr(value, "item"):
        return _json_safe(value.item())

    if isinstance(value, (str, int, float, bool)):
        return value

    return str(value)


def _validate_sql(sql: str):
    """Validate one restricted analytical SELECT statement."""

    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("SQL query cannot be empty.")

    if len(sql) > MAX_SQL_LENGTH:
        raise ValueError(
            f"SQL query exceeds the {MAX_SQL_LENGTH} character limit."
        )

    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise ValueError("Invalid SQL syntax.") from exc

    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Only one SQL statement is permitted.")

    query = statements[0]

    if not isinstance(query, (exp.Select, exp.SetOperation)):
        raise ValueError(
            "Only SELECT queries and SELECT-based set operations are permitted."
        )

    if query.find(exp.With):
        raise ValueError(
            "Common table expressions (WITH clauses) are not currently permitted."
        )

    for table in query.find_all(exp.Table):

        if not isinstance(table.this, exp.Identifier):
            raise ValueError(
                "Table functions and external data sources are not permitted."
            )

        if table.catalog or table.db:
            raise ValueError(
                "Qualified or cross-database table references are not permitted."
            )

        if not table.name:
            raise ValueError("Invalid table reference.")

        if table.args.get("sample"):
            raise ValueError("TABLESAMPLE is not permitted.")

    structural_expression_types = {
        "AND",
        "OR",
        "NOT",
        "CASE",
        "IF",
    }

    for function in query.find_all(exp.Func):

        if type(function).__name__.upper() in structural_expression_types:
            continue

        if isinstance(function, exp.Anonymous):
            function_name = function.name.upper()
        else:
            function_name = function.sql_name().upper()

        if function_name not in ALLOWED_FUNCTIONS:
            raise ValueError(
                f"SQL function '{function_name}' is not permitted."
            )

    if query.find(exp.Into):
        raise ValueError("SELECT INTO operations are not permitted.")

    return query


def _get_allowed_tables(con):
    """Return physical base tables from the main DuckDB schema."""

    rows = con.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'main'
          AND table_type = 'BASE TABLE'
        """
    ).fetchall()

    return {row[0].lower() for row in rows}


def execute_readonly_sql(
    sql: str,
    allowed_tables: list[str] | None = None,
) -> dict:
    """
    Execute one restricted analytical query against the InsightPilot
    DuckDB warehouse.

    When allowed_tables is supplied, every referenced table must
    belong to that investigation's authorized table scope.

    When allowed_tables is None, any existing main-schema base table
    can be queried, subject to the other SQL restrictions.

    The timeout covers DuckDB table inspection, EXPLAIN, query
    execution, and result fetching. SQL parsing and connection
    initialization occur before the timeout begins.
    """

    # 1. Validate SQL structure before opening the connection.
    query = _validate_sql(sql)

    con = duckdb.connect(
        database=str(settings.warehouse_path),
        read_only=True,
        config=DUCKDB_SECURITY_CONFIG,
    )

    timer = None
    timer_started = False
    timeout_triggered = threading.Event()

    def interrupt_query():
        timeout_triggered.set()

        try:
            con.interrupt()
        except Exception:
            pass

    def raise_if_timed_out():
        if timeout_triggered.is_set():
            raise ValueError(
                f"Query exceeded the {QUERY_TIMEOUT_SECONDS}-second "
                "database-operation limit."
            )

    try:
        # 2. Start the deadline before any DuckDB operations.
        timer = threading.Timer(
            QUERY_TIMEOUT_SECONDS,
            interrupt_query,
        )
        timer.daemon = True
        timer.start()
        timer_started = True

        # 3. Retrieve actual warehouse tables.
        existing_tables = _get_allowed_tables(con)
        raise_if_timed_out()

        # 4. Determine the authorized table scope.
        if allowed_tables is None:
            authorized_tables = existing_tables
        else:
            if not isinstance(allowed_tables, list):
                raise ValueError(
                    "Allowed tables must be provided as a list."
                )

            if not all(
                isinstance(table, str) and table.strip()
                for table in allowed_tables
            ):
                raise ValueError(
                    "Every authorized table must have a valid name."
                )

            authorized_tables = {
                table.strip().lower()
                for table in allowed_tables
            }

            if len(authorized_tables) != len(allowed_tables):
                raise ValueError(
                    "Duplicate authorized table names are not permitted."
                )

        # 5. Validate the authorized table scope.
        unknown_authorized_tables = (
            authorized_tables - existing_tables
        )

        if unknown_authorized_tables:
            raise ValueError(
                "Investigation scope contains unknown warehouse tables: "
                f"{sorted(unknown_authorized_tables)}"
            )

        # 6. Independently validate SQL table references.
        actual_tables = {
            table.name.lower()
            for table in query.find_all(exp.Table)
        }

        if not actual_tables:
            raise ValueError(
                "SQL must reference at least one warehouse table."
            )

        unauthorized_tables = actual_tables - authorized_tables

        if unauthorized_tables:
            raise ValueError(
                "SQL references tables outside the authorized scope: "
                f"{sorted(unauthorized_tables)}"
            )

        # 7. Prepare SQL for validation and execution.
        clean_sql = sql.strip().rstrip(";")

        # 8. Validate columns, aliases, joins and query bindings.
        try:
            con.execute("EXPLAIN " + clean_sql)
            raise_if_timed_out()

        except duckdb.Error as exc:
            if timeout_triggered.is_set():
                raise ValueError(
                    f"Query exceeded the {QUERY_TIMEOUT_SECONDS}-second "
                    "database-operation limit."
                ) from exc

            if isinstance(exc, duckdb.BinderException):
                raise ValueError(
                    "SQL contains an invalid or ambiguous column reference."
                ) from exc

            raise

        # 9. Wrap the query to enforce the result-row limit.
        result_sql = (
            f"SELECT * FROM ({clean_sql}) AS insightpilot_result "
            f"LIMIT {MAX_RESULT_ROWS + 1}"
        )

        # 10. Execute the analytical query.
        try:
            cursor = con.execute(result_sql)
            raise_if_timed_out()

            columns = [
                item[0]
                for item in cursor.description
            ]

            records = cursor.fetchmany(MAX_RESULT_ROWS + 1)
            raise_if_timed_out()

        except duckdb.Error as exc:
            if timeout_triggered.is_set():
                raise ValueError(
                    f"Query exceeded the {QUERY_TIMEOUT_SECONDS}-second "
                    "database-operation limit."
                ) from exc

            raise

        # 11. Detect result truncation.
        truncated = len(records) > MAX_RESULT_ROWS
        records = records[:MAX_RESULT_ROWS]

        # 12. Convert results into JSON-safe dictionaries.
        rows = [
            {
                column: _json_safe(value)
                for column, value in zip(columns, record)
            }
            for record in records
        ]

        return {
            "success": True,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
            "max_result_rows": MAX_RESULT_ROWS,
            "execution_engine": "DuckDB",
            "read_only": True,
            "authorized_tables": sorted(authorized_tables),
        }

    except duckdb.Error as exc:

        if timeout_triggered.is_set():
            raise ValueError(
                f"Query exceeded the {QUERY_TIMEOUT_SECONDS}-second "
                "database-operation limit."
            ) from exc

        raise

    finally:

        if timer is not None:
            timer.cancel()

            # Wait for an already-running interrupt callback to finish
            # before closing the connection it may be using.
            if timer_started:
                timer.join()

        con.close()
