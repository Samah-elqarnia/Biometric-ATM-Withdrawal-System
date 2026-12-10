"""Seed fictional balances, an ATM and staff accounts for disposable databases.

No persons, images, credentials or real ATM secrets are generated. Staff
passwords come from ``SEED_STAFF_PASSWORD`` and are only ever stored hashed;
without it the script seeds nothing and says so. ``SEED_ATM_ID`` fixes the demo
ATM id so ``ATM_KEYS`` in the environment can reference the same device.
"""

import os
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from backend.app.database.connection import SessionLocal
from backend.app.models import Account, AtmDevice, User
from security.authentication.password_hashing import hash_password

STAFF = (
    ("agent1", "agent"), ("supervisor1", "supervisor"), ("auditor1", "auditor"),
    ("admin1", "admin"),
)


def main() -> None:
    password = os.getenv("SEED_STAFF_PASSWORD", "")
    with SessionLocal.begin() as db:
        atm = db.scalar(select(AtmDevice).where(AtmDevice.name == "DEMO-ATM"))
        if atm is None:
            atm = AtmDevice(
                id=os.getenv("SEED_ATM_ID", "").strip() or str(uuid4()),
                name="DEMO-ATM",
            )
            db.add(atm)
            db.flush()
        for account in db.scalars(select(Account)).all():
            if account.account_number.startswith("DEMO-"):
                account.balance = Decimal("5000.00")
                account.daily_limit = Decimal("2000.00")
        if len(password) < 12:
            print(
                "SEED_STAFF_PASSWORD (12+ characters) is not set: no staff accounts seeded."
            )
        else:
            for username, role in STAFF:
                if not db.scalar(select(User.id).where(User.username == username)):
                    db.add(User(
                        username=username, role=role,
                        password_hash=hash_password(password),
                    ))
            print("Fictional staff accounts ready: agent1, supervisor1, auditor1, admin1.")
        print(f"Demo ATM id (use in ATM_KEYS): {atm.id}")
    print("Fictional demo ATM and account balances ready.")


if __name__ == "__main__":
    main()
