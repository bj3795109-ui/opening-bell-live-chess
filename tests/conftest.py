import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("AUTH_SECRET", "test-secret-test-secret-test-secret")
os.environ["ENABLE_PLAY_ROOMS"] = "1"

import pytest  # noqa: E402

from services.engine import find_engine  # noqa: E402

needs_engine = pytest.mark.skipif(find_engine() is None and shutil.which("stockfish") is None, reason="Stockfish not installed")
