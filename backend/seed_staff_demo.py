"""Provision the ten fictional demo employees for the five demo companies.

Idempotent by default: re-running creates no duplicates, preserves existing
employee identities/memberships and never rotates already configured company
access codes or passwords. Use ``--rotate`` for an intentional credential
rotation: the script generates fresh simplified demo credentials, updates the
database hashes to match, and writes them once to a local ignored JSON file.

Local-only formats:
  * company access code: 8 numeric digits (unique per company)
  * employee password: 5 English letters + 3 digits (unique per employee)
  * employee email: short mock ``firstname.<company-identifier>@gmail.com``
    string (fictional identity only; not a real Gmail account, never verified
    or deliverable, and the application never emails these addresses)

Credentials are never printed by this script. Never commit the generated file.

    python seed_staff_demo.py
    python seed_staff_demo.py --credentials-file /demo/demo-staff-credentials.json
    python seed_staff_demo.py --rotate
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict

from app.company_access import is_valid_demo_company_access_code
from app.database import SessionLocal
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_staff_seed import (
    DEMO_EMPLOYEES,
    build_credentials_document,
    employee_email,
    is_valid_demo_employee_email,
    is_valid_demo_password,
    seed_demo_staff,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CREDENTIALS_FILE = REPO_ROOT / "deploy" / "demo-staff-credentials.json"


def _validate_credentials_document(data: Any) -> None:
    """Validates structure, formats and uniqueness without exposing values."""
    if not isinstance(data, dict):
        raise ValueError("Demo credentials file must contain a JSON object.")
    companies = data.get("companies")
    employees = data.get("employees")
    if not isinstance(companies, dict) or not isinstance(employees, dict):
        raise ValueError("Credentials file needs companies and employees objects.")

    codes: list[str] = []
    for slug, spec in DEMO_CATALOGUE.items():
        entry = companies.get(slug)
        if not isinstance(entry, dict):
            raise ValueError(f"Missing company entry for {slug}.")
        if entry.get("name") != spec["name"]:
            raise ValueError(f"Company name mismatch for {slug}.")
        code = entry.get("access_code")
        if not is_valid_demo_company_access_code(code):
            raise ValueError(f"Access code for {slug} must be exactly 8 digits.")
        codes.append(code)
    if len(set(codes)) != len(codes):
        raise ValueError("Company access codes must be unique.")

    passwords: list[str] = []
    for slug, local_part, display_name, role in DEMO_EMPLOYEES:
        email = employee_email(local_part, slug)
        if not is_valid_demo_employee_email(email):
            raise ValueError(f"Generated demo email format is invalid for {display_name}.")
        entry = employees.get(email)
        if not isinstance(entry, dict):
            raise ValueError(f"Missing employee entry for {display_name}.")
        if (
            not is_valid_demo_employee_email(entry.get("email"))
            or entry.get("email") != email
        ):
            raise ValueError(f"Employee email mismatch for {display_name}.")
        if entry.get("full_name") != display_name or entry.get("role") != role:
            raise ValueError(f"Employee identity mismatch for {display_name}.")
        if entry.get("company_slug") != slug:
            raise ValueError(f"Employee company mismatch for {display_name}.")
        password = entry.get("password")
        if not is_valid_demo_password(password):
            raise ValueError(
                f"Password for {display_name} must be five letters followed by three digits."
            )
        passwords.append(password)
    if len(set(passwords)) != len(passwords):
        raise ValueError("Employee passwords must be unique.")


def _load_credentials(path: Path) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    try:
        _validate_credentials_document(data)
    except ValueError as exc:
        raise SystemExit(
            f"Invalid or outdated demo credentials file ({path}): {exc} "
            "Run this command with --rotate to regenerate it intentionally."
        ) from exc
    return data


def _write_credentials(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), delete=False
    ) as handle:
        handle.write(payload)
        temporary_path = Path(handle.name)
    temporary_path.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _print_summary(summary: Dict[str, int], path: Path) -> None:
    print(
        "Demo staff seed complete: "
        f"{summary['companies']} demo companies, "
        f"{summary['employees_created']} employees created, "
        f"{summary['employees_existing']} already existed, "
        f"{summary['memberships_created']} memberships created, "
        f"{summary['access_codes_configured']} access codes configured, "
        f"{summary['access_codes_rotated']} access codes rotated, "
        f"{summary['passwords_rotated']} passwords rotated, "
        f"{summary['emails_updated']} emails updated."
    )
    print(f"Credentials handoff file: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--credentials-file",
        type=Path,
        default=DEFAULT_CREDENTIALS_FILE,
        help="Local ignored JSON file holding generated demo credentials.",
    )
    parser.add_argument(
        "--rotate",
        action="store_true",
        help=(
            "Intentionally generate fresh simplified demo credentials and "
            "update the existing demo employee/company hashes to match."
        ),
    )
    args = parser.parse_args()

    credentials_path: Path = args.credentials_file
    write_credentials = False
    if args.rotate:
        credentials = build_credentials_document()
        _validate_credentials_document(credentials)
        rotate = True
        write_credentials = True
    elif credentials_path.exists():
        credentials = _load_credentials(credentials_path)
        rotate = False
    else:
        credentials = build_credentials_document()
        _validate_credentials_document(credentials)
        rotate = False
        write_credentials = True

    db = SessionLocal()
    try:
        summary = seed_demo_staff(db, credentials, rotate_credentials=rotate)
    finally:
        db.close()

    if write_credentials:
        _write_credentials(credentials_path, credentials)
    _print_summary(summary, credentials_path)


if __name__ == "__main__":
    main()
