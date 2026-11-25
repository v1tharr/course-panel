import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mtg-test-")
os.environ.update(
    DEV_MODE="true",
    BOT_TOKEN="",
    ENCRYPTION_KEY="test-key-for-tests",
    DB_PATH=str(Path(_tmp) / "t.db"),
    STATIC_DIR=str(Path(_tmp) / "nostatic"),
    WORKER_INTERVAL_S="0.2",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
