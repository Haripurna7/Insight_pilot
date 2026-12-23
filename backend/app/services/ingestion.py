from pathlib import Path
import re
import duckdb
from app.db import get_connection
from app.config import settings

def safe_identifier(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_]", "_", value)
    if not value or value[0].isdigit():
        value = f"t_{value}"
    return value.lower()

def load_csv_folder(folder: Path, prefix: str = "") -> list[dict]:
    if not folder.exists():
        raise FileNotFoundError(f"Folder does not exist: {folder}")
    csv_files = sorted(folder.glob("*.csv"))
    if not csv_files:
        raise ValueError(f"No CSV files found in {folder}")
    results = []
    con = get_connection()
    try:
        for csv_file in csv_files:
            table = safe_identifier(csv_file.stem)
            # DuckDB reads CSV with header and type inference. Path is escaped as a SQL string.
            path_sql = str(csv_file.resolve()).replace("'", "''")
            con.execute(
                f"CREATE OR REPLACE TABLE {table} AS "
                f"SELECT * FROM read_csv_auto('{path_sql}', header=true, sample_size=-1)"
            )
            rows = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]
            results.append({"name": table, "rows": int(rows), "columns": cols})
    finally:
        con.close()
    return results

def load_olist() -> list[dict]:
    folder = settings.raw_path / "olist"
    return load_csv_folder(folder)
