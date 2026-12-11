"""Promptfoo python assertion entry: makes the w07 package importable, then delegates to assertions.get_assert."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07.assertions import get_assert  # noqa: E402,F401
