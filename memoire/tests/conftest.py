"""Aides aux tests de la mémoire : insertion du src dans sys.path."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
