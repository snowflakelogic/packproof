import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Profile, Role, UserRole
from app.provision import ProvisioningError, credentials, provision


def test_provision_restarts_and_preserves_accounts(tmp_path, engine):
    path = tmp_path / "demo.json"
    batch = credentials(path)
    assert len({a["password"] for a in batch["accounts"].values()}) == 6
    users = []

    def admin(request):
        assert request.url.path == "/admin/users"
        if request.method == "POST":
            data = json.loads(request.content)
            assert data["email_confirm"] is True
            user = {
                "id": str(uuid4()),
                "email": data["email"],
                "app_metadata": data["app_metadata"],
                "email_confirmed_at": "confirmed",
            }
            users.append(user)
            return httpx.Response(200, json=user)
        return httpx.Response(200, json={"users": users})

    with httpx.Client(
        base_url="https://example.invalid", transport=httpx.MockTransport(admin)
    ) as client:
        assert provision(client, engine, batch) == (6, 0)
        assert provision(client, engine, credentials(path)) == (0, 6)
        assert len(users) == 6
        with Session(engine) as session, session.begin():
            assert set(session.scalars(select(UserRole.role))) == set(Role)
            profile = session.scalar(select(Profile))
            profile.active = False
        with pytest.raises(ProvisioningError, match="admin review"):
            provision(client, engine, batch)


def test_never_adopt_pre_registered_email(tmp_path, engine):
    batch = credentials(tmp_path / "demo.json")

    def admin(request):
        assert request.method == "GET"
        return httpx.Response(
            200,
            json={
                "users": [
                    {
                        "id": str(uuid4()),
                        "email": batch["accounts"]["designer"]["email"],
                        "email_confirmed_at": "confirmed",
                        "user_metadata": {
                            "packproof_demo": batch["marker"] + ":designer"
                        },
                    }
                ]
            },
        )

    with httpx.Client(
        base_url="https://example.invalid", transport=httpx.MockTransport(admin)
    ) as client:
        with pytest.raises(ProvisioningError, match="ownership"):
            provision(client, engine, batch)
    with Session(engine) as session:
        assert session.scalar(select(Profile)) is None
