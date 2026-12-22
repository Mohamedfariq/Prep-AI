"""Hybrid Recommender runtime helpers & path wiring."""
from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[4])
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)
