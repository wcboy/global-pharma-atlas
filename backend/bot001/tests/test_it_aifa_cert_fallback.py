#!/usr/bin/env python3
"""Tests for AIFA updater TLS fallback behavior."""

from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "scripts"
    / "auto_update"
    / "IT_AIFA_DRUG"
    / "check_update.py"
)


def load_it_aifa():
    spec = importlib.util.spec_from_file_location("it_aifa_check_update", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, text: str = "", content: bytes = b"") -> None:
        self.status_code = 200
        self.text = text
        self.content = content
        self.headers = {"content-length": str(len(content))}
        self.encoding = "utf-8"

    def raise_for_status(self) -> None:
        return None

    def iter_content(self, chunk_size: int = 8192):
        yield self.content


def test_get_remote_files_retries_without_cert_verification_on_aifa_ssl_error(monkeypatch):
    module = load_it_aifa()
    html = """
    <a href="/documents/20142/3635001/Classe_A_per_nome_commerciale_30-10-2025.csv">A</a>
    <a href="/documents/20142/3635001/Classe_H_per_nome_commerciale_30-10-2025.csv">H</a>
    """
    calls: list[dict] = []

    def fake_get(_url, **kwargs):
        calls.append(kwargs)
        if kwargs.get("verify") is False:
            return FakeResponse(text=html)
        raise module.requests.exceptions.SSLError("certificate verify failed")

    monkeypatch.setattr(module.requests, "get", fake_get)

    files = module.get_remote_files()

    assert [f["filename"] for f in files] == [
        "Classe_A_per_nome_commerciale_30-10-2025.csv",
        "Classe_H_per_nome_commerciale_30-10-2025.csv",
    ]
    assert calls[0].get("verify") is not False
    assert calls[1]["verify"] is False


def test_download_file_retries_without_cert_verification_on_aifa_ssl_error(tmp_path, monkeypatch):
    module = load_it_aifa()
    calls: list[dict] = []

    def fake_get(_url, **kwargs):
        calls.append(kwargs)
        if kwargs.get("verify") is False:
            return FakeResponse(content=b"col1;col2\n1;2\n")
        raise module.requests.exceptions.SSLError("certificate verify failed")

    monkeypatch.setattr(module.requests, "get", fake_get)
    save_path = tmp_path / "aifa.csv"

    assert module.download_file("https://www.aifa.gov.it/test.csv", save_path)
    assert save_path.read_bytes() == b"col1;col2\n1;2\n"
    assert calls[0].get("verify") is not False
    assert calls[1]["verify"] is False


def test_get_local_files_orders_aifa_dates_by_actual_date(tmp_path, monkeypatch):
    module = load_it_aifa()
    data_dir = tmp_path / "it"
    data_dir.mkdir()
    for filename in [
        "Classe_A_per_nome_commerciale_31-08-2025.csv",
        "Classe_A_per_nome_commerciale_30-10-2025.csv",
        "Classe_H_per_nome_commerciale_31-08-2025.csv",
        "Classe_H_per_nome_commerciale_30-10-2025.csv",
    ]:
        (data_dir / filename).write_text("placeholder\n", encoding="utf-8")
    monkeypatch.setattr(module, "DATA_DIR", str(data_dir))

    local_files = module.get_local_files()

    assert local_files["Classe_A"]["filename"] == "Classe_A_per_nome_commerciale_30-10-2025.csv"
    assert local_files["Classe_H"]["filename"] == "Classe_H_per_nome_commerciale_30-10-2025.csv"
