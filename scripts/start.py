#!/usr/bin/env python3
"""WHEREABOUTS one-command start (Windows + macOS + Linux, stdlib only).

  python scripts/start.py              # set up if needed, run, open browser
  python scripts/start.py --no-browser # same, but don't open a browser
  python scripts/start.py --skip-install

First run creates .venv, installs requirements.txt into it, and runs
`npm install` in frontend/ if node_modules is missing. Then it launches:

  backend   uvicorn app.main:app   http://127.0.0.1:8000  (health-checked)
  frontend  vite dev server        http://127.0.0.1:5173

Both bind to 127.0.0.1 only — WHEREABOUTS is local-first, nothing is
exposed to your network. Press Ctrl+C to stop both; if either process
dies, the other is shut down too and the exit code says so.

The detection model is NOT downloaded here (explicit opt-in only):
run `python scripts/download_model.py` once, or use the in-app install.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IS_WINDOWS = platform.system() == "Windows"
MIN_PYTHON = (3, 11)
MIN_NODE_MAJOR = 18
HEALTH_TIMEOUT_S = 60


def fail(message: str, fix: str = "") -> "SystemExit":
    print(f"\n[FAIL] {message}", file=sys.stderr)
    if fix:
        print(f"       -> {fix}", file=sys.stderr)
    return SystemExit(1)


def venv_python() -> Path:
    return ROOT / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def npm_exe() -> str | None:
    return shutil.which("npm.cmd" if IS_WINDOWS else "npm") or shutil.which("npm")


def check_prerequisites(need_frontend: bool) -> None:
    v = sys.version_info
    if (v.major, v.minor) < MIN_PYTHON:
        raise fail(
            f"Python {v.major}.{v.minor} is too old; WHEREABOUTS needs 3.11+.",
            "Install Python 3.11+ from https://www.python.org/downloads/ "
            "(on Windows tick 'Add python.exe to PATH'), then re-run.",
        )
    if not need_frontend:
        return
    node = shutil.which("node")
    if not node or not npm_exe():
        raise fail(
            "Node.js / npm not found on PATH (needed for the frontend).",
            "Install Node.js 18+ (22 LTS recommended) from https://nodejs.org/, "
            "open a new terminal, then re-run. "
            "Backend-only: python scripts/start.py --backend-only",
        )
    try:
        out = subprocess.run([node, "--version"], capture_output=True,
                             text=True, timeout=15)
        m = re.search(r"v(\d+)\.", out.stdout or "")
        major = int(m.group(1)) if m else 0
    except (OSError, subprocess.TimeoutExpired):
        major = 0
    if major and major < MIN_NODE_MAJOR:
        raise fail(
            f"Node.js v{major} is too old; WHEREABOUTS needs 18+.",
            "Upgrade from https://nodejs.org/ (22 LTS recommended).",
        )


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def check_ports(ports: list[tuple[int, str]]) -> None:
    for port, label in ports:
        if port_in_use(port):
            raise fail(
                f"127.0.0.1:{port} ({label}) is already in use.",
                "If WHEREABOUTS is already running, open "
                "http://127.0.0.1:5173. Otherwise stop the process using "
                f"port {port}, or pick others: python scripts/start.py "
                "--backend-port 8001 --frontend-port 5174",
            )


def run_checked(cmd: list[str], cwd: Path, what: str) -> None:
    print(f"  $ {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd)
    if result.returncode != 0:
        raise fail(f"{what} failed (exit {result.returncode}).",
                   "Fix the error above, then re-run python scripts/start.py. "
                   "Full environment report: python scripts/check_env.py")


def ensure_backend_env(skip_install: bool) -> Path:
    py = venv_python()
    created = False
    if not py.is_file():
        if skip_install:
            raise fail(".venv is missing and --skip-install was given.",
                       "Re-run without --skip-install to create it.")
        print("Creating .venv (first run)…")
        run_checked([sys.executable, "-m", "venv", str(ROOT / ".venv")],
                    ROOT, "Creating .venv")
        created = True
    if skip_install:
        return py
    deps_ok = False
    if not created:
        probe = subprocess.run(
            [str(py), "-c", "import uvicorn, fastapi"],
            capture_output=True, timeout=60,
        )
        deps_ok = probe.returncode == 0
    if created or not deps_ok:
        print("Installing backend dependencies into .venv "
              "(pinned in requirements.txt)…")
        run_checked(
            [str(py), "-m", "pip", "install", "--disable-pip-version-check",
             "-r", str(ROOT / "requirements.txt")],
            ROOT, "pip install",
        )
    return py


def ensure_frontend_deps(skip_install: bool) -> None:
    if (ROOT / "frontend" / "node_modules").is_dir():
        return
    if skip_install:
        raise fail("frontend/node_modules is missing and --skip-install "
                   "was given.",
                   "Re-run without --skip-install, or run "
                   "`npm install` inside frontend/ yourself.")
    print("Installing frontend dependencies (npm install, first run)…")
    run_checked([npm_exe(), "install"], ROOT / "frontend", "npm install")


def spawn(cmd: list[str], cwd: Path, env: dict | None = None) -> subprocess.Popen:
    """Start a child in its own process group so Ctrl+C cleanup can kill
    the whole tree (npm -> vite, uvicorn workers) on Windows and POSIX."""
    kwargs: dict = {"cwd": cwd, "env": env}
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(cmd, **kwargs)


def stop_process(proc: subprocess.Popen | None, label: str) -> None:
    if proc is None or proc.poll() is not None:
        return
    print(f"Stopping {label}…")
    try:
        if IS_WINDOWS:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (OSError, ProcessLookupError):
        proc.terminate()
    try:
        proc.wait(timeout=6)
        return
    except subprocess.TimeoutExpired:
        pass
    # Escalate: kill the whole tree so no orphan vite/uvicorn survives.
    try:
        if IS_WINDOWS:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True, timeout=15,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (OSError, ProcessLookupError, subprocess.TimeoutExpired):
        proc.kill()
    try:
        proc.wait(timeout=6)
    except subprocess.TimeoutExpired:
        print(f"  warning: {label} (pid {proc.pid}) did not exit; "
              "you may need to stop it manually.", file=sys.stderr)


def wait_healthy(url: str, proc: subprocess.Popen, label: str) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            print(f"[FAIL] {label} exited early (code {proc.returncode}). "
                  "See its output above.", file=sys.stderr)
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.5)
    print(f"[FAIL] {label} did not answer at {url} within "
          f"{HEALTH_TIMEOUT_S}s.", file=sys.stderr)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start WHEREABOUTS (backend + frontend) with one command.")
    parser.add_argument("--no-browser", action="store_true",
                        help="don't open the app in your browser")
    parser.add_argument("--skip-install", action="store_true",
                        help="never create .venv / install dependencies")
    parser.add_argument("--backend-only", action="store_true",
                        help="run only the API on 127.0.0.1:8000")
    parser.add_argument("--frontend-only", action="store_true",
                        help="run only the Vite frontend (API must already run)")
    parser.add_argument("--backend-port", type=int, default=8000)
    parser.add_argument("--frontend-port", type=int, default=5173)
    args = parser.parse_args()
    if args.backend_only and args.frontend_only:
        parser.error("--backend-only and --frontend-only are mutually exclusive")

    run_backend = not args.frontend_only
    run_frontend = not args.backend_only
    check_prerequisites(need_frontend=run_frontend)
    check_ports(
        ([(args.backend_port, "backend")] if run_backend else [])
        + ([(args.frontend_port, "frontend")] if run_frontend else [])
    )

    backend: subprocess.Popen | None = None
    frontend: subprocess.Popen | None = None
    try:
        if run_backend:
            py = ensure_backend_env(args.skip_install)
            env = dict(os.environ)
            env.setdefault("WHEREABOUTS_HOST", "127.0.0.1")
            env.setdefault("WHEREABOUTS_PORT", str(args.backend_port))
            print(f"Starting backend  -> http://127.0.0.1:{args.backend_port}"
                  "  (API docs at /docs)")
            backend = spawn(
                [str(py), "-m", "uvicorn", "app.main:app",
                 "--host", "127.0.0.1", "--port", str(args.backend_port)],
                cwd=ROOT / "backend", env=env,
            )
            if not wait_healthy(
                f"http://127.0.0.1:{args.backend_port}/api/v1/health",
                backend, "Backend",
            ):
                return 1
            print("Backend healthy.")
            model = ROOT / "data" / "models" / "yolox_nano.onnx"
            if not model.is_file():
                print("Note: detection model not downloaded yet — the app "
                      "runs, but detection is unavailable until you run:\n"
                      "        python scripts/download_model.py")

        if run_frontend:
            ensure_frontend_deps(args.skip_install)
            print(f"Starting frontend -> http://127.0.0.1:{args.frontend_port}")
            frontend = spawn(
                [npm_exe(), "run", "dev", "--",
                 "--host", "127.0.0.1", "--port", str(args.frontend_port),
                 "--strictPort"],
                cwd=ROOT / "frontend",
            )
            if not wait_healthy(
                f"http://127.0.0.1:{args.frontend_port}/", frontend, "Frontend"
            ):
                return 1
            print("Frontend ready.")

        app_url = f"http://127.0.0.1:{args.frontend_port}"
        print(f"\nWHEREABOUTS is running: {app_url if run_frontend else 'http://127.0.0.1:' + str(args.backend_port)}"
              "\nPress Ctrl+C to stop.")
        if run_frontend and not args.no_browser:
            webbrowser.open(app_url)

        # Supervise: exit (and clean up the sibling) if either child dies.
        while True:
            for proc, label in ((backend, "Backend"), (frontend, "Frontend")):
                if proc is not None and proc.poll() is not None:
                    print(f"\n{label} exited (code {proc.returncode}); "
                          "shutting down.", file=sys.stderr)
                    return proc.returncode or 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nCtrl+C received — shutting down WHEREABOUTS.")
        return 0
    finally:
        stop_process(frontend, "frontend")
        stop_process(backend, "backend")


if __name__ == "__main__":
    sys.exit(main())
