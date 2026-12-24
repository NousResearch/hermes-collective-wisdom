"""Desktop read-only preview of one exact published team skill version."""
# pylint: disable=missing-function-docstring,redefined-outer-name
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from test_install_review import Client

from hermes_wisdom_plugin.desktop_api import build_router

OWNER = {"profile_name": "default", "profile_home": "/tmp/home", "account_id": "account-a",
         "organization_id": "org-1", "base_url": "https://gateway.invalid"}


@pytest.fixture
def preview():
    client = Client()
    service = SimpleNamespace(
        client=client, calls=[],
        discovery_owner=lambda: {**OWNER, "installation_id": "installation-1"},
        access=lambda: {"state": "ready", "can_install": True, "can_publish": False},
        skill_detail=lambda skill_id: {
            "skill": {"id": skill_id, "slug": "managed-skill"},
            "latest_version_detail": {"version": {"version": 1, "state": "published"}},
        },
        ensure_installation=lambda: pytest.fail("browsing must not register a device"),
        install_plan=lambda *_args, **_kwargs: pytest.fail("preview must not plan an install"),
    )
    app = FastAPI()
    app.include_router(build_router(lambda: service), prefix="/wisdom")

    def get(path, **params):
        async def send():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                return await http.get(path, params=params)
        return asyncio.run(send())

    return service, client, get


def test_desktop_preview_returns_exact_verified_skill_md_and_file_list(preview):
    _service, client, get = preview
    response = get("/wisdom/catalog/skill-1/preview", version=1)
    assert response.status_code == 200
    data = response.json()
    expected = next(body.decode() for path, _mode, body in client.files if path == "SKILL.md")
    assert data["skill_id"] == "skill-1" and data["version"] == 1
    assert data["skill_md"] == expected and data["preview_complete"] is True
    assert data["content_hash"] == client.version_value["content_hash"]
    assert {row["path"]: row["size"] for row in data["files"]} == {
        path: len(body) for path, _mode, body in client.files}
    assert [call[0] for call in client.calls] == ["version", "content"]
    assert client.calls[1][2] == 1 and client.calls[1][3]["installation_id"] == "installation-1"


@pytest.mark.parametrize("owner_change", ["no_device", "no_install_scope"])
def test_desktop_preview_without_install_access_reads_no_package(preview, owner_change):
    service, client, get = preview
    if owner_change == "no_device":
        service.discovery_owner = lambda: dict(OWNER)
    else:
        service.access = lambda: {"state": "ready", "can_install": False, "can_publish": False}
    data = get("/wisdom/catalog/skill-1/preview", version=1).json()
    assert data["preview_complete"] is False and data["skill_md"] == "" and data["files"] == []
    assert data["unavailable"] == "File preview needs install access and a registered device."
    assert "\u2014" not in data["unavailable"]
    assert not client.calls


@pytest.mark.parametrize("latest", [None, {}, {"version": {}}, {"version": {"version": 2}},
                                    {"version": {"version": True}}, {"version": {"version": "1"}},
                                    {"version": {"version": 1, "state": "withdrawn"}}])
def test_desktop_preview_requires_current_published_detail_before_download(preview, latest):
    service, client, get = preview
    detail = {"skill": {"id": "skill-1", "latest_version": 1}}
    if latest is not None:
        detail["latest_version_detail"] = latest
    service.skill_detail = lambda _: detail
    response = get("/wisdom/catalog/skill-1/preview", version=1)
    assert response.status_code == 409 and "skill_md" not in response.text
    assert not client.calls


@pytest.mark.parametrize("value", [None, True, 1.0, "1"])
def test_desktop_preview_requires_exact_version_metadata_before_content(preview, value):
    _service, client, get = preview
    original = client.version

    def version(skill_id, number):
        selected = original(skill_id, number)
        if value is None:
            del selected.version["version"]
        else:
            selected.version["version"] = value
        return selected

    client.version = version
    response = get("/wisdom/catalog/skill-1/preview", version=1)
    assert response.status_code == 409 and "skill_md" not in response.text
    assert client.calls == [("version", "skill-1", 1)]


@pytest.mark.parametrize("tamper", ["content_hash", "version", "state", "skill"])
def test_desktop_preview_refuses_changed_or_mismatched_version(preview, tamper):
    _service, client, get = preview
    original = client.version
    if tamper == "content_hash":
        client.version_value["content_hash"] = "sha256:" + "f" * 64
    else:
        def version(skill_id, number):
            selected = original(skill_id, number)
            if tamper == "version":
                selected.version["version"] = number + 1
            elif tamper == "state":
                selected.version["state"] = "withdrawn"
            else:
                selected.skill["id"] = "skill-2"
            return selected
        client.version = version
    response = get("/wisdom/catalog/skill-1/preview", version=1)
    assert response.status_code == 409
    assert "skill_md" not in response.text


def test_desktop_preview_owner_change_during_read_discards_content(preview):
    service, _client, get = preview
    owners = iter([{**OWNER, "installation_id": "installation-1"},
                   {**OWNER, "account_id": "account-b", "installation_id": "installation-1"}])
    service.discovery_owner = lambda: next(owners)
    response = get("/wisdom/catalog/skill-1/preview", version=1)
    assert response.status_code == 401 and "skill_md" not in response.text


@pytest.mark.parametrize("params", [{}, {"version": 0}, {"version": "latest"},
                                    {"version": "1.0"}, {"version": "01"}, {"version": 2**53}])
def test_desktop_preview_requires_an_explicit_version(preview, params):
    _service, client, get = preview
    assert get("/wisdom/catalog/skill-1/preview", **params).status_code == 422
    assert not client.calls


def test_desktop_preview_refuses_a_different_catalog_identity(preview):
    service, client, get = preview
    service.skill_detail = lambda _id: {"skill": {"id": "skill-2", "slug": "other"}}
    assert get("/wisdom/catalog/skill-1/preview", version=1).status_code == 409
    assert not client.calls


def test_desktop_preview_withholds_oversized_skill_md_and_refuses_non_utf8(preview):
    from test_install_review import _content  # pylint: disable=import-outside-toplevel
    _service, client, get = preview
    original = list(client.files)
    for body, shown in ((b"x" * (256 * 1024 + 1), True), (b"\xff\xfe not utf-8", False)):
        client.files = [(path, mode, body if path == "SKILL.md" else data)
                        for path, mode, data in original]
        client.version_value["content_hash"] = _content(client.files).content_hash
        response = get("/wisdom/catalog/skill-1/preview", version=1)
        if not shown:  # the package policy itself refuses a non-UTF-8 SKILL.md
            assert response.status_code != 200 and "skill_md" not in response.text
            continue
        data = response.json()
        assert data["preview_complete"] is False and data["skill_md"] == ""
        assert any(row["path"] == "SKILL.md" for row in data["files"])
