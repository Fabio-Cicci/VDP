"""python -m app.admin cliente@esempio.it  ->  invito per un nuovo cliente."""
import os
import secrets
import sys

from . import auth, db


def create_invite(email: str) -> str:
    token = secrets.token_urlsafe(32)
    with db.tx("AUTH") as q:
        q("INSERT INTO invitations(token_hash,email,expires_at) VALUES (%s,%s,now()+interval '7 days')",
          (auth.token_hash(token), email.strip().lower()))
    return f"{os.environ.get('BASE_URL', 'http://localhost:8000')}/#invite={token}"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(create_invite(sys.argv[1]))
