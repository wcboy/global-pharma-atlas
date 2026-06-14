"""Build a 10MB-bounded snapshot of BOT002 warehouse for tests.

Run once: python tests/fixtures/_build_tiny_db.py
Commits the resulting tiny_warehouse.duckdb to git.
"""

import os
from pathlib import Path

import duckdb

SRC = Path(
    os.environ.get(
        "BOT002_DB_PATH",
        "data/04_warehouse/master_database_v3.duckdb",
    )
)
DST = Path(__file__).parent / "tiny_warehouse.duckdb"

if DST.exists():
    DST.unlink()

src = duckdb.connect(str(SRC), read_only=True)
dst = duckdb.connect(str(DST))

tables = [
    r[0]
    for r in src.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='main'"
    ).fetchall()
]

for t in tables:
    rows = src.execute(f"SELECT * FROM {t} LIMIT 50").fetchdf()
    dst.execute(f"CREATE TABLE {t} AS SELECT * FROM rows")

src.close()
dst.close()
print(f"Built {DST} ({DST.stat().st_size / 1024:.1f} KB) with {len(tables)} tables")
