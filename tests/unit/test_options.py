"""Add-on options become environment defaults without clobbering an explicit value."""

import json
import os

from sleepscape.settings import apply_supervisor_options


def test_options_file_sets_the_announced_host(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("SLEEPSCAPE_ANNOUNCED_BASE_URL", raising=False)
    monkeypatch.delenv("SLEEPSCAPE_ADMIN_TOKEN", raising=False)
    path = tmp_path / "options.json"
    path.write_text(json.dumps({"announced_host": "192.168.1.20", "api_token": "local-test", "resume_on_start": False}), encoding="utf-8")
    apply_supervisor_options(path)
    assert os.environ["SLEEPSCAPE_ANNOUNCED_BASE_URL"] == "http://192.168.1.20:8098"
    assert os.environ["SLEEPSCAPE_ADMIN_TOKEN"] == "local-test"
    monkeypatch.delenv("SLEEPSCAPE_ANNOUNCED_BASE_URL")
    monkeypatch.setenv("SLEEPSCAPE_ANNOUNCED_BASE_URL", "http://10.0.0.8:8098")
    apply_supervisor_options(path)
    assert os.environ["SLEEPSCAPE_ANNOUNCED_BASE_URL"] == "http://10.0.0.8:8098"
