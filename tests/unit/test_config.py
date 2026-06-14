def test_settings_loads_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT002_DB_PATH", "/tmp/fake.duckdb")
    monkeypatch.setenv("BOT003_DASHBOARD_PORT", "9999")
    monkeypatch.setenv("BOT003_OUTPUT_DIR", str(tmp_path))
    from bot003.config import Settings

    s = Settings.from_env()
    assert s.bot002_db_path == "/tmp/fake.duckdb"
    assert s.dashboard_port == 9999
    assert s.output_dir == tmp_path


def test_settings_falls_back_to_relative_db_path(monkeypatch, tmp_path):
    monkeypatch.delenv("BOT002_DB_PATH", raising=False)
    from bot003.config import Settings

    s = Settings.from_env()
    # Post-merge default falls back to BOT003/data/04_warehouse/master_database_v3.duckdb
    assert s.bot002_db_path.endswith("data/04_warehouse/master_database_v3.duckdb")
    assert "BOT003" in s.bot002_db_path


def test_settings_cors_origins_parses_csv(monkeypatch):
    monkeypatch.setenv("BOT003_CORS_ORIGINS", "http://a.com,http://b.com")
    from bot003.config import Settings

    s = Settings.from_env()
    assert s.cors_origins == ["http://a.com", "http://b.com"]
