"""Helyi PostgreSQL, FastAPI és Streamlit indítása és szabályos leállítása."""

import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent


def stop_process(process: subprocess.Popen) -> None:
    """Állítsd le a saját gyermekfolyamatot és annak fejlesztői alfolyamatait."""
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def main() -> int:
    """Indítsd a helyi rendszert; Ctrl+C után őrizd meg az adatbázis adatait."""
    if not (ROOT / ".env").exists():
        print("Előbb futtasd: mise run setup", file=sys.stderr)
        return 1
    lock = (ROOT / ".start.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        print("A projekt indítószkriptje már fut.", file=sys.stderr)
        return 1
    def request_shutdown(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, request_shutdown)
    processes = []
    database_started = False
    try:
        subprocess.run(
            ["docker", "compose", "up", "-d", "--wait"], cwd=ROOT, check=True
        )
        database_started = True
        commands = [
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--reload",
             "--host", "127.0.0.1", "--port", "8000"],
            [sys.executable, "-m", "streamlit", "run", "frontend/app.py",
             "--server.address", "127.0.0.1", "--server.port", "8501",
             "--server.headless", "true"],
        ]
        for command in commands:
            processes.append(subprocess.Popen(command, cwd=ROOT, start_new_session=True))
        print("Frontend: http://127.0.0.1:8501 | API: http://127.0.0.1:8000/docs", flush=True)
        print("Leállítás: Ctrl+C. Az adatbázis adatai megmaradnak.", flush=True)
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        print("Egy alkalmazásfolyamat leállt; a többit is leállítom.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Indítás sikertelen: {type(error).__name__}", file=sys.stderr)
        return 1
    finally:
        # A mise is továbbíthatja a Ctrl+C-t; a takarítást ne szakítsa félbe.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        for process in reversed(processes):
            stop_process(process)
        if database_started:
            subprocess.run(["docker", "compose", "stop", "db"], cwd=ROOT, check=False)
        lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
