"""Shared test setup: a throwaway database and two test users, configured before any src/
module reads the environment. Import this first in every test module."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

if "FITNESS_TEST_DB_DIR" not in os.environ:
    _tmp = tempfile.TemporaryDirectory()
    os.environ["FITNESS_TEST_DB_DIR"] = _tmp.name
    os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp.name) / 'test.db'}"

from src.accounts import hash_password  # noqa: E402

TEST_PASSWORD = "correct horse battery staple"
if "FITNESS_TEST_USERS" not in os.environ:
    os.environ["FITNESS_TEST_USERS"] = "1"
    _hash = hash_password(TEST_PASSWORD)
    os.environ["DASHBOARD_USERS"] = f"tester:{_hash},other:{_hash}"


def reset_tables(*tables: str) -> None:
    from src.database import get_connection, init_db

    init_db()
    with get_connection() as conn:
        for table in tables:
            conn.execute(f"DELETE FROM {table}")
