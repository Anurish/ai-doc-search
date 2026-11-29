from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.main import app


def test_password_hash_and_verification() -> None:
    password_hash = hash_password("a-secure-test-password")

    assert verify_password("a-secure-test-password", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_access_token_contains_valid_subject() -> None:
    user_id = uuid4()
    token = create_access_token(user_id)

    assert isinstance(token, str)
    assert decode_access_token(token) == user_id


def test_register_login_create_tenant_flow() -> None:
    suffix = uuid4().hex
    email = f"phase3-{suffix}@example.com"
    password = "a-secure-test-password"

    with TestClient(app) as client:
        register = client.post(
            "/auth/register",
            json={
                "email": email,
                "display_name": "Phase 3 Test",
                "password": password,
            },
        )
        assert register.status_code == 201
        user_id = register.json()["id"]

        login = client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        me = client.get("/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["id"] == user_id

        organization = client.post(
            "/organizations",
            headers=headers,
            json={"name": "Phase 3 Org", "slug": f"phase3-org-{suffix}"},
        )
        assert organization.status_code == 201
        organization_id = organization.json()["id"]

        workspace = client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "Phase 3 Workspace", "slug": f"phase3-workspace-{suffix}"},
        )
        assert workspace.status_code == 201
        assert workspace.json()["organization_id"] == organization_id


def test_protected_routes_require_a_valid_bearer_token() -> None:
    with TestClient(app) as client:
        me = client.get("/auth/me")
        invalid = client.get(
            "/auth/me",
            headers={"Authorization": "Bearer definitely-invalid"},
        )
        organizations = client.get("/organizations")

    assert me.status_code == 401
    assert invalid.status_code == 401
    assert organizations.status_code == 401


def test_duplicate_registration_and_bad_login_are_rejected() -> None:
    suffix = uuid4().hex
    email = f"duplicate-{suffix}@example.com"
    password = "a-secure-test-password"

    with TestClient(app) as client:
        first = client.post(
            "/auth/register",
            json={
                "email": email,
                "display_name": "Duplicate Test",
                "password": password,
            },
        )
        duplicate = client.post(
            "/auth/register",
            json={
                "email": email,
                "display_name": "Duplicate Test",
                "password": password,
            },
        )
        bad_login = client.post(
            "/auth/login",
            json={"email": email, "password": "wrong-password"},
        )

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert bad_login.status_code == 401


def test_tenant_isolation_blocks_cross_tenant_workspace_access() -> None:
    suffix = uuid4().hex

    with TestClient(app) as client:
        owners = []
        organization_ids = []

        for label in ("owner-a", "owner-b"):
            password = "a-secure-test-password"
            email = f"{label}-{suffix}@example.com"
            registered = client.post(
                "/auth/register",
                json={"email": email, "display_name": label, "password": password},
            )
            assert registered.status_code == 201

            login = client.post(
                "/auth/login",
                json={"email": email, "password": password},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            owners.append(headers)

            organization = client.post(
                "/organizations",
                headers=headers,
                json={"name": f"{label} Org", "slug": f"{label}-{suffix}"},
            )
            assert organization.status_code == 201
            organization_ids.append(organization.json()["id"])

        cross_tenant_create = client.post(
            f"/organizations/{organization_ids[1]}/workspaces",
            headers=owners[0],
            json={"name": "Unauthorized", "slug": f"unauthorized-{suffix}"},
        )
        cross_tenant_list = client.get(
            f"/organizations/{organization_ids[1]}/workspaces",
            headers=owners[0],
        )
        own_list = client.get(
            f"/organizations/{organization_ids[0]}/workspaces",
            headers=owners[0],
        )

    assert cross_tenant_create.status_code == 403
    assert cross_tenant_list.status_code == 403
    assert own_list.status_code == 200


def test_duplicate_workspace_slug_is_rejected() -> None:
    suffix = uuid4().hex
    password = "a-secure-test-password"
    email = f"workspace-duplicate-{suffix}@example.com"

    with TestClient(app) as client:
        registered = client.post(
            "/auth/register",
            json={"email": email, "display_name": "Workspace Test", "password": password},
        )
        assert registered.status_code == 201

        login = client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        organization = client.post(
            "/organizations",
            headers=headers,
            json={"name": "Workspace Org", "slug": f"workspace-org-{suffix}"},
        )
        organization_id = organization.json()["id"]

        first = client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "First Workspace", "slug": f"same-workspace-{suffix}"},
        )
        duplicate = client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "Duplicate Workspace", "slug": f"same-workspace-{suffix}"},
        )

    assert first.status_code == 201
    assert duplicate.status_code == 409
