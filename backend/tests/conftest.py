"""Shared pytest setup.

Run from the backend folder:  python -m pytest tests -q
"""
import os
import sys

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_DIR = os.path.dirname(BACKEND_DIR)
TEST_DOCS_DIR = os.path.join(REPO_DIR, "test-docs")
GOLDEN_PATH = os.path.join(BACKEND_DIR, "evals", "datasets", "extraction_golden.jsonl")

if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture(autouse=True)
def _no_simulated_latency(monkeypatch):
    """indian_banking sleeps to imitate slow bureau APIs; tests don't need that."""
    import services.indian_banking as banking

    async def _instant(*_args, **_kwargs):
        return None

    monkeypatch.setattr(banking, "_delay", _instant)
