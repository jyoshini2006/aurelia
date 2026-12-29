"""Pytest bootstrap for AURELIA.

The environment is redirected to a throwaway data directory BEFORE the app is
imported, so tests never touch the development database, uploads or versions.
"""
from __future__ import annotations

import os
import tempfile

_TEST_DATA_DIR = tempfile.mkdtemp(prefix="aurelia-pytest-")
os.environ["AURELIA_DATA_DIR"] = _TEST_DATA_DIR
os.environ["AURELIA_LOCAL_LLM_ENABLED"] = "false"
os.environ["AURELIA_LOG_LEVEL"] = "ERROR"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def test_data_dir() -> str:
    return _TEST_DATA_DIR
