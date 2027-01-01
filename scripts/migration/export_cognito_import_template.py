#!/usr/bin/env python3
"""Offline Cognito user-import CSV & identity-mapping SQL generator (zero password hash copying).

Reads an exported legacy user JSON list [{"user_id": "<uuid>", "email": "...", "email_verified": true}]
and generates:
1. A Cognito User Pool CSV import file with Cognito required headers and blank/reset-required state
   (never migrates password hashes; users sign in with Google IdP or complete email password reset).
2. A PostgreSQL seed template linking legacy user UUIDs cleanly via public.identity_mappings.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

COGNITO_CSV_HEADERS = [
    "cognito:username",
    "name",
    "given_name",
    "family_name",
    "middle_name",
    "nickname",
    "preferred_username",
    "profile",
    "picture",
    "website",
    "email",
    "email_verified",
    "gender",
    "birthdate",
    "zoneinfo",
    "locale",
    "phone_number",
    "phone_number_verified",
    "address",
    "updated_at",
    "cognito:mfa_enabled",
]


def generate_migration_artifacts(users_json_path: Path, output_dir: Path) -> tuple[Path, Path]:
    users = json.loads(users_json_path.read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "cognito_user_import.csv"
    sql_path = output_dir / "seed_identity_mappings.sql"

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COGNITO_CSV_HEADERS)
        writer.writeheader()
        for u in users:
            email = str(u["email"]).strip().lower()
            writer.writerow(
                {
                    "cognito:username": email,
                    "email": email,
                    "email_verified": "true" if u.get("email_verified", True) else "false",
                    "cognito:mfa_enabled": "false",
                }
            )

    lines = [
        "-- Generated identity reconciliation template.",
        "-- Replace <COGNITO_SUB> after Cognito User Pool import / first Google sign-in.",
        "BEGIN;",
    ]
    for u in users:
        legacy_id = str(u["user_id"]).strip()
        email = str(u["email"]).strip().lower()
        email_hash = hashlib.sha256(email.encode("utf-8")).hexdigest()
        lines.append(
            f"-- INSERT INTO public.identity_mappings (cognito_sub, legacy_user_id, email_sha256, migration_method) "
            f"VALUES ('<COGNITO_SUB>', '{legacy_id}', '{email_hash}', 'cognito_password_reset_import') ON CONFLICT DO NOTHING;"
        )
    lines.append("COMMIT;")
    sql_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path, sql_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare Cognito CSV import without password hash copying.")
    parser.add_argument("--input-json", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    csv_path, sql_path = generate_migration_artifacts(args.input_json, args.out_dir)
    print(f"Generated {csv_path} and {sql_path} (no password hashes included).")


if __name__ == "__main__":
    main()
