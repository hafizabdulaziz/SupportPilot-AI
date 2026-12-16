"""Run the backend test suite against a disposable local PostgreSQL container.

Usage (from backend/)::

    python scripts/run_postgres_tests.py -q
    python scripts/run_postgres_tests.py tests/test_support.py -q

The script creates one uniquely named ``postgres:16-alpine`` container with an
ephemeral loopback port and a random password, points the test session at its
``supportpilot_test_*`` database, and removes only that container in a
``finally`` block. Existing containers, databases and volumes are never
touched. The pytest bootstrap applies Alembic migrations; tests never run
``create_all`` for PostgreSQL.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
import uuid
from pathlib import Path

import psycopg2

BACKEND_ROOT = Path(__file__).resolve().parents[1]
IMAGE = os.environ.get("SUPPORTPILOT_TEST_POSTGRES_IMAGE", "postgres:16-alpine")
USER = "supportpilot_test"


def _run(args: list[str], *, check: bool = True, capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        check=check,
        capture_output=capture,
        text=True,
    )


def _docker(args: list[str], *, check: bool = True, capture: bool = True):
    return _run(["docker", *args], check=check, capture=capture)


def _require_local_image() -> None:
    result = _docker(["image", "inspect", IMAGE], check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"Local Docker image {IMAGE!r} is not available. "
            "Pull it explicitly before running PostgreSQL integration tests."
        )


def _wait_for_postgres(port: int, database: str, password: str, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            connection = psycopg2.connect(
                host="127.0.0.1",
                port=port,
                user=USER,
                password=password,
                dbname=database,
                connect_timeout=2,
            )
            connection.close()
            return
        except Exception as exc:  # container may still be initializing
            last_error = exc
            time.sleep(1.0)
    raise RuntimeError("Disposable PostgreSQL test container did not become ready.") from last_error


def _mapped_port(container_name: str) -> int:
    result = _docker(["port", container_name, "5432/tcp"])
    line = (result.stdout or "").strip().splitlines()[0]
    # Example: 127.0.0.1:54321
    return int(line.rsplit(":", 1)[1])


def main(argv: list[str]) -> int:
    _require_local_image()
    suffix = uuid.uuid4().hex[:10]
    container_name = f"supportpilot-test-pg-{suffix}"
    database = f"supportpilot_test_{suffix}"
    password = secrets.token_urlsafe(24)
    created = False
    try:
        # Mark as created before ``docker run`` so any partially created
        # uniquely named container is still removed by the finally block.
        created = True
        _docker(
            [
                "run",
                "-d",
                "--name",
                container_name,
                "-e",
                f"POSTGRES_USER={USER}",
                "-e",
                f"POSTGRES_PASSWORD={password}",
                "-e",
                f"POSTGRES_DB={database}",
                "-p",
                "127.0.0.1::5432",
                IMAGE,
            ]
        )
        port = _mapped_port(container_name)
        _wait_for_postgres(port, database, password)

        env = os.environ.copy()
        env["SUPPORTPILOT_TEST_POSTGRES_URL"] = (
            f"postgresql+psycopg2://{USER}:{password}@127.0.0.1:{port}/{database}"
        )
        pytest_args = argv or ["-q"]
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", *pytest_args],
            cwd=str(BACKEND_ROOT),
            env=env,
        )
        return int(completed.returncode)
    finally:
        if created:
            _docker(["rm", "-f", container_name], check=False, capture=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
