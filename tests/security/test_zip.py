"""Packages cannot escape the library directory."""

import io
import zipfile

import pytest

from sleepscape.catalog.cycles import find_cycle
from sleepscape.import_export.packages import PackageError, validate_zip

pytestmark = pytest.mark.security


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def test_rejects_parent_segments() -> None:
    with pytest.raises(PackageError):
        validate_zip(_zip({"../secret.txt": b"nope"}))


def test_rejects_absolute_path() -> None:
    with pytest.raises(PackageError):
        validate_zip(_zip({"/etc/passwd": b"nope"}))


def test_accepts_a_normal_member() -> None:
    archive = validate_zip(_zip({"manifest.json": b"{}"}))
    assert archive.namelist() == ["manifest.json"]


def test_composite_cycle_detector() -> None:
    cycle = find_cycle({"a": ["b"], "b": ["a"]})
    assert cycle is not None
    assert find_cycle({"a": ["b"], "b": []}) is None
