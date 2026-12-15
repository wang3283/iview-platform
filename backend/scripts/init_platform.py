"""Prepare a new iView installation.

Creates the database and tables, the MinIO buckets, the roles and the starter
dictionaries (microscopes, sample types, organs, target structures), and optionally
an administrator account and a read-only demo account. Safe to run more than once:
existing rows are left unchanged.

Usage (from the backend folder):
    python scripts/init_platform.py --admin-user admin
    python scripts/init_platform.py --admin-user admin --demo-user reviewer

Passwords are read from IVIEW_ADMIN_PASSWORD / IVIEW_DEMO_PASSWORD, or asked for.
"""
import argparse
import getpass
import json
import os
import sys

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_ROOT)
os.chdir(BACKEND_ROOT)

from models.mysql.dict_data import (  # noqa: E402
    DictMicroscope, DictOrgan, DictSampleType, DictTargetType,
)
from models.mysql.user import Role, User  # noqa: E402
from utils.database.mysql_db import SessionLocal, ensure_database_exists, init_tables  # noqa: E402

SEED_FILE = os.path.join(BACKEND_ROOT, "scripts", "seed_data.json")


def _password(env_name: str, label: str) -> str:
    value = (os.getenv(env_name) or "").strip()
    if value:
        return value
    first = getpass.getpass(f"Password for the {label} account: ")
    second = getpass.getpass("Repeat the password: ")
    if not first or first != second:
        sys.exit("Passwords are empty or do not match.")
    return first


def _seed(db, model, rows, key):
    added = 0
    for row in rows:
        if db.query(model).filter(getattr(model, key) == row[key]).first():
            continue
        values = dict(row)
        if hasattr(model, "name_zh") and "name_zh" not in values:
            values["name_zh"] = values.get("name_en") or values[key]
        if hasattr(model, "role_name_zh") and "role_name_zh" not in values:
            values["role_name_zh"] = values.get("role_name_en") or values[key]
        db.add(model(**values))
        added += 1
    return added


def _create_user(db, username: str, password: str, role: str) -> None:
    from services.user_admin_service import admin_create_user

    if db.query(User).filter(User.username == username).first():
        print(f"User '{username}' already exists; left unchanged.")
        return
    admin_create_user(db, username=username, password=password, role=role)
    print(f"Created user '{username}' with role '{role}'.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--admin-user", help="create an administrator with this user name")
    parser.add_argument("--demo-user", help="create a read-only demo account with this user name")
    parser.add_argument("--skip-minio", action="store_true", help="do not create MinIO buckets")
    args = parser.parse_args()

    ensure_database_exists()
    init_tables()
    print("Database tables are ready.")

    if not args.skip_minio:
        from utils.database.minio_db import ensure_buckets
        ensure_buckets()
        print("MinIO buckets are ready.")

    seed = json.load(open(SEED_FILE, encoding="utf-8"))
    db = SessionLocal()
    try:
        counts = {
            "roles": _seed(db, Role, seed["roles"], "role_code"),
            "microscopes": _seed(db, DictMicroscope, seed["microscopes"], "code"),
            "sample types": _seed(db, DictSampleType, seed["sample_types"], "code"),
            "organs": _seed(db, DictOrgan, seed["organs"], "code"),
            "target structures": _seed(db, DictTargetType, seed["target_types"], "code"),
        }
        db.commit()
        print("Added: " + ", ".join(f"{n} {k}" for k, n in counts.items()))

        if args.admin_user:
            _create_user(db, args.admin_user, _password("IVIEW_ADMIN_PASSWORD", "administrator"), "admin")
        if args.demo_user:
            _create_user(db, args.demo_user, _password("IVIEW_DEMO_PASSWORD", "demo"), "reviewer")
    finally:
        db.close()


if __name__ == "__main__":
    main()
