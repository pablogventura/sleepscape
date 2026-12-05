"""ZIP and path guards for sound packages."""

import io
import zipfile
from pathlib import Path


class PackageError(ValueError):
    pass


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


def validate_zip(payload: bytes, max_uncompressed: int = 500_000_000, max_files: int = 200, max_ratio: int = 80) -> zipfile.ZipFile:
    """Open a ZIP only after rejecting traversal, links and decompression bombs."""
    if len(payload) > max_uncompressed:
        raise PackageError("package is too large")
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as exc:
        raise PackageError("invalid zip") from exc
    infos = archive.infolist()
    if len(infos) > max_files:
        raise PackageError("too many files")
    total = 0
    for info in infos:
        if _is_symlink(info):
            raise PackageError("symlinks are not allowed")
        parts = Path(info.filename).parts
        if info.filename.startswith("/") or ".." in parts or info.filename.startswith("\\"):
            raise PackageError("path escapes the package")
        total += info.file_size
        if total > max_uncompressed:
            raise PackageError("uncompressed package is too large")
        if info.compress_size and info.file_size / max(info.compress_size, 1) > max_ratio:
            raise PackageError("compression ratio is too high")
    return archive


def safe_members(archive: zipfile.ZipFile, root: Path) -> list[tuple[zipfile.ZipInfo, Path]]:
    """Map archive members to paths that stay inside root."""
    root = root.resolve()
    mapped: list[tuple[zipfile.ZipInfo, Path]] = []
    for info in archive.infolist():
        if info.is_dir():
            continue
        target = (root / info.filename).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise PackageError("path escapes the package") from exc
        mapped.append((info, target))
    return mapped
