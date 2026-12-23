
from pydantic import BaseModel, Field
from typing import Any


class HealthResponse(BaseModel):
    status: str
    app: str
    warehouse: str


class DatasetInfo(BaseModel):
    name: str
    rows: int
    columns: list[str]


class OverviewResponse(BaseModel):
    tables: list[DatasetInfo]
    total_rows: int


class SQLQueryRequest(BaseModel):
    sql: str = Field(
        min_length=1,
        max_length=20000,
        description="A read-only SQL SELECT query against the InsightPilot warehouse."
    )


class InvestigationPlanRequest(BaseModel):
    question: str = Field(
        min_length=10,
        max_length=2000,
        description="The business question to investigate."
    )


class InvestigationMetric(BaseModel):
    name: str
    description: str
    calculation: str
    relevant_tables: list[str]


class InvestigationStep(BaseModel):
    step_number: int
    objective: str
    analysis_type: str
    relevant_tables: list[str]
    expected_output: str


class InvestigationPlan(BaseModel):
    business_question: str
    objective: str
    business_context: str

    relevant_datasets: list[str]
    metrics: list[InvestigationMetric]
    investigation_steps: list[InvestigationStep]

    assumptions: list[str]
    limitations: list[str]
    additional_data_required: list[str]

    confidence: str
    confidence_reason: str


class InvestigationStepRunRequest(BaseModel):
    business_question: str = Field(
        min_length=10,
        max_length=2000,
    )

    step_objective: str = Field(
        min_length=10,
        max_length=2000,
    )

    relevant_tables: list[str] = Field(
        min_length=1,
        max_length=20,
    )
