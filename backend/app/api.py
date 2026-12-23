
import logging
from pathlib import Path
import shutil
import uuid

import duckdb
import pandas as pd
from fastapi import APIRouter, UploadFile, File, HTTPException
from google.genai.errors import ServerError

from app.config import settings
from app.db import get_connection
from app.schemas import (
    InvestigationStepRunRequest,
    SQLQueryRequest,
    InvestigationPlanRequest,
)
from app.services.investigation_runner import run_investigation_step
from app.services.insight_generator import generate_business_insights
from app.services.ingestion import load_olist, safe_identifier
from app.services.profiling import list_tables, profile_table
from app.services.analytics import (
    overview,
    delivery_performance,
    review_drivers,
    seller_performance,
    category_performance,
)
from app.services.sql_generator import SQLGenerationError
from app.services.sql_executor import execute_readonly_sql
from app.services.planner import create_investigation_plan

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "warehouse": str(settings.warehouse_path),
    }


@router.get("/datasets")
def datasets():
    return list_tables()


@router.post("/datasets/olist/load")
def olist_load():
    try:
        return {
            "loaded": load_olist(),
            "source": "Olist Brazilian E-Commerce Public Dataset",
        }
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.post("/datasets/upload")
async def upload_dataset(file: UploadFile = File(...)):
    if not file.filename or Path(file.filename).suffix.lower() not in {".csv"}:
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are supported in this initial release.",
        )

    settings.raw_path.mkdir(parents=True, exist_ok=True)

    target = settings.raw_path / (
        f"{uuid.uuid4().hex}_{Path(file.filename).name}"
    )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    size = 0

    try:
        with target.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)

                if size > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds upload limit.",
                    )

                out.write(chunk)

        table = safe_identifier(Path(file.filename).stem)
        path_sql = str(target.resolve()).replace("'", "''")

        con = get_connection()

        try:
            con.execute(
                f"""
                CREATE OR REPLACE TABLE {table}
                AS SELECT *
                FROM read_csv_auto(
                    '{path_sql}',
                    header=true,
                    sample_size=-1
                )
                """
            )

            rows = int(
                con.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
            )

            columns = [
                row[0]
                for row in con.execute(
                    f"DESCRIBE {table}"
                ).fetchall()
            ]

        finally:
            con.close()

        return {
            "name": table,
            "rows": rows,
            "columns": columns,
            "stored_file": target.name,
        }

    except HTTPException:
        target.unlink(missing_ok=True)
        raise

    except Exception:
        logger.exception("CSV dataset ingestion failed")
        target.unlink(missing_ok=True)

        raise HTTPException(
            status_code=400,
            detail="Could not ingest CSV. Check the backend logs for details.",
        )


@router.get("/datasets/{table}/profile")
def dataset_profile(table: str):
    try:
        return profile_table(table)

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Dataset table not found.",
        ) from exc


@router.get("/analytics/overview")
def analytics_overview():
    return overview()


@router.get("/analytics/delivery-performance")
def analytics_delivery():
    return delivery_performance()


@router.get("/analytics/review-drivers")
def analytics_reviews():
    return review_drivers()


@router.post("/investigations/sql")
def run_sql_investigation(request: SQLQueryRequest):
    try:
        return execute_readonly_sql(request.sql)

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except duckdb.Error as exc:
        logger.exception("SQL investigation execution failed")

        raise HTTPException(
            status_code=400,
            detail=(
                "DuckDB rejected the SQL query. "
                "Check the backend logs for diagnostic details."
            ),
        ) from exc


@router.post("/investigations/plan")
def create_plan(request: InvestigationPlanRequest):
    try:
        plan = create_investigation_plan(request.question)

        return {
            "success": True,
            "plan": plan.model_dump(),
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except ServerError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "The AI service is temporarily unavailable. "
                "Please retry the investigation in a few moments."
            ),
        ) from exc

    except RuntimeError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                "The AI investigation planner could not complete the request."
            ),
        ) from exc


@router.post("/investigations/run-step")
def run_investigation_step_api(
    request: InvestigationStepRunRequest,
):
    try:
        result = run_investigation_step(
            business_question=request.business_question,
            step_objective=request.step_objective,
            relevant_tables=request.relevant_tables,
        )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except ServerError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "The AI service is temporarily unavailable. "
                "Please retry the investigation in a few moments."
            ),
        ) from exc

    except SQLGenerationError as exc:
        logger.exception("SQL proposal generation failed")

        raise HTTPException(
            status_code=502,
            detail=(
                "The AI service could not produce a valid SQL proposal. "
                "Please retry the investigation."
            ),
        ) from exc

    except duckdb.Error as exc:
        logger.exception("Investigation step SQL execution failed")

        raise HTTPException(
            status_code=400,
            detail=(
                "DuckDB rejected the generated SQL. "
                "Check the backend logs for diagnostic details."
            ),
        ) from exc


@router.post("/investigations/run-step-with-insights")
def run_investigation_step_with_insights_api(
    request: InvestigationStepRunRequest,
):
    try:
        # 1. Execute and verify the investigation.
        investigation = run_investigation_step(
            business_question=request.business_question,
            step_objective=request.step_objective,
            relevant_tables=request.relevant_tables,
        )

        # 2. Generate insights from backend-produced evidence.
        insights = generate_business_insights(investigation)

        # 3. Return investigation and insights separately.
        return {
            "investigation": investigation,
            "insights": insights,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except ServerError as exc:
        logger.exception("Gemini insight generation service unavailable")

        raise HTTPException(
            status_code=503,
            detail=(
                "The AI service is temporarily unavailable. "
                "Please retry in a few moments."
            ),
        ) from exc

    except SQLGenerationError as exc:
        logger.exception("SQL proposal generation failed")

        raise HTTPException(
            status_code=502,
            detail=(
                "The AI service could not produce a valid SQL proposal."
            ),
        ) from exc

    except duckdb.Error as exc:
        logger.exception("Investigation SQL execution failed")

        raise HTTPException(
            status_code=400,
            detail=(
                "DuckDB rejected the generated SQL. "
                "Check the backend logs for diagnostic details."
            ),
        ) from exc

    except RuntimeError as exc:
        logger.exception("Business insight generation failed")

        raise HTTPException(
            status_code=502,
            detail=(
                "Business insights could not be generated or validated."
            ),
        ) from exc

@router.get("/analytics/seller-performance")
def get_seller_performance():
    return seller_performance()


@router.get("/analytics/category-performance")
def get_category_performance():
    return category_performance()
