"""The custom integration matches the Home Assistant contract we can check without installing core."""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

ROOT = Path(__file__).resolve().parents[2] / "custom_components" / "sleepscape"
SERVICES = {
    "play",
    "stop",
    "set_preset",
    "set_source_volume",
    "enable_source",
    "disable_source",
    "set_master_volume",
    "set_timer",
    "fade_out",
    "skip_track",
}


def test_config_flow_uses_probatio_and_not_voluptuous() -> None:
    source = (ROOT / "config_flow.py").read_text(encoding="utf-8")
    assert "import probatio" in source
    assert "voluptuous" not in source
    ast.parse(source)


def test_services_are_registered() -> None:
    source = (ROOT / "__init__.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    registered: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key in node.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    registered.add(key.value)
    assert SERVICES <= registered
    assert "async_forward_entry_setups" in source
    assert "async_unload_platforms_or_raise" in source
