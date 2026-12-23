import logging
import sqlglot
from pydantic import BaseModel, Field, ValidationError
from google.genai import types
from google.genai.errors import ServerError
from sqlglot import exp
from app.config import settings
from app.services.gemini_client import generate_content_with_retry
from app.services.planner import get_warehouse_schema
logger = logging.getLogger(__name__)

class SQLGenerationError(RuntimeError):
    """Raised when an AI-generated SQL proposal cannot be produced or validated."""


class SQLProposal(BaseModel):
    sql: str = Field(description="A single read-only analytical SQL query.")
    explanation: str = Field(description="What the query investigates.")
    tables_used: list[str] = Field(description="Warehouse tables referenced.")
    assumptions: list[str] = Field(description="Assumptions made by the query.")


def generate_sql(
    business_question: str,
    step_objective: str,
    relevant_tables: list[str],
) -> SQLProposal:
    """Generate and validate one analytical SQL proposal."""

    # 1. Validate input types and values.
    if (
        not isinstance(business_question, str)
        or not business_question.strip()
    ):
        raise ValueError("Business question is required.")

    if (
        not isinstance(step_objective, str)
        or not step_objective.strip()
    ):
        raise ValueError("Investigation step objective is required.")

    if not isinstance(relevant_tables, list) or not relevant_tables:
        raise ValueError("At least one relevant warehouse table is required.")

    if not all(
        isinstance(name, str) and name.strip()
        for name in relevant_tables
    ):
        raise ValueError("Every relevant table must have a valid name.")

    normalized_tables = [
        name.strip().lower()
        for name in relevant_tables
    ]

    if len(set(normalized_tables)) != len(normalized_tables):
        raise ValueError("Duplicate relevant table names are not permitted.")

    # 2. Retrieve the actual warehouse schema.
    schema = get_warehouse_schema()

    if not schema:
        raise RuntimeError("Warehouse schema is unavailable.")

    schema_lookup = {
        name.lower(): name
        for name in schema
    }

    requested_names = set(normalized_tables)

    unknown_tables = requested_names - set(schema_lookup)

    if unknown_tables:
        raise ValueError(
            f"Unknown requested tables: {sorted(unknown_tables)}"
        )

    selected_schema = {
        schema_lookup[name]: schema[schema_lookup[name]]
        for name in requested_names
    }

    # 3. Prepare the constrained generation prompt.
    prompt = f"""
You are the SQL generation component of InsightPilot.

Generate ONE analytical SQL query for the investigation step.

BUSINESS QUESTION:
{business_question}

INVESTIGATION OBJECTIVE:
{step_objective}

ALLOWED TABLES AND COLUMNS:
{selected_schema}

STRICT RULES:

1. Generate exactly one DuckDB-compatible SQL query.
2. Only generate read-only SELECT queries.
3. Use only the supplied tables and columns.
4. Never invent column names.
5. Never use INSERT, UPDATE, DELETE, DROP, ALTER, CREATE,
   ATTACH, DETACH, COPY, INSTALL or LOAD.
6. Never access external files, URLs, databases or extensions.
7. Never use external table-reading functions.
8. Use explicit JOIN conditions.
9. Avoid duplicate counting when joining one-to-many tables.
10. Use clear aliases for calculated metrics.
11. Handle NULL values appropriately.
12. Do not claim that the query has been executed.
13. Do not invent numerical results.
14. Do not use CTEs or WITH clauses.
15. If the available schema cannot answer the objective,
    explain the limitation in assumptions.

Return only the structured response.
"""

    # 4. Request a structured proposal from Gemini.
    try:
        response = generate_content_with_retry(
    model=settings.gemini_model,
    contents=prompt,
    config=types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=SQLProposal,
        temperature=0.1,
    	   ),
	)

    except ServerError:
    	logger.exception("Gemini SQL generation service error")
    	raise

    except Exception as exc:
        raise SQLGenerationError(
            "The AI service could not generate an SQL proposal."
        ) from exc

    # 5. Validate the returned structured response.
    try:
        response_text = response.text

        if not response_text or not response_text.strip():
            raise SQLGenerationError(
                "The AI service returned an empty SQL proposal."
            )

        proposal = SQLProposal.model_validate_json(response_text)

    except SQLGenerationError:
        raise

    except ValidationError as exc:
        raise SQLGenerationError(
            "The AI service returned a malformed SQL proposal."
        ) from exc

    except Exception as exc:
        raise SQLGenerationError(
            "The AI service returned an unusable SQL response."
        ) from exc

    # 6. Validate required proposal content.
    if not proposal.sql.strip():
        raise SQLGenerationError(
            "The generated SQL proposal contains an empty query."
        )

    if not proposal.explanation.strip():
        raise SQLGenerationError(
            "The generated SQL proposal has no explanation."
        )

    # 7. Parse the generated SQL.
    try:
        statements = sqlglot.parse(proposal.sql, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise ValueError("Generated SQL has invalid syntax.") from exc

    if len(statements) != 1 or statements[0] is None:
        raise ValueError(
            "Generated SQL must contain exactly one statement."
        )

    query = statements[0]

    if not isinstance(query, (exp.Select, exp.SetOperation)):
        raise ValueError(
            "Generated SQL must be a read-only SELECT query."
        )

    # 8. Enforce structural and table-reference restrictions.
    if query.find(exp.With):
        raise ValueError(
            "Generated SQL must not contain CTEs."
        )

    actual_tables = set()

    for table in query.find_all(exp.Table):

        if not isinstance(table.this, exp.Identifier):
            raise ValueError(
                "Generated SQL cannot use table functions."
            )

        if table.catalog or table.db:
            raise ValueError(
                "Qualified or cross-database table references are not permitted."
            )

        table_name = table.name.strip().lower()

        if not table_name:
            raise ValueError(
                "Generated SQL contains an invalid table reference."
            )

        actual_tables.add(table_name)

    if not actual_tables:
        raise ValueError(
            "Generated SQL must reference at least one warehouse table."
        )

    unauthorized_tables = actual_tables - requested_names

    if unauthorized_tables:
        raise ValueError(
            "Generated SQL references tables outside the investigation scope: "
            f"{sorted(unauthorized_tables)}"
        )

    # 9. Replace Gemini's declared table list with actual SQL references.
    proposal.tables_used = sorted(
        schema_lookup[name]
        for name in actual_tables
    )

    return proposal
