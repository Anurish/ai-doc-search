from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.main import app


def sample_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    content = BytesIO()
    writer.write(content)
    return content.getvalue()


def create_user_org_workspace(client: TestClient, suffix: str) -> tuple[dict[str, str], str, str]:
    password = "a-secure-test-password"
    email = f"phase4-{suffix}@example.com"

    registered = client.post(
        "/auth/register",
        json={"email": email, "display_name": "Phase 4 Test", "password": password},
    )
    assert registered.status_code == 201

    login = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    organization = client.post(
        "/organizations",
        headers=headers,
        json={"name": "Phase 4 Org", "slug": f"phase4-org-{suffix}"},
    )
    assert organization.status_code == 201
    organization_id = organization.json()["id"]

    workspace = client.post(
        f"/organizations/{organization_id}/workspaces",
        headers=headers,
        json={"name": "Phase 4 Workspace", "slug": f"phase4-workspace-{suffix}"},
    )
    assert workspace.status_code == 201
    workspace_id = workspace.json()["id"]

    return headers, organization_id, workspace_id


def test_document_upload_list_download_delete_round_trip() -> None:
    suffix = uuid4().hex

    with TestClient(app) as client:
        headers, organization_id, workspace_id = create_user_org_workspace(client, suffix)
        base = (
            f"/organizations/{organization_id}/workspaces/"
            f"{workspace_id}/documents"
        )
        content = sample_pdf()

        upload = client.post(
            base,
            headers=headers,
            files={"file": ("sample.txt", content, "text/plain")},
        )
        assert upload.status_code == 415

        mislabeled = client.post(
            base,
            headers=headers,
            files={"file": ("invalid.pdf", b"this is text", "application/pdf")},
        )
        assert mislabeled.status_code == 415

        upload = client.post(
            base,
            headers=headers,
            files={"file": ("sample.pdf", content, "application/pdf")},
        )
        assert upload.status_code == 201
        document = upload.json()
        document_id = document["id"]

        assert document["sha256"] == __import__("hashlib").sha256(content).hexdigest()
        assert document["byte_size"] == len(content)

        listing = client.get(base, headers=headers)
        assert listing.status_code == 200
        assert any(item["id"] == document_id for item in listing.json())

        download = client.get(f"{base}/{document_id}", headers=headers)
        assert download.status_code == 200
        assert download.content == content

        deleted = client.delete(f"{base}/{document_id}", headers=headers)
        assert deleted.status_code == 204

        missing = client.get(f"{base}/{document_id}", headers=headers)
        assert missing.status_code == 404


def test_cross_workspace_document_access_is_denied() -> None:
    suffix = uuid4().hex

    with TestClient(app) as client:
        first_headers, first_org, first_workspace = create_user_org_workspace(
            client,
            f"{suffix}-a",
        )
        second_headers, second_org, second_workspace = create_user_org_workspace(
            client,
            f"{suffix}-b",
        )

        first_base = (
            f"/organizations/{first_org}/workspaces/{first_workspace}/documents"
        )
        upload = client.post(
            first_base,
            headers=first_headers,
            files={"file": ("private.pdf", sample_pdf(), "application/pdf")},
        )
        assert upload.status_code == 201
        document_id = upload.json()["id"]

        second_base = (
            f"/organizations/{second_org}/workspaces/{second_workspace}/documents"
        )
        cross_download = client.get(
            f"{second_base}/{document_id}",
            headers=second_headers,
        )
        cross_workspace_download = client.get(
            f"{second_base}/{document_id}",
            headers=first_headers,
        )

    assert cross_download.status_code == 404
    assert cross_workspace_download.status_code == 403


def test_ooxml_structure_and_expansion_limits(monkeypatch) -> None:
    from zipfile import ZipFile

    from app.ingestion import validation

    package = BytesIO()
    with ZipFile(package, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("word/document.xml", "<document />")
    content = package.getvalue()
    assert validation.matches_document_format(".docx", content)
    assert not validation.matches_document_format(".xlsx", content)
    monkeypatch.setattr(validation, "MAX_EXPANDED_SIZE", 10)
    assert not validation.matches_document_format(".docx", content)
