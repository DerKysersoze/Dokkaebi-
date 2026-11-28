"""Create a user and print their token (dev convenience) — or promote an existing one.

    python scripts/seed.py [username] [--admin]

`--admin` marks the workspace as administrator (users.is_admin): it may write
deployment-level settings in the Admin console and act across workspaces.
Passing `--admin` for a user that already EXISTS promotes them instead of failing.
"""

import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sqlalchemy import select  # noqa: E402

from core import models as m  # noqa: E402
from core import service  # noqa: E402
from core.db import Base, SessionLocal, engine  # noqa: E402

Base.metadata.create_all(engine)

args = sys.argv[1:]
make_admin = "--admin" in args
names = [a for a in args if a != "--admin"]
username = names[0] if names else "alice"

with SessionLocal() as db:
    existing = db.scalar(select(m.User).where(m.User.username == username.strip().lower()))
    if existing is not None and make_admin:
        existing.is_admin = True
        db.commit()
        print(f"user  : {existing.username}")
        print("admin : already exists — promoted ✓")
        sys.exit(0)
    try:
        user, token = service.create_user(db, username)
    except service.ServiceError as e:
        sys.exit(str(e))
    if make_admin:
        user.is_admin = True
    db.commit()

print(f"user : {user.username}")
print(f"id   : {user.id}")
if make_admin:
    print("admin  : ✓ (deployment-level settings unlocked in the Admin console)")
print(f"token: {token}")
print("\nUse it as:  curl -H 'X-Dokkaebi-Token: <token>' ...")
