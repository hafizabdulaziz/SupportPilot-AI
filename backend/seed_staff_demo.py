"""Provision the ten fictional demo employees for the five demo companies.

Idempotent: re-running creates no duplicates and never rotates an already
configured company access code. Credentials are generated once into a local
ignored JSON file (default ``deploy/demo-staff-credentials.json``); they are
never printed by this script.

    python seed_staff_demo.py
    python seed_staff_demo.py --credentials-file /demo/demo-staff-credentials.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict

from app.database import SessionLocal
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_staff_seed import DEMO_EMPLOYEES, employee_email, seed_demo_staff

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CREDENTIALS_FILE = REPO_ROOT / "deploy" / "demo-staff-credentials.json"


def _load_or_create_credentials(path: Path) -> Dict[str, Any]:
    import secrets

    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Demo credentials file must contain a JSON object.")
    else:
        data = {}

    companies = data.setdefault("companies", {})
    employees = data.setdefault("employees", {})
    changed = not path.exists()

    for slug in DEMO_CATALOGUE:
        entry = companies.setdefault(slug, {})
        if not entry.get("access_code"):
            entry["access_code"] = secrets.token_urlsafe(24)
            changed = True
    for _slug, local_part, _name, _role in DEMO_EMPLOYEES:
        email = employee_email(local_part)
        entry = employees.setdefault(email, {})
        if not entry.get("password"):
            entry["password"] = secrets.token_urlsafe(24)
            changed = True

    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--credentials-file",
        type=Path,
        default=DEFAULT_CREDENTIALS_FILE,
        help="Local ignored JSON file holding generated demo credentials.",
    )
    args = parser.parse_args()

    credentials = _load_or_create_credentials(args.credentials_file)
    db = SessionLocal()
    try:
        summary = seed_demo_staff(db, credentials)
    finally:
        db.close()

    print(
        "Demo staff seed complete: "
        f"{summary['companies']} demo companies, "
        f"{summary['employees_created']} employees created, "
        f"{summary['employees_existing']} already existed, "
        f"{summary['memberships_created']} memberships created, "
        f"{summary['access_codes_configured']} access codes configured."
    )
    print(f"Credentials handoff file: {args.credentials_file}")


if __name__ == "__main__":
    main()
