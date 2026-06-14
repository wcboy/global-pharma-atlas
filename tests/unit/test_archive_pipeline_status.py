from __future__ import annotations


def test_country_health_prefers_latest_successful_dispatch_log(tmp_path, monkeypatch):
    from bot003.dashboard.routes import archive

    monkeypatch.setattr(archive, "GRID_COUNTRIES", ["AU"])
    washed_dir = tmp_path / "WASHED_DATA"
    washed_dir.mkdir()
    (washed_dir / "002_AU.csv").write_text("a,b,c\n1,2,3\n", encoding="utf-8")

    stale_report = {
        "countries": [
            {
                "country": "AU",
                "washed_rows": 1104050,
                "washed_columns": 19,
                "last_modified": "2026-04-17T07:29:28+00:00",
            }
        ]
    }
    dispatch_log = [
        {
            "timestamp": "2026-05-18T02:24:48",
            "module": "AU_PBS_XML",
            "status": "success",
            "rows_produced": 1118658,
            "columns_produced": 26,
        }
    ]

    latest_outputs = archive._latest_successful_outputs(dispatch_log)
    health = archive._build_country_health(washed_dir, stale_report, latest_outputs)

    assert health["AU"]["rows"] == 1118658
    assert health["AU"]["cols"] == 26
    assert health["AU"]["file_mtime"] != "2026-04-17T07:29:28+00:00"
