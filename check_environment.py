#!/usr/bin/env python3
"""Check the K4 model configuration and local Ollama readiness without calling a model."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.config import MODEL_CONFIG
from src.llm_client import ModelNotInstalledError, OllamaUnavailableError, list_models
from src.metadata import build_metadata, write_metadata


ROOT = Path(__file__).resolve().parent
METADATA_PATH = ROOT / "logging" / "metadata.json"


def read_metadata(path: Path = METADATA_PATH) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        metadata = json.load(handle)
    if not isinstance(metadata, dict):
        raise ValueError("metadata.json root must be an object")
    return metadata


def metadata_matches_source(metadata: dict) -> bool:
    expected = build_metadata()
    return (
        metadata.get("cohort") == expected["cohort"]
        and metadata.get("policy_version") == expected["policy_version"]
        and metadata.get("model") == expected["model"]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Check local Ollama and K4 metadata consistency.")
    parser.add_argument("--write-metadata", action="store_true", help="regenerate logging/metadata.json from src/config.py")
    args = parser.parse_args()
    if args.write_metadata:
        write_metadata(METADATA_PATH)
        print(f"Wrote {METADATA_PATH.relative_to(ROOT)} from src/config.py")

    failed = False
    print(f"Python: {sys.version.split()[0]}")
    try:
        metadata = read_metadata()
        if metadata_matches_source(metadata):
            print("Metadata: valid JSON and matches src/config.py")
        else:
            failed = True
            print("Metadata: valid JSON but does not match src/config.py")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        failed = True
        print(f"Metadata: ERROR - {exc}")

    try:
        models = list_models()
        if MODEL_CONFIG["name"] in models:
            print(f"Ollama: reachable; required model {MODEL_CONFIG['name']} is installed")
        else:
            failed = True
            print(f"Ollama: reachable; required model is missing. Run: ollama pull {MODEL_CONFIG['name']}")
    except OllamaUnavailableError as exc:
        failed = True
        print(f"Ollama: ERROR - {exc}")
    except ModelNotInstalledError as exc:  # defensive; list_models currently does not raise this
        failed = True
        print(f"Ollama: ERROR - {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
