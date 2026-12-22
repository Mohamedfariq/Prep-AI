"""Smart Prep / HireAdapt Hybrid ML package."""
from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
_BACKEND_DIR = str(Path(__file__).resolve().parents[1] / "backend")
for _p in (_REPO_ROOT, _BACKEND_DIR):
    if _p not in sys.path:
        sys.path.append(_p)
