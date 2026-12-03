"""A tényleges konzolkimenet ellenőrzése elkülönített Python-folyamatban."""

from pathlib import Path
import re
import subprocess
import sys


def test_console_logging_with_uvicorn_is_formatted_and_not_duplicated():
    """Uvicorn mellett is látszódjon az INFO és ERROR, a DEBUG maradjon rejtve."""
    script = """
import logging
import logging.config
from uvicorn.config import LOGGING_CONFIG
from backend.logging_config import configure_logging

logging.config.dictConfig(LOGGING_CONFIG)
configure_logging()
configure_logging()
logger = logging.getLogger('backend.api.subjects')
logger.info('Sikeres tesztmentés.')
logger.error('Teszt adatbázishiba.')
logger.debug('Rejtett részlet.')
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )

    lines = result.stderr.splitlines()
    assert result.stdout == ""
    assert len(lines) == 2
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} "
        r"\| INFO \| backend\.api\.subjects \| Sikeres tesztmentés\.",
        lines[0],
    )
    assert lines[1].endswith("| ERROR | backend.api.subjects | Teszt adatbázishiba.")
