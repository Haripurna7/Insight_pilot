import duckdb
from pathlib import Path
from app.config import settings

def get_connection():
    settings.warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(settings.warehouse_path))
