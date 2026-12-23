from app.db import get_connection
from app.services.ingestion import safe_identifier

def list_tables():
    con = get_connection()
    try:
        names = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        output = []
        for name in names:
            safe = safe_identifier(name)
            rows = int(con.execute(f"SELECT COUNT(*) FROM {safe}").fetchone()[0])
            cols = [r[0] for r in con.execute(f"DESCRIBE {safe}").fetchall()]
            output.append({"name": name, "rows": rows, "columns": cols})
        return output
    finally:
        con.close()

def profile_table(table: str):
    safe = safe_identifier(table)
    con = get_connection()
    try:
        exists = con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?", [safe]
        ).fetchone()[0]
        if not exists:
            raise KeyError(table)
        return {
            "name": safe,
            "rows": int(con.execute(f"SELECT COUNT(*) FROM {safe}").fetchone()[0]),
            "columns": con.execute(f"DESCRIBE {safe}").df().to_dict(orient="records"),
            "sample": con.execute(f"SELECT * FROM {safe} LIMIT 10").df().fillna("").to_dict(orient="records"),
        }
    finally:
        con.close()
