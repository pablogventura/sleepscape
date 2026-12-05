"""Development and validation commands."""

import argparse
import json
import platform
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"


def _run(command: list[str], timeout: int) -> int:
    print("+", " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=ROOT, timeout=timeout)
    return completed.returncode


def doctor() -> int:
    checks = {
        "python": sys.version.split()[0],
        "node": shutil.which("node"),
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "docker": shutil.which("docker"),
        "architecture": platform.machine(),
    }
    missing = [name for name in ("ffmpeg", "ffprobe") if not checks[name]]
    free = shutil.disk_usage(ROOT).free
    port_free = True
    for port in (8098, 8099):
        with socket.socket() as sock:
            port_free = port_free and sock.connect_ex(("127.0.0.1", port)) != 0
    report = {"checks": checks, "disk_free_bytes": free, "default_ports_free": port_free, "missing": missing}
    print(json.dumps(report, indent=2))
    return 1 if missing else 0


def pytest_command(marker: str | None) -> list[str]:
    command = [sys.executable, "-m", "pytest", "-q"]
    if marker:
        command.extend(["-m", marker])
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="harness")
    sub = parser.add_subparsers(dest="command", required=True)
    commands = (
        "doctor",
        "bootstrap",
        "smoke",
        "unit",
        "dsp",
        "integration",
        "contract",
        "e2e",
        "security",
        "performance",
        "soak",
        "chaos",
        "hardware",
        "report",
        "all",
    )
    for name in commands:
        command = sub.add_parser(name)
        command.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args(argv)
    started = time.time()
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    code = 0
    if args.command == "doctor":
        code = doctor()
    elif args.command == "bootstrap":
        code = _run([sys.executable, "-m", "pip", "install", "-e", ".[dev]"], args.timeout)
    elif args.command == "hardware":
        code = 0
        status = "NOT_RUN"
        summary = {
            "status": status,
            "reason": (
                "Set HA_URL, HA_TOKEN, HA_TEST_MEDIA_PLAYER and SLEEPSCAPE_STREAM_BASE_URL. "
                "This command does not play on a real speaker by itself."
            ),
        }
        _write(run_id, args.command, code, started, summary)
        print(json.dumps(summary))
        return 0
    elif args.command == "report":
        print(json.dumps({"artifacts": str(ARTIFACTS)}))
        return 0
    else:
        markers = {
            "unit": "not integration and not dsp and not security and not e2e and not hardware and not soak and not chaos",
            "dsp": "dsp",
            "integration": "integration",
            "contract": "contract",
            "security": "security",
            "performance": "performance",
            "soak": "soak",
            "chaos": "chaos",
            "e2e": "e2e",
            "smoke": "integration or dsp",
            "all": "not e2e and not hardware and not soak and not chaos",
        }
        code = _run(pytest_command(markers.get(args.command)), args.timeout)
    _write(run_id, args.command, code, started, {"status": "PASS" if code == 0 else "FAIL"})
    return code


def _write(run_id: str, command: str, code: int, started: float, extra: dict) -> None:
    folder = ARTIFACTS / f"run-{run_id}"
    folder.mkdir(parents=True, exist_ok=True)
    summary = {
        "run_id": run_id,
        "command": command,
        "exit_code": code,
        "duration_seconds": round(time.time() - started, 3),
        "python": sys.version.split()[0],
        "architecture": platform.machine(),
        **extra,
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))
    (folder / "agent-summary.json").write_text(json.dumps({"run_id": run_id, "status": extra.get("status"), "command": command, "exit_code": code}, indent=2))
    (folder / "report.html").write_text(f"<html><body><pre>{json.dumps(summary, indent=2)}</pre></body></html>")


if __name__ == "__main__":
    raise SystemExit(main())
