#!/usr/bin/env python3
"""Run the labelled-snapshot evaluation. Usage: python scripts/validate_snapshots.py [directory] [--json]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from atlas.validation.harness import evaluate, to_markdown  # noqa: E402

d = next((a for a in sys.argv[1:] if not a.startswith("--")), str(Path(__file__).resolve().parent.parent / "tests" / "snapshots"))
rep = evaluate(d)
print(json.dumps({k: v for k, v in rep.items() if k != "results"}, indent=2, default=str) if "--json" in sys.argv else to_markdown(rep))
