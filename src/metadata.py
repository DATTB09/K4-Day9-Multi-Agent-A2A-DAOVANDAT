"""Build metadata from the central configuration to avoid configuration drift."""

from __future__ import annotations

import json
import platform
from pathlib import Path

from src.config import COHORT, MODEL_CONFIG, POLICY_VERSION


REPOSITORY_NAME = "K4-Day9-Multi-Agent-A2A-DAOVANDAT"


def build_metadata() -> dict:
    return {
        "cohort": COHORT,
        "repository": REPOSITORY_NAME,
        "policy_version": POLICY_VERSION,
        "model": dict(MODEL_CONFIG),
        "framework": "custom-python",
        "runtime": {"python_version": platform.python_version()},
        "tools": ["Ollama local HTTP API", "Python standard library (urllib)"],
    }


def write_metadata(path: Path) -> None:
    """Write reproducible metadata generated from this module's source constants."""
    path.write_text(json.dumps(build_metadata(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
