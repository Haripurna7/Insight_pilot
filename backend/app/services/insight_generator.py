
import json
import logging
import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from google.genai import types
from google.genai.errors import ServerError
from pydantic import BaseModel, Field, ValidationError

from app.config import settings
from app.services.gemini_client import generate_content_with_retry


logger = logging.getLogger(__name__)

MAX_EVIDENCE_ROWS = 100
MAX_FINDINGS = 10

NUMBER_PATTERN = re.compile(
    r"(?<![\w.])-?\d+(?:\.\d+)?%?"
)


class QuantitativeClaim(BaseModel):
    evidence_id: str
    column: str
    value: float
    unit: str = Field(
        description="Unit copied from the source data, or 'unspecified'."
    )


class BusinessFinding(BaseModel):
    title: str
    observation: str
    interpretation: str
    evidence_ids: list[str]
    quantitative_claims: list[QuantitativeClaim]
    recommendation: str
    confidence: Literal["low", "medium", "high"]
    caveats: list[str]


class InsightResponse(BaseModel):
    findings: list[BusinessFinding]


def _to_decimal(value: Any) -> Decimal | None:
    """Convert a supported numeric value to Decimal safely."""

    if isinstance(value, bool):
        return None

    if not isinstance(value, (int, float, Decimal)):
        return None

    try:
        result = Decimal(str(value))

        if not result.is_finite():
            return None

        return result

    except (InvalidOperation, ValueError, TypeError):
        return None


def build_evidence_packet(investigation: dict) -> dict:
    """
    Build a deterministic evidence packet from an investigation
    runner response.
    """

    if not isinstance(investigation, dict):
        raise ValueError("Investigation result must be an object.")

    execution = investigation.get("execution")
    verification = investigation.get("verification")
    proposal = investigation.get("sql_proposal")

    if not isinstance(execution, dict):
        raise ValueError("Investigation execution data is missing.")

    if not isinstance(verification, dict):
        raise ValueError("Verification data is missing.")

    if not isinstance(proposal, dict):
        raise ValueError("SQL proposal data is missing.")

    rows = execution.get("rows")
    columns = execution.get("columns")
    row_count = execution.get("row_count")

    if not isinstance(rows, list) or not isinstance(columns, list):
        raise ValueError("Investigation result rows or columns are invalid.")

    if (
        not isinstance(row_count, int)
        or isinstance(row_count, bool)
        or row_count < 0
    ):
        raise ValueError(
            "Execution row_count must be a non-negative integer."
        )

    if row_count != len(rows):
        raise ValueError(
            "Execution row_count does not match the returned rows."
        )

    if not all(isinstance(column, str) for column in columns):
        raise ValueError("Execution columns must contain strings.")

    if len(set(columns)) != len(columns):
        raise ValueError("Duplicate result column names are not permitted.")

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                f"Invalid result record at row index {index}."
            )

        if set(row.keys()) != set(columns):
            raise ValueError(
                f"Result row {index} does not match the declared columns."
            )

    if execution.get("success") is not True:
        raise ValueError("Cannot build evidence from unsuccessful execution.")

    if execution.get("read_only") is not True:
        raise ValueError("Investigation execution must be read-only.")

    if not isinstance(execution.get("truncated"), bool):
        raise ValueError("Execution truncation metadata is invalid.")

    evidence_records = []

    for index, row in enumerate(rows[:MAX_EVIDENCE_ROWS]):
        evidence_records.append(
            {
                "evidence_id": f"E{index + 1:03d}",
                "row_index": index,
                "values": row,
            }
        )

    return {
        "business_question": investigation.get("business_question", ""),
        "step_objective": investigation.get("step_objective", ""),
        "sql": proposal.get("sql", ""),
        "sql_explanation": proposal.get("explanation", ""),
        "tables_used": proposal.get("tables_used", []),
        "sql_assumptions": proposal.get("assumptions", []),
        "execution": {
            "success": execution.get("success"),
            "row_count": row_count,
            "truncated": execution.get("truncated"),
            "max_result_rows": execution.get("max_result_rows"),
            "columns": columns,
            "execution_engine": execution.get("execution_engine"),
            "read_only": execution.get("read_only"),
        },
        "verification": verification,
        "evidence_records": evidence_records,
        "evidence_rows_omitted": max(
            0,
            len(rows) - MAX_EVIDENCE_ROWS,
        ),
    }


def _validate_quantitative_claims(
    finding: BusinessFinding,
    evidence_lookup: dict[str, dict],
) -> list[float]:
    """Validate quantitative claims against exact source cells."""

    validated_values = []

    for claim in finding.quantitative_claims:
        if claim.evidence_id not in finding.evidence_ids:
            raise ValueError(
                "A quantitative claim references evidence not attached "
                "to its finding."
            )

        record = evidence_lookup.get(claim.evidence_id)

        if record is None:
            raise ValueError(
                f"Unknown evidence ID: {claim.evidence_id}"
            )

        values = record.get("values", {})

        if claim.column not in values:
            raise ValueError(
                f"Evidence {claim.evidence_id} does not contain "
                f"column '{claim.column}'."
            )

        source_value = _to_decimal(values[claim.column])
        claimed_value = _to_decimal(claim.value)

        if source_value is None or claimed_value is None:
            raise ValueError(
                "Quantitative claims must reference finite numeric "
                "source values."
            )

        if not math.isclose(
            float(source_value),
            float(claimed_value),
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise ValueError(
                f"Unsupported numerical claim for "
                f"{claim.evidence_id}.{claim.column}."
            )

        validated_values.append(float(claimed_value))

    return validated_values


def _validate_narrative_numbers(
    finding: BusinessFinding,
    supported_values: list[float],
    evidence_packet: dict | None = None,
) -> None:
    """
    Validate numerical statements against claims and deterministic
    execution metadata.
    """

    narrative_fields = {
        "title": finding.title,
        "observation": finding.observation,
        "interpretation": finding.interpretation,
        "recommendation": finding.recommendation,
        **{
            f"caveat_{index + 1}": caveat
            for index, caveat in enumerate(finding.caveats)
        },
    }

    supported = {
        Decimal(str(value)).normalize()
        for value in supported_values
    }

    if evidence_packet:
        metadata_values = [
            evidence_packet.get("execution", {}).get("row_count"),
            len(evidence_packet.get("evidence_records", [])),
        ]

        for value in metadata_values:
            if isinstance(value, int) and not isinstance(value, bool):
                supported.add(Decimal(value).normalize())

    for field_name, text in narrative_fields.items():
        for match in NUMBER_PATTERN.findall(text):
            token = match.rstrip("%")

            try:
                number = Decimal(token).normalize()
            except InvalidOperation as exc:
                raise ValueError(
                    f"Invalid numerical statement in {field_name}: {match}"
                ) from exc

            if number not in supported:
                raise ValueError(
                    f"Unsupported numerical claim '{match}' "
                    f"in finding field '{field_name}'. "
                    "It is not represented by a validated quantitative claim, "
                    "validated evidence, or deterministic execution metadata."
                )


def validate_insights(
    response: InsightResponse,
    evidence_packet: dict,
) -> dict:
    """
    Validate evidence references and numerical claims.

    This is a structural grounding check, not proof of semantic correctness.
    """

    records = evidence_packet["evidence_records"]

    evidence_lookup = {
        record["evidence_id"]: record
        for record in records
    }

    validated_findings = []

    for finding in response.findings:
        if not finding.title.strip():
            raise ValueError("Finding title cannot be empty.")

        if not finding.observation.strip():
            raise ValueError("Finding observation cannot be empty.")

        if not finding.interpretation.strip():
            raise ValueError("Finding interpretation cannot be empty.")

        if not finding.recommendation.strip():
            raise ValueError("Finding recommendation cannot be empty.")

        if not finding.evidence_ids:
            raise ValueError(
                "Every finding must reference supporting evidence."
            )

        if len(set(finding.evidence_ids)) != len(finding.evidence_ids):
            raise ValueError(
                "Duplicate evidence references are not permitted."
            )

        for evidence_id in finding.evidence_ids:
            if evidence_id not in evidence_lookup:
                raise ValueError(
                    f"Unknown evidence reference: {evidence_id}"
                )

        supported_values = _validate_quantitative_claims(
            finding,
            evidence_lookup,
        )

        _validate_narrative_numbers(
            finding,
            supported_values,
            evidence_packet,
        )

        validated_findings.append(finding.model_dump())

    return {
        "status": "validated",
        "finding_count": len(validated_findings),
        "findings": validated_findings,
        "validation_scope": [
            "Evidence references exist.",
            "Quantitative claims match referenced source cells.",
            "Narrative numerical values match validated claims.",
        ],
        "limitations": [
            "Evidence grounding does not prove that an interpretation "
            "is semantically correct.",
            "Recommendations require business review.",
            "Observational evidence does not establish causation.",
        ],
    }


def generate_business_insights(investigation: dict) -> dict:
    """
    Generate evidence-grounded business findings.

    Unknown or failed verification states block insight generation.
    """

    if not isinstance(investigation, dict):
        raise ValueError("Investigation result must be an object.")

    verification = investigation.get("verification")
    execution = investigation.get("execution")

    if not isinstance(verification, dict):
        return {
            "status": "blocked",
            "reason": "Investigation verification data is missing.",
            "findings": [],
        }

    if verification.get("status") not in {
        "passed",
        "passed_with_warnings",
    }:
        return {
            "status": "blocked",
            "reason": (
                "Insights were not generated because investigation "
                "verification did not pass."
            ),
            "findings": [],
        }

    if not isinstance(execution, dict) or execution.get("success") is not True:
        return {
            "status": "blocked",
            "reason": (
                "Insights were not generated because query execution "
                "was unsuccessful."
            ),
            "findings": [],
        }

    if investigation.get("success") is not True:
        return {
            "status": "blocked",
            "reason": (
                "Insights were not generated because the investigation "
                "did not report successful execution."
            ),
            "findings": [],
        }

    evidence_packet = build_evidence_packet(investigation)

    if not evidence_packet["evidence_records"]:
        return {
            "status": "blocked",
            "reason": "No result records are available as evidence.",
            "findings": [],
        }

    prompt = f"""
You are the business insight interpretation component of InsightPilot.

Analyze the supplied investigation evidence and produce business findings.

BUSINESS QUESTION:
{evidence_packet["business_question"]}

INVESTIGATION OBJECTIVE:
{evidence_packet["step_objective"]}

EXECUTED SQL:
{evidence_packet["sql"]}

SQL EXPLANATION:
{evidence_packet["sql_explanation"]}

SQL ASSUMPTIONS:
{json.dumps(evidence_packet["sql_assumptions"], default=str)}

EXECUTION METADATA:
{json.dumps(evidence_packet["execution"], default=str)}

VERIFICATION:
{json.dumps(evidence_packet["verification"], default=str)}

EVIDENCE RECORDS:
{json.dumps(evidence_packet["evidence_records"], default=str)}

EVIDENCE ROWS OMITTED FROM THIS PROMPT:
{evidence_packet["evidence_rows_omitted"]}

STRICT RULES:

1. Use only the supplied evidence.
2. Never invent facts, numbers, percentages, dates, or business metrics.
3. Every finding must reference one or more supplied evidence IDs.
4. Every quantitative claim must identify its evidence ID and exact source column.
5. Copy quantitative values exactly from the referenced source cells.
6. Do not calculate new ratios, averages, percentages, or differences.
7. Do not put numerical values in narrative text unless they are also
   represented in quantitative_claims.
8. Do not infer causation from correlation or observational data.
9. Clearly distinguish observation from interpretation.
10. Recommendations must be practical and must not be presented as proven outcomes.
11. Mention relevant SQL assumptions, verification warnings, and data limitations.
12. If evidence is insufficient, return an empty findings list.
13. Do not describe missing evidence as a confirmed fact.
14. Return no more than {MAX_FINDINGS} findings.
15. Confidence must be one of: low, medium, high.
16. Do not claim external validation or independent semantic verification.

Return only the structured response.
"""

    try:
        response = generate_content_with_retry(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=InsightResponse,
                temperature=0.1,
            ),
        )

    except ServerError:
        logger.exception(
            "Gemini business insight generation service error"
        )
        raise

    except Exception as exc:
        raise RuntimeError(
            "The AI service could not generate business insights."
        ) from exc

    try:
        response_text = response.text

        if not response_text or not response_text.strip():
            raise RuntimeError(
                "The AI service returned an empty insight response."
            )

        parsed_response = InsightResponse.model_validate_json(
            response_text
        )

    except ValidationError as exc:
        raise RuntimeError(
            "The AI service returned malformed business insights."
        ) from exc

    except RuntimeError:
        raise

    except Exception as exc:
        raise RuntimeError(
            "The AI service returned an unusable business insight response."
        ) from exc

    if len(parsed_response.findings) > MAX_FINDINGS:
        raise RuntimeError(
            "The AI service returned too many business findings."
        )

    validated = validate_insights(
        parsed_response,
        evidence_packet,
    )

    warnings = verification.get("findings", [])

    has_warnings = (
        verification.get("status") == "passed_with_warnings"
        or bool(warnings)
        or evidence_packet["execution"]["truncated"]
        or evidence_packet["evidence_rows_omitted"] > 0
    )

    if not parsed_response.findings:
        validated["status"] = "no_findings"
    else:
        validated["status"] = (
            "generated_with_warnings"
            if has_warnings
            else "generated"
        )

    validated["evidence_rows_omitted"] = (
        evidence_packet["evidence_rows_omitted"]
    )

    if warnings:
        validated["verification_warnings"] = warnings

    return validated
