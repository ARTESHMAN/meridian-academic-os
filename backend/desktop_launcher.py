#!/usr/bin/env python3
"""Meridian Academic OS — Cross-Platform Desktop Launcher.

Bundles the FastAPI + Google OR-Tools CP-SAT backend and built React SPA into a
single local desktop app for Windows (.exe), Debian/Ubuntu (.deb), and Arch Linux.
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

APP_NAME = "Meridian Academic OS"
DEFAULT_PORT = 18420


def _default_data_dir() -> Path:
    env_dir = os.getenv("MERIDIAN_DATA_DIR")
    if env_dir and env_dir.strip():
        return Path(env_dir.strip()).expanduser()
    if sys.platform == "win32":
        root = Path(os.getenv("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return root / "Meridian" / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Meridian" / "data"
    root = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return root / "meridian" / "data"


def _resolve_frontend_dist() -> Path:
    env_dir = os.getenv("MERIDIAN_FRONTEND_DIST_DIR")
    if env_dir and env_dir.strip():
        return Path(env_dir.strip()).expanduser()
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "frontend" / "dist"
        if bundled.exists():
            return bundled
    if getattr(sys, "frozen", False):
        sibling = Path(sys.executable).resolve().parent / "frontend" / "dist"
        if sibling.exists():
            return sibling
    return Path(__file__).resolve().parent.parent / "frontend" / "dist"


def _setup_safe_stdio_and_logging(data_dir: Path) -> logging.Logger:
    """Prevent crashes when running as a windowed (--noconsole) binary on Windows."""
    data_dir.mkdir(parents=True, exist_ok=True)
    log_file = data_dir / "meridian-desktop.log"
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()

    handlers: list[logging.Handler] = [logging.FileHandler(log_file, encoding="utf-8")]
    if hasattr(sys.stdout, "isatty"):
        try:
            sys.stdout.isatty()
            handlers.append(logging.StreamHandler(sys.stdout))
        except Exception:
            pass

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    return logging.getLogger("meridian.desktop")


def _is_meridian_running(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/v1/health", timeout=1.5) as resp:
            if resp.status != 200:
                return False
            payload = json.loads(resp.read().decode("utf-8"))
            return payload.get("status") == "ok" and "Meridian" in str(payload.get("service", ""))
    except Exception:
        return False


def _pick_port(host: str, preferred: int) -> int:
    for candidate in [preferred, *range(preferred + 1, preferred + 20), 0]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, candidate))
                return int(s.getsockname()[1])
            except OSError:
                continue
    raise RuntimeError("No available local port found for Meridian.")


def _wait_for_server(host: str, port: int, timeout_s: float = 25.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if _is_meridian_running(host, port):
            return True
        time.sleep(0.2)
    return False


def _find_chromium_app_browser() -> Optional[str]:
    candidates: list[str] = []
    if sys.platform == "win32":
        for root_env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            root = os.getenv(root_env)
            if not root:
                continue
            candidates.extend(
                [
                    os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"),
                    os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(root, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                ]
            )
    else:
        for cmd in (
            "chromium",
            "chromium-browser",
            "google-chrome",
            "google-chrome-stable",
            "brave",
            "brave-browser",
            "microsoft-edge",
            "microsoft-edge-stable",
            "vivaldi",
        ):
            found = shutil.which(cmd)
            if found:
                candidates.append(found)

    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def _open_window(url: str, data_dir: Path, logger: logging.Logger) -> None:
    """Open Meridian UI in a native WebView window, falling back to Chromium --app or default browser."""
    # 1) Try pywebview (gives a native window with WebView2 on Windows or WebKitGTK on Linux)
    try:
        import webview  # type: ignore

        logger.info("Opening native WebView window for %s", url)
        webview.create_window(
            APP_NAME,
            url,
            width=1280,
            height=840,
            min_size=(820, 600),
            background_color="#09090b",
            text_select=True,
        )
        webview.start(private_mode=False, storage_path=str(data_dir / "webview"))
        return
    except Exception as exc:
        logger.info("Native WebView unavailable (%s); trying Chromium app window.", exc)

    # 2) Try Chromium / Edge --app mode with isolated profile so window exit can be tracked cleanly
    browser = _find_chromium_app_browser()
    if browser:
        profile_dir = data_dir / "app-window-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Launching app-mode browser window via %s", browser)
        proc = subprocess.Popen(
            [
                browser,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--new-window",
                "--window-size=1280,840",
                "--disable-features=TranslateUI",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.wait()
        return

    # 3) Ultimate fallback: default system browser; keep server running until terminated
    logger.info("Opening default browser for %s", url)
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass


def _show_fatal_error(msg: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, msg, APP_NAME, 0x10)
            return
        except Exception:
            pass
    sys.stderr.write(f"ERROR: {msg}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Preferred port (default: 18420)")
    parser.add_argument("--data-dir", default="", help="Override writable data directory")
    parser.add_argument("--headless", "--no-window", action="store_true", help="Run API+SPA server without opening a GUI window")
    args = parser.parse_args()

    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else _default_data_dir()
    frontend_dist = _resolve_frontend_dist()
    logger = _setup_safe_stdio_and_logging(data_dir)

    # Configure environment before importing app modules
    os.environ["MERIDIAN_DATA_DIR"] = str(data_dir)
    os.environ["MERIDIAN_FRONTEND_DIST_DIR"] = str(frontend_dist)
    os.environ.setdefault("MERIDIAN_SCHEDULER_ENABLED", "true")

    # If Meridian is already running on the default port (GUI launch), just open its UI
    if not args.headless and args.host == "127.0.0.1" and _is_meridian_running(args.host, args.port):
        url = f"http://{args.host}:{args.port}"
        logger.info("Meridian already running at %s; opening window.", url)
        _open_window(url, data_dir, logger)
        return 0

    port = _pick_port(args.host, args.port)
    url = f"http://{args.host}:{port}"
    logger.info("Starting %s on %s (data=%s, frontend=%s)", APP_NAME, url, data_dir, frontend_dist)

    try:
        # Ensure backend directory is importable in dev mode
        backend_dir = Path(__file__).resolve().parent
        if str(backend_dir) not in sys.path:
            sys.path.insert(0, str(backend_dir))

        import uvicorn
        from app.main import app as fastapi_app

        config = uvicorn.Config(
            fastapi_app,
            host=args.host,
            port=port,
            log_level="warning",
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, name="meridian-uvicorn", daemon=True)
        thread.start()

        if not _wait_for_server(args.host, port):
            raise RuntimeError(f"Meridian backend failed to respond on {url}/api/v1/health")

        logger.info("Backend ready at %s", url)

        if args.headless:
            stop_event = threading.Event()

            def _handle_stop(_sig, _frame):
                stop_event.set()

            signal.signal(signal.SIGINT, _handle_stop)
            if hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, _handle_stop)
            print(f"MERIDIAN_READY {url}", flush=True)
            while not stop_event.is_set() and thread.is_alive():
                stop_event.wait(0.5)
        else:
            _open_window(url, data_dir, logger)

        server.should_exit = True
        thread.join(timeout=5.0)
        return 0
    except Exception as exc:
        logger.exception("Fatal error launching Meridian")
        if not args.headless:
            _show_fatal_error(f"Meridian failed to start:\n{exc}\n\nLog: {data_dir / 'meridian-desktop.log'}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
