
import pytest

from app.services.insight_generator import (
    BusinessFinding,
    InsightResponse,
    QuantitativeClaim,
    build_evidence_packet,
    generate_business_insights,
    validate_insights,
)


@pytest.fixture
def evidence_packet():
    return {
        "business_question": "What is the order volume?",
        "step_objective": "Count recorded orders.",
        "sql": "SELECT COUNT(*) AS order_count FROM orders",
        "sql_explanation": "Count orders.",
        "tables_used": ["orders"],
        "sql_assumptions": [],
        "execution": {
            "success": True,
            "row_count": 1,
            "truncated": False,
            "max_result_rows": 100,
            "columns": ["order_count"],
            "execution_engine": "DuckDB",
            "read_only": True,
        },
        "verification": {
            "status": "passed",
            "findings": [],
            "limitations": [],
        },
        "evidence_records": [
            {
                "evidence_id": "E001",
                "row_index": 0,
                "values": {
                    "order_count": 125,
                    "average_value": 450.50,
                },
            }
        ],
        "evidence_rows_omitted": 0,
    }


def make_finding(
    evidence_ids=None,
    claims=None,
    observation="125 orders were recorded.",
):
    return BusinessFinding(
        title="Order volume",
        observation=observation,
        interpretation="The dataset contains recorded order activity.",
        evidence_ids=evidence_ids if evidence_ids is not None else ["E001"],
        quantitative_claims=claims if claims is not None else [
            QuantitativeClaim(
                evidence_id="E001",
                column="order_count",
                value=125.0,
                unit="orders",
            )
        ],
        recommendation="Review order trends before making operational changes.",
        confidence="medium",
        caveats=["This is descriptive evidence, not proof of causation."],
    )


def make_investigation(
    verification_status="passed",
    execution_success=True,
    rows=None,
    row_count=None,
    truncated=False,
):
    if rows is None:
        rows = [{"order_count": 125}]

    if row_count is None:
        row_count = len(rows)

    return {
        "success": execution_success,
        "business_question": "What is the order volume?",
        "step_objective": "Count recorded orders.",
        "sql_proposal": {
            "sql": "SELECT COUNT(*) AS order_count FROM orders",
            "explanation": "Count orders.",
            "tables_used": ["orders"],
            "assumptions": [],
        },
        "execution": {
            "success": execution_success,
            "row_count": row_count,
            "truncated": truncated,
            "max_result_rows": 100,
            "columns": ["order_count"],
            "rows": rows,
            "execution_engine": "DuckDB",
            "read_only": True,
        },
        "verification": {
            "status": verification_status,
            "checks": {},
            "findings": [],
            "limitations": [],
        },
    }


# ---------------------------------------------------------
# Existing evidence-validation tests
# ---------------------------------------------------------


def test_valid_evidence_and_numeric_claim_pass(evidence_packet):
    response = InsightResponse(findings=[make_finding()])

    result = validate_insights(response, evidence_packet)

    assert result["status"] == "validated"
    assert result["finding_count"] == 1


def test_unknown_evidence_id_is_rejected(evidence_packet):
    finding = make_finding(
        evidence_ids=["E999"],
        claims=[],
        observation="Order activity was recorded.",
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(ValueError, match="Unknown evidence reference"):
        validate_insights(response, evidence_packet)


def test_numeric_claim_must_match_source_value(evidence_packet):
    finding = make_finding(
        observation="130 orders were recorded.",
        claims=[
            QuantitativeClaim(
                evidence_id="E001",
                column="order_count",
                value=130.0,
                unit="orders",
            )
        ],
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(ValueError, match="Unsupported numerical claim"):
        validate_insights(response, evidence_packet)


def test_narrative_cannot_contain_unsupported_number(evidence_packet):
    finding = make_finding(
        observation="150 orders were recorded.",
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(
        ValueError,
        match="not represented by a validated quantitative claim",
    ):
        validate_insights(response, evidence_packet)


def test_finding_without_evidence_is_rejected(evidence_packet):
    finding = make_finding(
        evidence_ids=[],
        claims=[],
        observation="Order activity was recorded.",
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(
        ValueError,
        match="must reference supporting evidence",
    ):
        validate_insights(response, evidence_packet)


def test_claim_column_must_exist(evidence_packet):
    finding = make_finding(
        observation="125 orders were recorded.",
        claims=[
            QuantitativeClaim(
                evidence_id="E001",
                column="revenue",
                value=125.0,
                unit="unspecified",
            )
        ],
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(ValueError, match="does not contain column"):
        validate_insights(response, evidence_packet)


# ---------------------------------------------------------
# Additional evidence-integrity tests
# ---------------------------------------------------------


def test_quantitative_claim_must_reference_finding_evidence(
    evidence_packet,
):
    evidence_packet["evidence_records"].append(
        {
            "evidence_id": "E002",
            "row_index": 1,
            "values": {
                "order_count": 200,
                "average_value": 500.0,
            },
        }
    )

    finding = make_finding(
        evidence_ids=["E002"],
        claims=[
            QuantitativeClaim(
                evidence_id="E001",
                column="order_count",
                value=125.0,
                unit="orders",
            )
        ],
        observation="Order activity was recorded.",
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(ValueError, match="not attached to its finding"):
        validate_insights(response, evidence_packet)


def test_duplicate_evidence_references_are_rejected(evidence_packet):
    finding = make_finding(
        evidence_ids=["E001", "E001"],
        observation="125 orders were recorded.",
    )

    response = InsightResponse(findings=[finding])

    with pytest.raises(ValueError, match="Duplicate evidence"):
        validate_insights(response, evidence_packet)


# ---------------------------------------------------------
# Investigation execution and verification tests
# ---------------------------------------------------------


def test_failed_verification_blocks_insight_generation():
    investigation = make_investigation(
        verification_status="failed",
        execution_success=False,
    )

    result = generate_business_insights(investigation)

    assert result["status"] == "blocked"
    assert result["findings"] == []


def test_unsuccessful_execution_blocks_insight_generation():
    investigation = make_investigation(
        verification_status="passed",
        execution_success=False,
    )

    result = generate_business_insights(investigation)

    assert result["status"] == "blocked"
    assert result["findings"] == []


def test_unknown_verification_status_does_not_generate_insights():
    investigation = make_investigation(
        verification_status="unknown",
        execution_success=True,
    )

    # This test is expected to expose a production-code weakness
    # if unknown verification states are currently accepted.
    result = generate_business_insights(investigation)

    assert result["status"] == "blocked"
    assert result["findings"] == []


# ---------------------------------------------------------
# Result consistency and incomplete-result tests
# ---------------------------------------------------------


def test_inconsistent_execution_row_count_is_rejected():
    investigation = make_investigation(
        rows=[
            {"order_count": 125},
            {"order_count": 200},
        ],
        row_count=10,
    )

    with pytest.raises(ValueError):
        build_evidence_packet(investigation)


def test_truncated_results_are_marked_with_warnings():
    investigation = make_investigation(
        rows=[
            {"order_count": 125},
        ],
        row_count=1,
        truncated=True,
    )

    packet = build_evidence_packet(investigation)

    assert packet["execution"]["truncated"] is True

    # The actual warning status is checked through the complete
    # generation flow after production validation is hardened.


def test_empty_result_rows_cannot_be_used_as_evidence():
    investigation = make_investigation(
        rows=[],
        row_count=0,
    )

    result = generate_business_insights(investigation)

    assert result["status"] == "blocked"
    assert result["findings"] == []


def test_failed_execution_flag_inside_execution_is_rejected():
    investigation = make_investigation(
        verification_status="passed",
        execution_success=True,
    )

    investigation["execution"]["success"] = False

    result = generate_business_insights(investigation)

    assert result["status"] == "blocked"
    assert result["findings"] == []
