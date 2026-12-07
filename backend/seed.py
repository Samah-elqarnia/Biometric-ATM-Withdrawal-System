"""Seed fictional balances and an ATM for disposable development databases.

No persons, images, credentials or real ATM secrets are generated.
"""

from decimal import Decimal

from sqlalchemy import select

from backend.app.database.connection import SessionLocal
from backend.app.models import Account, AtmDevice


def main() -> None:
    with SessionLocal.begin() as db:
        if not db.scalar(select(AtmDevice.id).where(AtmDevice.name == "DEMO-ATM")):
            db.add(AtmDevice(name="DEMO-ATM"))
        for account in db.scalars(select(Account)).all():
            if account.account_number.startswith("DEMO-"):
                account.balance = Decimal("5000.00")
                account.daily_limit = Decimal("2000.00")
    print("Fictional demo ATM and account balances ready.")


if __name__ == "__main__":
    main()
