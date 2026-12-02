import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "worker")]
os.environ.setdefault("DATA_DIR", "/tmp/kubechron-test-data")
