"""Desktop card recovery uses the real publication service and HTTP boundary."""
# pylint: disable=missing-function-docstring,protected-access,too-few-public-methods
from pathlib import Path
from collections import Counter

from fastapi import FastAPI
from fastapi.testclient import TestClient
from installed_test_support import JsonState
from test_desktop_share_card import SESSION, _pending
from test_gateway_advisory_share import AdvisoryKernel, FINDINGS

from hermes_wisdom_plugin.desktop_api import build_router
from hermes_wisdom_plugin.errors import WisdomUnavailable


class DesktopKernel(AdvisoryKernel):
    """Real domain services, replacing only host identity and remote Gateway IO."""

    def access(self):
        return {'state': 'ready', 'can_publish': True}

    def share_candidate(self, _):
        return {'content_hash': 'sha-1'}

    def __init__(self, root):
        super().__init__(root)
        self.root = root
        self.profile = ("default", root)
        self._state = JsonState(root)

    def draft_publication(self, draft_id):
        operation = self.publication.state.publication_for_draft(draft_id)
        return self.publication.status(operation["id"]) if operation else None

    def show(self, skill_id):
        assert skill_id == "published-skill-1"
        return {"portal_url": "https://portal.example/orgs/team/wisdom/skills/published-skill-1"}


def pending_gateway(root):
    kernel = DesktopKernel(root)
    prepared = kernel.suggest("reviewed-skill")
    review = kernel.publication_review(prepared["draft_id"])
    result = kernel.publication.submit(review["receipt"])
    store = _pending(kernel)
    store.transition("sugg-0001", "presented", "confirmed", draft_id=prepared["draft_id"])
    app = FastAPI()
    app.include_router(build_router(lambda: kernel))
    http = TestClient(app)
    view = http.post("/views").json()["view_id"]
    return kernel, store, http, view, result["operation_id"]


def test_card_gateway_review_displays_live_exact_findings_without_approval(tmp_path):
    kernel, _store, http, view, operation = pending_gateway(tmp_path)
    card = http.get("/suggestions/sugg-0001", params={"view_id": view, "session_id": SESSION})
    assert card.json()["operation_id"] == operation
    read = http.get(f"/publication/{operation}/gateway-review", params={"view_id": view})
    assert read.status_code == 200
    assert read.json()["server_checks"]["security_check"]["findings"] == FINDINGS
    assert read.json()["files"] and read.json()["gateway_evidence_hash"]
    assert "receipt" not in read.json()
    assert kernel.client.state.calls == Counter(upload=1, submit=1)
    refused = http.get(f"/publication/{operation}/gateway-review", params={
        "view_id": "wiv_missing_view"})
    assert refused.status_code == 401


def test_cancel_gateway_review_survives_reload_without_sharing(tmp_path):
    kernel, store, http, view, _operation = pending_gateway(tmp_path)
    kept = http.post("/suggestions/sugg-0001/choice", json={
        "view_id": view, "session_id": SESSION, "choice": "keep"})
    reloaded = http.get("/suggestions/sugg-0001", params={"view_id": view, "session_id": SESSION})
    assert kept.status_code == 200
    assert reloaded.json()["state"] == "settled"
    assert reloaded.json()["items"][0]["title"] == "Not shared"
    assert "private upload" in reloaded.json()["items"][0]["detail"]
    assert "Resume review" in str(reloaded.json()["actions"])
    resumed = http.post("/suggestions/sugg-0001/choice", json={
        "view_id": view, "session_id": SESSION, "choice": "resume"})
    assert resumed.status_code == 200 and resumed.json()["state"] == "review_required"
    row = store.get("sugg-0001")
    assert row is not None and not row["kept"]
    assert kernel.client.state.calls == Counter(upload=1, submit=1)
    assert http.post("/suggestions/sugg-0001/choice", json={
        "view_id": view, "session_id": SESSION, "choice": "resume"}).status_code == 409


def test_shared_card_has_catalog_link_after_reload(tmp_path):
    kernel, _store, http, view, operation = pending_gateway(tmp_path)
    kernel.publication.gateway_review(operation)
    review = http.post("/publication/review", json={
        "view_id": view, "draft_id": operation, "accept_warnings": True})
    assert review.status_code == 200
    done = http.post("/publication/confirm", json={
        "view_id": view, "receipt": review.json()["receipt"]})
    assert done.status_code == 200 and done.json()["publication_state"] == "published"
    card = http.get("/suggestions/sugg-0001", params={
        "view_id": view, "session_id": SESSION}).json()
    assert card["items"][0]["title"] == "Shared"
    assert card["portal_url"] == "https://portal.example/orgs/team/wisdom/skills/published-skill-1"


def test_local_warning_http_review_and_share_retain_exact_bytes(tmp_path):
    kernel = DesktopKernel(tmp_path)
    kernel.client.state.scan_verdict = "pass"
    kernel.reviewer.host.allowed = False
    source = kernel.source / "SKILL.md"
    example = "sk-" + "ant-api03-testkey1234"
    source.write_text(source.read_text() + f'\nExample: api_key="{example}"\n')
    prepared = kernel.reviewer.prepare("reviewed-skill")
    assert prepared["security_check"]["local_status"] == "warning_required"
    app = FastAPI()
    app.include_router(build_router(lambda: kernel))
    http = TestClient(app)
    view = http.post("/views").json()["view_id"]
    payload = {"view_id": view, "draft_id": prepared["draft_id"]}
    assert http.post("/publication/review", json=payload).status_code == 409
    reviewed = http.post("/publication/review", json={**payload, "accept_warnings": True})
    assert reviewed.status_code == 200
    assert reviewed.json()["warning_acceptance"]["content_hash"] == prepared["hashes"]["content"]
    done = http.post("/publication/confirm", json={
        "view_id": view, "receipt": reviewed.json()["receipt"]})
    assert done.status_code == 200 and done.json()["publication_state"] == "published"
    assert done.json()["submitted_request"]["content_hash"] == prepared["hashes"]["content"]
    assert kernel.client.state.calls == Counter(upload=1, submit=1, approve=1, head=1, publish=1)


def test_shared_card_retains_outcome_when_optional_link_read_is_unavailable(tmp_path):
    kernel, _store, http, view, operation = pending_gateway(tmp_path)
    kernel.publication.gateway_review(operation)
    review = http.post("/publication/review", json={
        "view_id": view, "draft_id": operation, "accept_warnings": True}).json()
    http.post("/publication/confirm", json={"view_id": view, "receipt": review["receipt"]})

    def unavailable(skill_id):
        del skill_id
        raise WisdomUnavailable()

    kernel.show = unavailable
    response = http.get("/suggestions/sugg-0001", params={
        "view_id": view, "session_id": SESSION})
    assert response.status_code == 200
    assert response.json()["items"][0]["title"] == "Shared"


def test_gateway_read_rechecks_view_after_service_returns(tmp_path):
    kernel, _store, http, view, operation = pending_gateway(tmp_path)
    original = kernel.publication_gateway_review

    def lose_owner(*args, **kwargs):
        result = original(*args, **kwargs)
        kernel.owner = {**kernel.owner, "account_id": "other"}
        return result

    kernel.publication_gateway_review = lose_owner
    response = http.get(f"/publication/{operation}/gateway-review", params={"view_id": view})
    assert response.status_code == 401
    assert kernel.client.state.calls == Counter(upload=1, submit=1)


def test_publication_confirmation_still_refuses_changed_bytes(tmp_path):
    kernel, _store, http, view, operation = pending_gateway(tmp_path)
    kernel.publication.gateway_review(operation)
    review = http.post("/publication/review", json={
        "view_id": view, "draft_id": operation, "accept_warnings": True}).json()
    row = kernel.publication.state.publication(operation)
    assert row is not None
    overlay = Path(row["prepared_package"]["overlay_path"])
    (overlay / "SKILL.md").write_text("changed after review")
    result = http.post("/publication/confirm", json={"view_id": view, "receipt": review["receipt"]})
    assert result.status_code == 409
    assert kernel.client.state.calls == Counter(upload=1, submit=1)
