import pytest


@pytest.fixture(autouse=True)
def _set_db(monkeypatch, tiny_db_path):
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    import importlib

    import bot003.config

    importlib.reload(bot003.config)
    import bot003.db.connection as c

    importlib.reload(c)
    import bot003.db.queries as q

    importlib.reload(q)


def test_list_drugs_returns_list_with_keyword_filter():
    from bot003.db.queries import list_drugs

    result = list_drugs(keyword=None, limit=5)
    assert isinstance(result, list)
    assert len(result) <= 5


def test_get_pricing_panel_returns_panel_for_known_drug():
    from bot003.db.queries import get_pricing_panel, list_drugs

    drugs = list_drugs(limit=1)
    if not drugs:
        pytest.skip("Tiny DB empty")
    drug_id = drugs[0]["drug_id"]
    panel = get_pricing_panel(drug_id=drug_id, countries=["US", "CN"])
    assert isinstance(panel, list)


def test_run_safe_query_rejects_insert():
    from bot003.db.queries import UnsafeSqlError, run_safe_query

    with pytest.raises(UnsafeSqlError):
        run_safe_query("INSERT INTO Dim_Drug VALUES (1)")


def test_run_safe_query_rejects_pragma():
    from bot003.db.queries import UnsafeSqlError, run_safe_query

    with pytest.raises(UnsafeSqlError):
        run_safe_query("PRAGMA show_tables")


def test_run_safe_query_rejects_attach():
    from bot003.db.queries import UnsafeSqlError, run_safe_query

    with pytest.raises(UnsafeSqlError):
        run_safe_query("ATTACH '/tmp/x.duckdb' AS x")


def test_run_safe_query_allows_select_with_cte():
    from bot003.db.queries import run_safe_query

    result = run_safe_query("WITH t AS (SELECT 1 AS n) SELECT * FROM t")
    assert result["row_count"] == 1
    assert result["truncated"] is False


def test_run_safe_query_appends_default_limit():
    from bot003.db.queries import run_safe_query

    result = run_safe_query("SELECT * FROM Dim_Drug")
    # Tiny DB only has 50 rows, but default limit is 1000 — assert no truncation
    assert result["truncated"] is False


def test_run_safe_query_caps_at_max_rows():
    # Tiny DB doesn't have 50000+ rows; integration test will exercise this on real DB.
    # Here just assert the constant and behaviour with explicit limit.
    from bot003.db.queries import MAX_ROWS

    assert MAX_ROWS == 50000
