#!/usr/bin/env python3
"""WHEREABOUTS environment check — actionable, read-only, stdlib only.

Usage:  python scripts/check_env.py [--json]

Exit code 0 = all required checks pass (warnings allowed),
1 = at least one required check failed. Nothing is installed or changed;
every failure prints the exact next step to fix it.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 11)
MIN_NODE_MAJOR = 18
MIN_FREE_BYTES = 1 * 1024**3  # venv + node_modules + model headroom
BACKEND_PORT = 8000
FRONTEND_PORT = 5173

results: list[dict] = []


def record(name: str, status: str, detail: str, fix: str = "") -> None:
    results.append({"check": name, "status": status, "detail": detail, "fix": fix})


def check_python() -> None:
    v = sys.version_info
    detail = f"Python {v.major}.{v.minor}.{v.micro} ({sys.executable})"
    if (v.major, v.minor) >= MIN_PYTHON:
        record("python", "ok", detail)
    else:
        record(
            "python", "fail", detail,
            "Install Python 3.11+ from https://www.python.org/downloads/ "
            "(on Windows tick 'Add python.exe to PATH'), then re-run.",
        )


def _tool_version(cmd: str) -> str | None:
    exe = shutil.which(cmd)
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (out.stdout or out.stderr).strip().splitlines()
    return text[0].strip() if text else None


def check_node() -> None:
    version = _tool_version("node")
    if version is None:
        record(
            "node", "fail", "Node.js not found on PATH",
            "Install Node.js 18+ (22 LTS recommended) from https://nodejs.org/, "
            "then open a new terminal and re-run.",
        )
    else:
        m = re.search(r"v?(\d+)\.(\d+)\.(\d+)", version)
        major = int(m.group(1)) if m else 0
        if major >= MIN_NODE_MAJOR:
            record("node", "ok", f"Node.js {version}")
        else:
            record(
                "node", "fail", f"Node.js {version} is too old",
                f"Upgrade to Node.js {MIN_NODE_MAJOR}+ (22 LTS recommended) "
                "from https://nodejs.org/.",
            )
    npm = _tool_version("npm")
    if npm is None:
        record(
            "npm", "fail", "npm not found on PATH",
            "npm ships with Node.js — reinstall Node.js from https://nodejs.org/.",
        )
    else:
        record("npm", "ok", f"npm {npm}")


def check_disk() -> None:
    try:
        free = shutil.disk_usage(ROOT).free
    except OSError as exc:
        record("disk", "warn", f"Could not read free space: {exc}")
        return
    gb = free / 1024**3
    if free >= MIN_FREE_BYTES:
        record("disk", "ok", f"{gb:.1f} GB free on the repo volume")
    else:
        record(
            "disk", "warn", f"Only {gb:.2f} GB free on the repo volume",
            "Free at least 1 GB for .venv, frontend/node_modules and the model.",
        )


def check_port(port: int, label: str) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        in_use = sock.connect_ex(("127.0.0.1", port)) == 0
    if in_use:
        record(
            f"port-{port}", "warn",
            f"127.0.0.1:{port} ({label}) is already in use",
            "If WHEREABOUTS is already running, just open "
            "http://127.0.0.1:5173. Otherwise stop the other process "
            f"using port {port}, or start with different ports: "
            "python scripts/start.py --backend-port 8001 --frontend-port 5174",
        )
    else:
        record(f"port-{port}", "ok", f"127.0.0.1:{port} ({label}) is free")


def check_project_files() -> None:
    for rel in ("requirements.txt", "backend/app/main.py",
                "frontend/package.json", "frontend/package-lock.json"):
        if (ROOT / rel).is_file():
            record(rel, "ok", f"{rel} present")
        else:
            record(
                rel, "fail", f"{rel} is missing",
                "Run this from a complete WHEREABOUTS checkout "
                "(git pull / re-clone) — the file should be in the repo.",
            )


def check_install_state() -> None:
    venv_python = ROOT / ".venv" / (
        "Scripts/python.exe" if platform.system() == "Windows" else "bin/python"
    )
    if venv_python.is_file():
        record("venv", "ok", ".venv present")
    else:
        record(
            "venv", "warn", ".venv not created yet",
            "No action needed: python scripts/start.py creates it and "
            "installs requirements.txt on first run.",
        )
    if (ROOT / "frontend" / "node_modules").is_dir():
        record("node_modules", "ok", "frontend/node_modules present")
    else:
        record(
            "node_modules", "warn", "frontend/node_modules not installed yet",
            "No action needed: python scripts/start.py runs npm install "
            "on first run.",
        )
    model = ROOT / "data" / "models" / "yolox_nano.onnx"
    if model.is_file() and model.stat().st_size > 1_000_000:
        record("model", "ok",
               f"YOLOX-Nano weights present ({model.stat().st_size / 1e6:.1f} MB)")
    else:
        record(
            "model", "warn", "YOLOX-Nano weights not downloaded yet",
            "Detection stays unavailable until you explicitly run: "
            "python scripts/download_model.py  (3.5 MB, Apache-2.0, "
            "checksum-verified). The app itself still starts without it.",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true",
                        help="print machine-readable JSON instead of text")
    args = parser.parse_args()

    check_python()
    check_node()
    check_disk()
    check_port(BACKEND_PORT, "backend")
    check_port(FRONTEND_PORT, "frontend")
    check_project_files()
    check_install_state()

    failed = [r for r in results if r["status"] == "fail"]
    warned = [r for r in results if r["status"] == "warn"]

    if args.json:
        print(json.dumps({"ok": not failed, "results": results}, indent=2))
    else:
        icons = {"ok": "[ OK ]", "warn": "[WARN]", "fail": "[FAIL]"}
        print(f"WHEREABOUTS environment check ({platform.system()} "
              f"{platform.machine()}, repo: {ROOT})")
        for r in results:
            print(f"{icons[r['status']]} {r['check']}: {r['detail']}")
            if r["fix"] and r["status"] != "ok":
                print(f"       -> {r['fix']}")
        if failed:
            print(f"\n{len(failed)} required check(s) failed — fix those "
                  "first, then run: python scripts/start.py")
        elif warned:
            print(f"\nReady to start ({len(warned)} warning(s) above are "
                  "handled by the first run or are informational).")
            print("Run: python scripts/start.py")
        else:
            print("\nAll checks passed. Run: python scripts/start.py")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
