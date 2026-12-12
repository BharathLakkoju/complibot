"""S3 connection failures map to ServiceUnavailable (LocalStack down is legitimate)."""

from __future__ import annotations

import pytest
from botocore.exceptions import EndpointConnectionError
from complibot.config import Settings
from complibot.exceptions import ServiceUnavailable
from complibot.services import aws as aws_service


@pytest.mark.asyncio
async def test_ensure_bucket_endpoint_down(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeS3:
        async def head_bucket(self, **_kwargs: object) -> None:
            raise EndpointConnectionError(endpoint_url="http://localhost:4566")

        async def __aenter__(self) -> _FakeS3:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

    class _FakeSession:
        def client(self, *_a: object, **_k: object) -> _FakeS3:
            return _FakeS3()

    monkeypatch.setattr(aws_service.aioboto3, "Session", lambda: _FakeSession())
    settings = Settings(aws_endpoint_url="http://localhost:4566")
    with pytest.raises(ServiceUnavailable, match="unavailable"):
        await aws_service.ensure_bucket(settings)


@pytest.mark.asyncio
async def test_paste_survives_storage_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    from httpx import ASGITransport, AsyncClient

    from complibot.main import app

    async def boom(*_a: object, **_k: object) -> None:
        raise ServiceUnavailable("Document storage is unavailable.")

    monkeypatch.setattr("complibot.routers.documents.maybe_ensure_documents_bucket", boom)
    monkeypatch.setattr("complibot.routers.documents.put_object_bytes", boom)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post(
            "/v1/auth/register",
            json={"email": "s3down@example.com", "password": "securepass1"},
        )
        token = login.json()["accessToken"]
        headers = {"Authorization": f"Bearer {token}"}
        project = await client.post(
            "/v1/projects",
            headers=headers,
            json={"name": "Docs", "frameworkCodes": ["GDPR"]},
        )
        project_id = project.json()["id"]
        pasted = await client.post(
            f"/v1/projects/{project_id}/documents/paste",
            headers=headers,
            json={"title": "policy", "text": "documented instructions and encryption"},
        )
        assert pasted.status_code == 200
        assert pasted.json()["status"] == "parsed"
