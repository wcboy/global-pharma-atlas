import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_ops_manifest_defines_full_bot003_stack():
    manifest_path = ROOT / "ops" / "service_manifest.json"
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    services = {service["id"]: service for service in manifest["services"]}

    assert set(services) == {
        "bot003-flask",
        "bot003-vite",
        "bot050-api",
        "bot100-chat",
    }
    assert {service_id: spec["port"] for service_id, spec in services.items()} == {
        "bot003-flask": 5001,
        "bot003-vite": 5173,
        "bot050-api": 8050,
        "bot100-chat": 8100,
    }
    assert "--host 127.0.0.1" in services["bot003-vite"]["command"]
    assert services["bot003-vite"]["health"]["url"] == "http://127.0.0.1:5173/"
    assert not services["bot003-vite"]["health"].get("contains")
    assert "bot050-policygraph" in services["bot050-api"].get("screen_aliases", [])
    assert services["bot100-chat"]["health"]["url"].endswith("/api/bot100/health")
    assert all(spec["health"]["method"] == "GET" for spec in services.values())
    assert all(spec["screen_session"] == service_id for service_id, spec in services.items())


def test_ops_scripts_are_executable_and_manifest_backed():
    script_names = {
        "start_all.sh",
        "stop_all.sh",
        "restart_all.sh",
        "health_check.sh",
        "doctor.sh",
    }
    for script_name in script_names:
        script_path = ROOT / "ops" / script_name
        assert script_path.exists(), script_name
        assert os.access(script_path, os.X_OK), script_name
        body = script_path.read_text(encoding="utf-8")
        assert "service_manifest.json" in body


def test_health_check_reports_unreachable_service_without_traceback(tmp_path):
    manifest = {
        "services": [
            {
                "id": "down-service",
                "screen_session": "down-service",
                "port": 9,
                "cwd": ".",
                "command": "false",
                "health": {
                    "method": "GET",
                    "url": "http://127.0.0.1:9/not-running",
                    "expect_status": 200,
                    "contains": "ok",
                },
            }
        ]
    }
    manifest_path = tmp_path / "service_manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    env = os.environ.copy()
    env["BOT003_OPS_MANIFEST"] = str(manifest_path)
    result = subprocess.run(
        ["bash", str(ROOT / "ops" / "health_check.sh")],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )

    combined_output = result.stdout + result.stderr
    assert result.returncode == 1
    assert "down-service ERROR" in combined_output
    assert "Traceback" not in combined_output


def test_health_check_does_not_read_body_when_contains_is_absent(tmp_path):
    class KeepAliveHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            self.wfile.write(b"ok")
            self.wfile.flush()

        def log_message(self, _format, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), KeepAliveHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/health"
        manifest = {
            "services": [
                {
                    "id": "vite-like-service",
                    "screen_session": "vite-like-service",
                    "port": server.server_port,
                    "cwd": ".",
                    "command": "false",
                    "health": {
                        "method": "GET",
                        "url": url,
                        "expect_status": 200,
                    },
                }
            ]
        }
        manifest_path = tmp_path / "service_manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        env = os.environ.copy()
        env["BOT003_OPS_MANIFEST"] = str(manifest_path)
        result = subprocess.run(
            ["bash", str(ROOT / "ops" / "health_check.sh")],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
    finally:
        server.shutdown()

    combined_output = result.stdout + result.stderr
    assert result.returncode == 0
    assert "vite-like-service OK" in combined_output
    assert "timed out" not in combined_output
