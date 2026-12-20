"""Provision the six demo accounts. Only run from a trusted administrator machine."""

import json
import secrets
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import Profile, Role, UserRole
from app.settings import AdminSettings

CREDENTIALS = Path(__file__).resolve().parents[1] / ".private" / "demo-credentials.json"


class ProvisioningError(Exception):
    """Only static explanations are safe to show."""


def credentials(path: Path) -> dict:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        # Persist before calling Auth so interrupted runs can resume without resets.
        batch = {
            "marker": str(uuid4()),
            "accounts": {
                role.value: {
                    "email": f"packproof.{role.value.replace('_', '-')}@example.com",
                    "password": secrets.token_urlsafe(24) + "aB3!",
                }
                for role in Role
            },
        }
        with path.open("x", encoding="utf-8") as file:
            path.chmod(0o600)
            json.dump(batch, file, indent=2)
    data = json.loads(path.read_text(encoding="utf-8"))
    UUID(data["marker"])
    if set(data["accounts"]) != set(Role):
        raise ProvisioningError("Unexpected local account set.")
    return data


def existing_accounts(client: httpx.Client, emails: set[str]) -> dict:
    found = {}
    page = 1
    while True:
        response = client.get("admin/users", params={"page": page, "per_page": 100})
        response.raise_for_status()
        users = response.json()["users"]
        for user in users:
            if user.get("email") in emails:
                found[user["email"]] = user
        if len(users) < 100 or len(found) == len(emails):
            return found
        page += 1


def provision(client: httpx.Client, engine: Engine, batch: dict) -> tuple[int, int]:
    accounts = batch["accounts"]
    existing = existing_accounts(client, {a["email"] for a in accounts.values()})
    identities = {}
    for role in Role:
        account = accounts[role]
        email = account["email"]
        marker = f"{batch['marker']}:{role.value}"
        user = existing.get(email)
        if user is None:
            response = client.post(
                "admin/users",
                json={
                    "email": email,
                    "password": account["password"],
                    "email_confirm": True,
                    "app_metadata": {"packproof_demo": marker},
                },
            )
            response.raise_for_status()
            user = response.json()
        # Never adopt a pre-registered address or a user-editable metadata claim.
        if (
            user.get("email") != email
            or not user.get("email_confirmed_at")
            or user.get("app_metadata", {}).get("packproof_demo") != marker
        ):
            raise ProvisioningError("Account ownership or confirmation mismatch.")
        identities[role] = UUID(user["id"])

    if len(set(identities.values())) != len(Role):
        raise ProvisioningError("Expected one distinct account per role.")
    with Session(engine) as session, session.begin():
        for role, user_id in identities.items():
            profile = session.get(Profile, user_id)
            if profile is None:
                name = role.value.replace("_", " ").title()
                session.add(Profile(user_id=user_id, display_name=name))
                session.flush()
                session.add(UserRole(user_id=user_id, role=role))
            else:
                mapping = session.get(UserRole, user_id)
                if not profile.active or not mapping or mapping.role != role:
                    raise ProvisioningError("Existing profile requires admin review.")
    return len(Role) - len(existing), len(existing)


def main() -> int:
    try:
        settings = AdminSettings()
        with httpx.Client(
            base_url=settings.issuer + "/",
            headers={"apikey": settings.supabase_secret_key.get_secret_value()},
            timeout=15,
        ) as client:
            created, retained = provision(
                client, get_engine(), credentials(CREDENTIALS)
            )
        print(f"Created {created}, retained {retained}. Six role mappings verified.")
        return 0
    except ProvisioningError as exc:
        print(f"Provisioning stopped. {exc}")
    except httpx.HTTPStatusError as exc:
        print(f"Auth request failed (HTTP {exc.response.status_code}).")
    except Exception as exc:
        # Driver, HTTP and settings errors can contain private data.
        print(f"Provisioning stopped ({type(exc).__name__}).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
