"""Behavioral tests for direct reviewed update execution and recovery."""

# pylint: disable=missing-class-docstring,missing-function-docstring,redefined-outer-name
# pylint: disable=too-few-public-methods,wrong-import-order,protected-access
# pylint: disable=import-outside-toplevel,too-many-locals

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from installed_test_support import JsonState, ShellSetupHost, installed_store
from review_test_support import _content

from hermes_wisdom_plugin.contract import (
    canonical_json_bytes, org_directory_name, sha256_address,
)
from hermes_wisdom_plugin.direct_services import DirectState, SetupService
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomConflict, WisdomValidationError
from hermes_wisdom_plugin import package_application
from hermes_wisdom_plugin.package import PackagePolicyError, verify_content_files
from hermes_wisdom_plugin.runtime import InvocationService
from hermes_wisdom_plugin.setup_document import PREFIX, SETUP_PATH, SUFFIX
from hermes_wisdom_plugin.update_execution import UpdateExecutor
from hermes_wisdom_plugin.update_receipts import UpdateReceipts
from hermes_wisdom_plugin.update_review import (
    UpdateAuthorityRejected, UpdateReviewer, VerifiedUpdate,
)
from test_install_review import Host as ReviewHost
from test_installed_setup import Host as SetupInspectionHost
from test_update_review import Client as ReviewClient

OWNER = {
    "profile_name": "default", "profile_home": "/profiles/default",
    "account_id": "account-1", "organization_id": "org-1",
    "base_url": "https://gateway.example", "installation_id": "install-1",
}
V1 = b"# version one\n"
V2 = b"# version two\n"


def _hash(body):
    return "sha256:" + hashlib.sha256(body).hexdigest()


class Host:
    def __init__(self, root):
        self.skills_root = root
        self.scan_result = {
            "available": True, "allowed": True, "verdict": "allow",
            "summary": "clean", "findings": [],
        }

    def validate_target(self, path):
        assert Path(path).is_relative_to(self.skills_root)

    def scan(self, path):
        assert Path(path).is_relative_to(self.skills_root)
        return dict(self.scan_result)


class Reviewer:
    reject = False

    def verify(self, plan, *, recovery_phase=None):
        del recovery_phase
        if self.reject:
            raise UpdateAuthorityRejected("authority removed")
        return VerifiedUpdate(
            plan=dict(plan), files=[("SKILL.md", "file", V2)],
            baseline={"SKILL.md": _hash(V2)},
            previous_snapshot=dict(plan["local_snapshot"]),
        )


class Client:
    def __init__(self):
        self.remote_version = 1
        self.record_calls = []
        self.error = None

    def installations(self, _installation_id):
        return [{
            "skill_id": "skill-1", "installed_version": self.remote_version,
            "latest_version": 2, "update_mode": "MANUAL",
            "skill_state": "active", "takedown_generation": 7,
        }]

    def record_install(self, **values):
        self.record_calls.append(values)
        if self.error:
            raise self.error
        self.remote_version = values["version"]
        return SimpleNamespace(effective_update_mode="MANUAL")


@pytest.fixture
def executor(tmp_path):
    owner = {**OWNER, "profile_home": str(tmp_path / "profile")}
    store = installed_store(tmp_path / "state")
    skills = tmp_path / "profile" / "skills"
    target = skills / "_wisdom" / org_directory_name(owner["organization_id"]) / "managed-skill"
    target.mkdir(parents=True)
    target.joinpath("SKILL.md").write_bytes(V1)
    previous = {
        "skill_id": "skill-1", "org_id": owner["organization_id"],
        "slug": "managed-skill", "version": 1, "content_hash": "sha256:old",
        "baseline": {"SKILL.md": _hash(V1)}, "target_path": str(target),
        "update_mode": "MANUAL", "state": "active", "owner": owner,
    }
    store.record_install(previous)
    receipts = UpdateReceipts(store, lambda: dict(owner))
    plan = receipts.create({
        "skill_id": "skill-1", "slug": "managed-skill", "from_version": 1,
        "version": 2, "content_hash": "sha256:new",
        "baseline": {"SKILL.md": _hash(V2)}, "previous_content_hash": "sha256:old",
        "files": [{"path": "SKILL.md", "mode": "file", "hash": _hash(V2), "size": len(V2)}],
        "previous_baseline": {"SKILL.md": _hash(V1)},
        "previous_installation": previous, "target_path": str(target),
        "local_snapshot": {"SKILL.md": _hash(V1)},
        "takedown_generation": 7, "update_mode": "MANUAL",
        "authority": {
            "installed_version": 1, "latest_version": 2,
            "takedown_generation": 7, "update_mode": "MANUAL", "skill_state": "active",
        },
        "preservation": {"action": "none", "destination": None},
        "compatibility": {"outcome": "compatible"},
        "local_scan": dict(Host(skills).scan_result), "allowed": True,
        "permitted_actions": ["confirm_update", "recheck"],
    })
    client = Client()
    value = UpdateExecutor(client, store, receipts, Reviewer(), Host(skills), lambda: dict(owner))
    return value, store, client, receipts, plan, target, owner


def test_updated_version_with_declared_setup_is_not_reported_ready(executor):
    value, _store, client, receipts, original, target, _owner = executor
    plan = receipts.create({**original, "setup_commands": ["printf connected"]})
    result = value.apply(plan["receipt"])
    assert result["updated"] is True
    assert result["setup_required"] is True
    assert result["ready_to_use"] is None
    assert target.joinpath("SKILL.md").read_bytes() == V2
    assert len(client.record_calls) == 1


def test_updated_version_executes_exact_new_setup_only_after_permission(executor, monkeypatch):
    """Real isolated update, setup receipt and shell host keep file and command consent separate."""
    value, store, client, receipts, original, target, _owner = executor
    command = "printf updated-v2 > ../setup-ran"
    guidance = {
        "schema_version": 1, "execution_requires_user_approval": True,
        "requirements": [], "setup_instructions": [], "setup_commands": [command],
        "credential_handoff": [], "compatibility_limits": [],
        "verification_step": "Inspect the recorded result.",
        "removed_or_generalized": [], "related_skills": [],
    }
    manifest = canonical_json_bytes({
        "schema_version": 1, "name": "managed-skill", "requirements": {
            "hermes": {"minimum_version": "0.1.0"},
            "platforms": [], "architectures": [], "model": {}, "tools": [], "plugins": [],
            "credentials": [], "connections": [], "filesystem": {}, "network": {},
            "runtime": {}, "hardware": [], "known_limitations": [],
        },
    })
    files = [("SKILL.md", "file", V2),
             ("skill.manifest.json", "file", manifest),
             (SETUP_PATH, "file", PREFIX.encode() + canonical_json_bytes(guidance)
              + SUFFIX.encode())]
    records, content_hash = verify_content_files(files)
    baseline = {item.path: item.hash for item in records}
    plan = receipts.create({**original, "baseline": baseline,
                            "content_hash": content_hash, "setup_commands": [command]})
    monkeypatch.setattr(value.reviewer, "verify", lambda fresh, **_kwargs: VerifiedUpdate(
        plan=dict(fresh), files=files, baseline=baseline,
        previous_snapshot=dict(fresh["local_snapshot"]),
    ))

    execution_host = ShellSetupHost(target)
    setup = SetupService(
        DirectState(JsonState(store.root), store.root), store,
        SetupInspectionHost(value.host.skills_root), execution_host, value._owner,
    )
    monkeypatch.setattr(InvocationService, "_update_services",
                        lambda self: (SimpleNamespace(receipts=receipts), value))
    monkeypatch.setattr(InvocationService, "_setup_services", lambda self: setup)
    monkeypatch.setattr(InvocationService, "check_owner", lambda self: None)
    service = object.__new__(InvocationService)
    updated = service.update_apply(plan["receipt"])
    assert updated["updated"] is True and updated["setup_required"] is True
    assert updated["setup_execution_authorized"] is False
    assert not execution_host.calls and not (target.parent / "setup-ran").exists()
    assert service.update_apply(plan["receipt"]) == updated
    assert not execution_host.calls
    completed = service.update_setup_apply(plan["receipt"])
    assert completed["setup"] == {"state": "passed", "steps": 1}
    assert completed["setup_execution_authorized"] is True
    assert completed["ready_to_use"] is None
    assert (target.parent / "setup-ran").read_text() == "updated-v2"
    assert service.update_setup_apply(plan["receipt"])["setup"]["state"] == "passed"
    assert execution_host.calls == [command]
    assert len(client.record_calls) == 1



def test_manual_success_commits_exact_bytes_and_complete_result(executor):
    value, store, client, receipts, plan, target, _owner = executor

    result = value.apply(plan["receipt"])

    assert result["updated"] is True and result["version"] == 2
    assert target.joinpath("SKILL.md").read_bytes() == V2
    assert Path(result["recovery_path"]).joinpath("SKILL.md").read_bytes() == V1
    assert store.installation("skill-1")["version"] == 2
    assert receipts.outcome(plan["receipt"]) == result
    review = store.review("update_receipt:" + plan["receipt"])
    operation = store.operation(review["operation_id"])
    assert operation["status"] == "done" and operation["stage"] == "complete"
    assert operation["result"] == result
    assert len(client.record_calls) == 1


def test_unmanaged_local_update_registers_only_after_reviewed_replacement(executor):
    value, store, client, receipts, plan, target, owner = executor
    store.deactivate_install("skill-1")
    previous = {
        **plan["previous_installation"], "version": None, "content_hash": None,
        "target_provenance": {
            "kind": "local_source", "owner": owner, "source_path": str(target),
        },
    }
    payload = {
        key: val for key, val in plan.items()
        if key not in {"receipt", "operation", "owner", "created_at", "expires_at"}
    }
    manual = receipts.create({
        **payload, "from_version": None, "previous_content_hash": None,
        "previous_installation": previous,
        "target_provenance": previous["target_provenance"],
        "local_baseline": "unknown",
        "preservation": {
            "action": "preserve_unmanaged_copy",
            "destination": str(value.host.skills_root / "managed-skill-local-before-v2-fixed"),
        },
    })
    client.remote_version = None

    result = value.apply(manual["receipt"])

    assert result["updated"] is True and result["from_version"] is None
    assert target.joinpath("SKILL.md").read_bytes() == V2
    assert len(client.record_calls) == 1
    installed = store.installation("skill-1", owner=owner)
    assert installed["version"] == 2
    assert installed["target_provenance"] == previous["target_provenance"]


def test_changed_scan_before_swap_preserves_original(executor):
    value, store, client, _receipts, plan, target, _owner = executor
    calls = 0

    def changed(_path):
        nonlocal calls
        calls += 1
        result = dict(value.host.scan_result)
        result["verdict"] = "allow-with-advisory"
        return result

    value.host.scan = changed
    with pytest.raises(PackagePolicyError, match="scan changed"):
        value.apply(plan["receipt"])

    assert calls == 1
    assert target.joinpath("SKILL.md").read_bytes() == V1
    assert store.installation("skill-1")["version"] == 1
    assert client.record_calls == []


def test_modified_update_preserves_exact_reviewed_bytes(executor):
    value, _store, _client, receipts, plan, target, _owner = executor
    edited = b"# precious raccoon edits\n"
    target.joinpath("SKILL.md").write_bytes(edited)
    destination = value.host.skills_root / "managed-skill-local-before-v2-fixed"
    payload = {
        key: val for key, val in plan.items()
        if key not in {"receipt", "operation", "owner", "created_at", "expires_at"}
    }
    reviewed = receipts.create({
        **payload, "local_snapshot": {"SKILL.md": _hash(edited)}, "modified": True,
        "preservation": {"action": "preserve_unmanaged_copy", "destination": str(destination)},
    })

    first = value.apply(reviewed["receipt"])
    second = value.apply(reviewed["receipt"])

    assert destination.joinpath("SKILL.md").read_bytes() == edited
    assert Path(first["recovery_path"]).joinpath("SKILL.md").read_bytes() == edited
    assert target.joinpath("SKILL.md").read_bytes() == V2
    assert second == first


def _edited_receipt(executor, destination):
    """A reviewed, edited update whose receipt names *destination* for the preserved copy."""
    value, _store, _client, receipts, plan, target, _owner = executor
    edited = b"# precious raccoon edits\n"
    target.joinpath("SKILL.md").write_bytes(edited)
    payload = {
        key: val for key, val in plan.items()
        if key not in {"receipt", "operation", "owner", "created_at", "expires_at"}
    }
    reviewed = receipts.create({
        **payload, "local_snapshot": {"SKILL.md": _hash(edited)}, "modified": True,
        "preservation": {"action": "preserve_unmanaged_copy", "destination": str(destination)},
    })
    return value, target, edited, reviewed


@pytest.mark.parametrize("boundary", ["none", "old_preserved", "files_committed"])
def test_old_form_preservation_receipt_still_resumes(executor, monkeypatch, boundary):
    """A receipt or journal written before the archive location keeps its destination."""
    destination = executor[0].host.skills_root / "managed-skill-local-before-v2-abcdef012345"
    value, target, edited, reviewed = _edited_receipt(executor, destination)
    replace = package_application.durable_replace

    def interrupt(source, destination_path):
        replace(source, destination_path)
        if (boundary == "old_preserved" and source == target) or (
            boundary == "files_committed" and destination_path == target
        ):
            raise OSError("interrupted filesystem boundary")

    if boundary != "none":
        monkeypatch.setattr(package_application, "durable_replace", interrupt)
        with pytest.raises(OSError, match="interrupted filesystem boundary"):
            value.apply(reviewed["receipt"])
        monkeypatch.undo()
        assert not destination.exists()
    result = value.apply(reviewed["receipt"])
    assert result["updated"] is True and result["preserved_copy"] == str(destination)
    assert destination.joinpath("SKILL.md").read_bytes() == edited
    assert target.joinpath("SKILL.md").read_bytes() == V2


@pytest.mark.parametrize("boundary", ["none", "old_preserved", "files_committed"])
def test_archive_form_preservation_lands_under_the_plugin_archive(executor, monkeypatch, boundary):
    root = executor[0].host.skills_root
    destination = root / ".archive" / "collective-wisdom" / ("ab" * 16) / "managed-skill"
    value, target, edited, reviewed = _edited_receipt(executor, destination)
    replace = package_application.durable_replace

    def interrupt(source, destination_path):
        replace(source, destination_path)
        if (boundary == "old_preserved" and source == target) or (
            boundary == "files_committed" and destination_path == target
        ):
            raise OSError("interrupted filesystem boundary")

    if boundary != "none":
        monkeypatch.setattr(package_application, "durable_replace", interrupt)
        with pytest.raises(OSError, match="interrupted filesystem boundary"):
            value.apply(reviewed["receipt"])
        monkeypatch.undo()
        assert not destination.exists()
    first = value.apply(reviewed["receipt"])
    second = value.apply(reviewed["receipt"])
    assert first["updated"] is True and first["preserved_copy"] == str(destination)
    assert destination.joinpath("SKILL.md").read_bytes() == edited
    assert sorted(path.name for path in destination.iterdir()) == ["SKILL.md"]
    assert target.joinpath("SKILL.md").read_bytes() == V2
    assert second == first
    # The archive root is created like the uninstall archive; nothing else lands beside it.
    assert sorted(path.name for path in (root / ".archive").iterdir()) == [
        "collective-wisdom", "collective-wisdom-updates"]


@pytest.mark.parametrize("escape", [
    ".archive/collective-wisdom/../../stolen",
    ".archive/collective-wisdom/.hidden/managed-skill",
    ".archive/collective-wisdom/" + "ab" * 16 + "/_private",
    ".archive/collective-wisdom/" + "ab" * 16 + "/.hermes-catalog.json",
    ".archive/other-plugin/" + "ab" * 16 + "/managed-skill",
    ".archive/collective-wisdom/managed-skill",
    ".archive/managed-skill-20260101000000",
    ".hub/collective-wisdom/" + "ab" * 16 + "/managed-skill",
    "_wisdom/managed-skill",
    ".managed-skill",
])
def test_preservation_destination_outside_both_accepted_forms_is_refused(executor, escape):
    root = executor[0].host.skills_root
    destination = Path(str(root / escape))
    value, target, edited, reviewed = _edited_receipt(executor, destination)
    before = sorted(str(path.relative_to(root)) for path in root.rglob("*"))
    with pytest.raises(PackagePolicyError, match="preservation destination is invalid"):
        value.apply(reviewed["receipt"])
    assert target.joinpath("SKILL.md").read_bytes() == edited
    assert sorted(str(path.relative_to(root)) for path in root.rglob("*")) == before


def _listing(root):
    """Every entry under *root* without following links, symlinks shown as such."""
    out = {}
    for path in sorted(Path(root).rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            out[rel] = "-> " + str(path.readlink())
        elif path.is_file():
            out[rel] = path.read_bytes()
        else:
            out[rel] = "dir"
    return out


@pytest.mark.parametrize("linked", ["collective-wisdom", "segment"])
def test_symlinked_archive_parent_is_refused_before_any_effect(executor, tmp_path, linked):
    """A link planted under .archive must not carry the edited copy outside the skills root."""
    root = executor[0].host.skills_root
    outside = tmp_path / "outside"
    outside.mkdir()
    outside.joinpath("keep.txt").write_text("outside bytes")
    archive = root / ".archive" / "collective-wisdom"
    segment = "cd" * 16
    if linked == "collective-wisdom":
        archive.parent.mkdir()
        archive.symlink_to(outside, target_is_directory=True)
    else:
        archive.mkdir(parents=True)
        archive.joinpath(segment).symlink_to(outside, target_is_directory=True)
    destination = archive / segment / "managed-skill"
    value, target, edited, reviewed = _edited_receipt(executor, destination)
    outside_before, root_before = _listing(outside), _listing(root)
    with pytest.raises(PackagePolicyError, match="contains a symlink"):
        value.apply(reviewed["receipt"])
    assert target.joinpath("SKILL.md").read_bytes() == edited
    assert _listing(outside) == outside_before == {"keep.txt": b"outside bytes"}
    assert _listing(root) == root_before


@pytest.mark.parametrize("form", ["archive", "old"])
def test_existing_destination_is_never_overwritten(executor, form):
    """Whatever already sits at the reviewed destination stays; the edits stay on disk too."""
    root = executor[0].host.skills_root
    foreign = b"# somebody else's archive\n"
    if form == "archive":
        destination = root / ".archive" / "collective-wisdom" / ("cd" * 16) / "managed-skill"
    else:
        destination = root / "managed-skill-local-before-v2-abcdef012345"
    destination.mkdir(parents=True)
    destination.joinpath("SKILL.md").write_bytes(foreign)
    value, target, edited, reviewed = _edited_receipt(executor, destination)
    with pytest.raises(WisdomValidationError, match="do not match the recovery journal"):
        value.apply(reviewed["receipt"])
    assert _listing(destination) == {"SKILL.md": foreign}
    edited_at = [path.parent for path in root.rglob("SKILL.md")
                 if path.is_file() and path.read_bytes() == edited]
    assert len(edited_at) == 1 and edited_at[0] != destination
    assert target.joinpath("SKILL.md").read_bytes() in {edited, V2}


@pytest.mark.parametrize("boundary", ["old", "new"])
def test_restart_recovers_when_rename_wins_before_checkpoint(executor, monkeypatch, boundary):
    value, _store, client, _receipts, plan, target, _owner = executor
    replace = package_application.durable_replace
    interrupted = False

    def interrupt(source, destination):
        nonlocal interrupted
        replace(source, destination)
        selected = destination.name == (
            "previous-managed" if boundary == "old" else "managed-skill"
        )
        if selected and not interrupted:
            interrupted = True
            raise OSError("checkpoint acknowledgement lost")

    monkeypatch.setattr(package_application, "durable_replace", interrupt)
    with pytest.raises(OSError, match="acknowledgement lost"):
        value.apply(plan["receipt"])
    monkeypatch.setattr(package_application, "durable_replace", replace)

    result = value.apply(plan["receipt"])
    assert result["updated"] is True
    assert target.joinpath("SKILL.md").read_bytes() == V2
    assert len(client.record_calls) == 1


def test_partial_staging_is_rebuilt_from_reverified_bytes(executor, monkeypatch):
    from hermes_wisdom_plugin import update_execution

    value, store, _client, _receipts, plan, target, _owner = executor
    write_staging = update_execution._write_staging

    def partial(path, _files, _baseline):
        path.mkdir(parents=True)
        path.joinpath("SKILL.md").write_bytes(b"partial")
        raise OSError("staging interrupted")

    monkeypatch.setattr(update_execution, "_write_staging", partial)
    with pytest.raises(OSError, match="staging interrupted"):
        value.apply(plan["receipt"])
    assert store.pending_operations()[0]["stage"] == "prepared"
    assert target.joinpath("SKILL.md").read_bytes() == V1

    monkeypatch.setattr(update_execution, "_write_staging", write_staging)
    assert value.apply(plan["receipt"])["updated"] is True


def test_transient_gateway_outcome_is_pending_then_reconciles(executor):
    value, store, client, _receipts, plan, target, _owner = executor
    client.error = RuntimeError("offline secret")

    pending = value.apply(plan["receipt"])

    assert pending["pending"] is True and "secret" not in pending["error"]
    assert pending["phase"] == "local_committed"
    assert store.pending_operations()[0]["stage"] == "local_committed"
    assert target.joinpath("SKILL.md").read_bytes() == V2

    client.error = None
    assert value.apply(plan["receipt"])["updated"] is True
    assert len(client.record_calls) == 2


def test_lost_gateway_success_reconciles_without_second_post(executor):
    value, _store, client, _receipts, plan, _target, _owner = executor

    def applied_then_lost(**values):
        client.record_calls.append(values)
        client.remote_version = 2
        raise RuntimeError("response lost")

    client.record_install = applied_then_lost
    assert value.apply(plan["receipt"])["pending"] is True
    client.record_install = lambda **_values: (_ for _ in ()).throw(
        AssertionError("must not repost")
    )

    assert value.apply(plan["receipt"])["updated"] is True
    assert len(client.record_calls) == 1


def test_terminal_gateway_rejection_quarantines_and_deactivates(executor):
    value, store, client, _receipts, plan, target, _owner = executor
    client.error = WisdomConflict(
        "skill_taken_down", status=409, code="skill_taken_down"
    )

    with pytest.raises(WisdomConflict, match="skill_taken_down"):
        value.apply(plan["receipt"])

    review = store.review("update_receipt:" + plan["receipt"])
    operation = store.operation(review["operation_id"])
    assert operation["status"] == "done" and operation["stage"] == "complete"
    assert operation["result"]["rejected"] is True
    assert not target.exists()
    assert Path(operation["result"]["quarantine_path"]).joinpath("SKILL.md").read_bytes() == V2
    assert store.installation("skill-1")["state"] == "inactive"


def test_owner_change_denies_before_update_effect(executor):
    value, store, client, _receipts, plan, target, _owner = executor
    original_owner = value.owner
    value.owner = lambda: {**original_owner(), "account_id": "other"}

    with pytest.raises(WisdomAuthError):
        value.apply(plan["receipt"])

    assert target.joinpath("SKILL.md").read_bytes() == V1
    assert store.pending_operations() == []
    assert client.record_calls == []


def test_completion_ack_loss_finishes_without_reapplying(executor, monkeypatch):
    value, store, client, receipts, plan, _target, _owner = executor
    complete = receipts.complete
    interrupted = False

    def lose_once(receipt, result):
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise OSError("completion acknowledgement lost")
        return complete(receipt, result)

    monkeypatch.setattr(receipts, "complete", lose_once)
    with pytest.raises(OSError, match="acknowledgement lost"):
        value.apply(plan["receipt"])
    assert store.pending_operations()[0]["stage"] == "outcome_recorded"

    result = value.apply(plan["receipt"])
    assert result["updated"] is True
    assert store.pending_operations() == []
    assert len(client.record_calls) == 1


class RealClient(ReviewClient):
    """Package and authority transport for real reviewer paths."""

    def __init__(self):
        super().__init__()
        self.record_calls = []
        self.record_error: str | None = None
        self.committed_mode = "MANUAL"

    def record_install(self, **values):
        self.record_calls.append(values)
        if self.record_error == "before":
            raise RuntimeError("temporarily offline")
        self.remote["installed_version"] = values["version"]
        self.remote["update_mode"] = self.committed_mode
        if self.record_error == "after":
            raise RuntimeError("successful response lost")
        return SimpleNamespace(effective_update_mode=self.committed_mode)


@pytest.fixture
def real_executor(tmp_path):
    owner = {**OWNER, "profile_home": str(tmp_path / "profile")}
    store = installed_store(tmp_path / "state")
    host = ReviewHost(tmp_path / "profile")
    client = RealClient()
    target = (host.skills_root / "_wisdom"
              / org_directory_name(owner["organization_id"]) / "managed-skill")
    target.mkdir(parents=True)
    for name, _mode, body in client.files[1]:
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    baseline = {name: _hash(body) for name, _mode, body in client.files[1]}
    store.record_install({
        "skill_id": "skill-1", "org_id": owner["organization_id"],
        "slug": "managed-skill", "version": 1,
        "content_hash": _content(client.files[1]).content_hash,
        "baseline": baseline, "target_path": str(target),
        "update_mode": "MANUAL", "state": "active", "owner": owner,
    })
    receipts = UpdateReceipts(store, lambda: dict(owner))
    reviewer = UpdateReviewer(client, store, receipts, host, lambda: dict(owner))
    plan = reviewer.plan("skill-1")
    executor_value = UpdateExecutor(
        client, store, receipts, reviewer, host, lambda: dict(owner)
    )
    return executor_value, store, client, receipts, plan, target


class UnregisteredClient(RealClient):
    """Published packages remain readable without an installation registration."""

    registered = False

    def installations(self, installation_id):
        return super().installations(installation_id) if self.registered else []

    def record_install(self, **values):
        try:
            return super().record_install(**values)
        finally:
            if self.remote["installed_version"] == values["version"]:
                self.registered = True


def _unregistered_update(real_executor, *, tracked):
    value, store, _client, receipts, _plan, target = real_executor
    client = UnregisteredClient()
    value.client = value.reviewer.client = value.reviewer.install_reviewer.client = client
    if not tracked:
        store.deactivate_install("skill-1")
        local = value.host.skills_root / "authored" / "managed-skill"
        local.parent.mkdir(parents=True)
        target.rename(local)
        target = local
        value.reviewer.skill_resolver = lambda _name: target
    return value, store, client, receipts, target


@pytest.mark.parametrize("tracked", [False, True])
def test_manual_update_without_gateway_registration_then_next_version(real_executor, tracked):
    value, store, client, _receipts, target = _unregistered_update(
        real_executor, tracked=tracked,
    )
    checked = value.reviewer.check("skill-1", slug="managed-skill")
    assert checked["latest_version"] == 2
    plan = value.reviewer.plan(
        "skill-1", slug="managed-skill", preserve_modified=not tracked,
    )
    assert not client.registered and not client.record_calls
    result = value.apply(plan["receipt"])
    assert result["updated"] is True
    assert target.joinpath("SKILL.md").read_bytes() == b"# Managed v2\n"
    assert store.installation("skill-1")["version"] == 2
    checked = value.reviewer.check("skill-1", slug="managed-skill")
    assert checked["state"] == "current" and checked["installed_version"] == 2
    with pytest.raises(PackagePolicyError, match="already current"):
        value.reviewer.plan("skill-1", slug="managed-skill")
    assert len(client.record_calls) == 1
    client.files[3] = client._version_two()
    client.files[3][0] = ("SKILL.md", "file", b"# Managed v3\n")
    client.remote["latest_version"] = 3
    next_plan = value.reviewer.plan("skill-1", slug="managed-skill")
    assert next_plan["from_version"] == 2 and next_plan["allowed"] is True
    assert value.apply(next_plan["receipt"])["updated"] is True
    assert target.joinpath("SKILL.md").read_bytes() == b"# Managed v3\n"
    assert len(client.record_calls) == 2


@pytest.mark.parametrize("boundary", ["old_preserved", "files_committed"])
def test_unregistered_local_update_recovers_filesystem_boundaries(
    real_executor, monkeypatch, boundary,
):
    value, _store, client, _receipts, target = _unregistered_update(
        real_executor, tracked=False,
    )
    plan = value.reviewer.plan("skill-1", slug="managed-skill", preserve_modified=True)
    replace = package_application.durable_replace

    def interrupt(source, destination):
        replace(source, destination)
        if (boundary == "old_preserved" and source == target) or (
            boundary == "files_committed" and destination == target
        ):
            raise OSError("interrupted filesystem boundary")

    monkeypatch.setattr(package_application, "durable_replace", interrupt)
    with pytest.raises(OSError, match="interrupted filesystem boundary"):
        value.apply(plan["receipt"])
    monkeypatch.undo()
    result = value.apply(plan["receipt"])
    assert result["updated"] is True
    assert target.joinpath("SKILL.md").read_bytes() == b"# Managed v2\n"
    assert Path(result["preserved_copy"]).joinpath("SKILL.md").read_bytes() == b"# Managed\n"
    assert len(client.record_calls) == 1


def test_rejected_local_adoption_restores_original_path(real_executor, monkeypatch):
    value, store, client, _receipts, local = _unregistered_update(
        real_executor, tracked=False,
    )
    original = (local / "SKILL.md").read_text()
    plan = value.reviewer.plan("skill-1", slug="managed-skill", preserve_modified=True)

    def reject(**_values):
        raise WisdomConflict("skill_taken_down", status=409, code="skill_taken_down")

    monkeypatch.setattr(client, "record_install", reject)
    with pytest.raises(WisdomConflict, match="skill_taken_down"):
        value.apply(plan["receipt"])
    assert (local / "SKILL.md").read_text() == original
    assert store.installation("skill-1")["state"] == "inactive"
    outcome = value.apply(plan["receipt"])
    assert outcome["rejected"] is True
    assert (local / "SKILL.md").read_text() == original


def test_manual_review_survives_removed_gateway_registration(real_executor, monkeypatch):
    value, store, client, _receipts, plan, target = real_executor
    monkeypatch.setattr(client, "installations", lambda _installation_id: [])
    result = value.apply(plan["receipt"])
    assert result["updated"] is True
    assert target.joinpath("SKILL.md").read_bytes() == b"# Managed v2\n"
    assert store.installation("skill-1")["version"] == 2
    assert len(client.record_calls) == 1


def test_real_reviewer_denies_changed_local_bytes(real_executor):
    value, store, client, _receipts, plan, target = real_executor
    target.joinpath("SKILL.md").write_bytes(b"changed after review")

    with pytest.raises(PackagePolicyError, match="local bytes changed"):
        value.apply(plan["receipt"])

    assert store.pending_operations() == []
    assert client.record_calls == []


def test_real_reviewer_recovers_lost_remote_response_with_clamped_policy(real_executor):
    value, store, client, _receipts, plan, _target = real_executor
    client.committed_mode = "REQUIRED"
    client.record_error = "after"
    assert value.apply(plan["receipt"])["pending"] is True
    client.record_error = None
    client.content = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AssertionError("committed update must not refetch bytes")
    )

    result = value.apply(plan["receipt"])

    assert result["updated"] is True
    assert result["effective_update_mode"] == "REQUIRED"
    assert store.installation("skill-1")["update_mode"] == "REQUIRED"
    assert len(client.record_calls) == 1


def test_real_reviewer_takedown_quarantines_pending_update(real_executor):
    value, store, client, _receipts, plan, target = real_executor
    client.record_error = "before"
    assert value.apply(plan["receipt"])["pending"] is True
    client.remote["skill_state"] = "taken_down"

    result = value.apply(plan["receipt"])

    assert result["rejected"] is True
    assert not target.exists()
    assert store.installation("skill-1")["state"] == "inactive"


def test_publisher_origin_survives_apply_and_authorizes_next_review(tmp_path):
    owner = {**OWNER, "profile_home": str(tmp_path / "profile")}
    store = installed_store(tmp_path / "state")
    host = ReviewHost(tmp_path / "profile")
    client = RealClient()
    target = host.skills_root / "authored" / "managed-skill"
    target.mkdir(parents=True)
    for name, _mode, body in client.files[1]:
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    baseline = {name: _hash(body) for name, _mode, body in client.files[1]}
    manifest = next(body for name, _mode, body in client.files[1]
                    if name == "skill.manifest.json")
    origin = {
        "kind": "publisher_source", "owner": owner, "source_path": str(target),
        "source_hash": "sha256:" + "a" * 64,
        "publication": {
            "operation_id": "publication-1", "remote_draft_id": "draft-1",
            "proposal_id": 1, "skill_id": "skill-1", "version": 1,
            "content_hash": _content(client.files[1]).content_hash,
            "commit": "sha256:" + "c" * 64,
            "manifest_hash": sha256_address(manifest),
        },
    }
    store.record_install({
        "skill_id": "skill-1", "org_id": owner["organization_id"],
        "slug": "managed-skill", "version": 1,
        "content_hash": _content(client.files[1]).content_hash,
        "manifest_hash": sha256_address(manifest), "baseline": baseline,
        "target_path": str(target), "target_provenance": origin,
        "update_mode": "MANUAL", "state": "active", "owner": owner,
    })
    receipts = UpdateReceipts(store, lambda: dict(owner))
    reviewer = UpdateReviewer(client, store, receipts, host, lambda: dict(owner))
    executor_value = UpdateExecutor(
        client, store, receipts, reviewer, host, lambda: dict(owner)
    )

    v2_plan = reviewer.plan("skill-1")
    client.record_error = "after"
    pending = executor_value.apply(v2_plan["receipt"])
    assert pending["pending"] is True
    client.record_error = None
    assert executor_value.apply(v2_plan["receipt"])["updated"] is True
    assert len(client.record_calls) == 1
    installed = store.installation("skill-1", owner=owner)
    assert installed is not None
    assert installed["target_path"] == str(target)
    assert installed["target_provenance"] == origin
    assert installed["target_provenance"]["publication"]["version"] == 1
    assert installed["version"] == 2

    client.files[3] = client._version_two()
    client.files[3][0] = ("SKILL.md", "file", b"# Managed v3\n")
    client.remote["latest_version"] = 3
    v3_plan = reviewer.plan("skill-1")
    assert v3_plan["from_version"] == 2 and v3_plan["version"] == 3
    assert v3_plan["target_path"] == str(target)
    assert v3_plan["target_provenance"] == origin


def test_retry_binds_existing_operation_before_files_or_gateway(
    real_executor, monkeypatch,
):
    value, store, client, receipts, plan, target = real_executor
    start = receipts.start

    def lose_binding(*_args, **_kwargs):
        raise OSError("binding interrupted")

    monkeypatch.setattr(receipts, "start", lose_binding)
    with pytest.raises(OSError, match="binding interrupted"):
        value.apply(plan["receipt"])
    operation = store.pending_operations()[0]
    operation_id = operation["id"]
    assert not {
        "staging_path", "recovery_path", "quarantine_path"
    }.intersection(operation["payload"])
    assert target.joinpath("SKILL.md").read_bytes() == b"# Managed\n"
    assert client.record_calls == []

    monkeypatch.setattr(receipts, "start", start)
    result = value.apply(plan["receipt"])

    review = store.review("update_receipt:" + plan["receipt"])
    assert review["operation_id"] == operation_id
    assert result["updated"] is True
    assert store.operation(operation_id)["result"] == result
    assert len(client.record_calls) == 1


def test_retry_ignores_untrusted_persisted_derived_path(
    real_executor, monkeypatch, tmp_path,
):
    value, store, client, receipts, plan, target = real_executor

    def lose_binding(*_args, **_kwargs):
        raise OSError("binding interrupted")

    monkeypatch.setattr(receipts, "start", lose_binding)
    with pytest.raises(OSError, match="binding interrupted"):
        value.apply(plan["receipt"])
    operation = store.pending_operations()[0]
    payload = dict(operation["payload"])
    payload["staging_path"] = str(tmp_path / "redirected")
    store.checkpoint(operation["id"], payload)
    monkeypatch.undo()

    result = value.apply(plan["receipt"])

    assert result["updated"] is True
    assert target.joinpath("SKILL.md").read_bytes() == b"# Managed v2\n"
    assert not (tmp_path / "redirected").exists()
    assert len(client.record_calls) == 1


def test_retry_rescans_actual_staging_before_promotion(
    real_executor, monkeypatch,
):
    value, store, client, _receipts, plan, target = real_executor
    replace = package_application.durable_replace
    interrupted = False

    def lose_old_rename(source, destination):
        nonlocal interrupted
        replace(source, destination)
        if destination.name == "previous-managed" and not interrupted:
            interrupted = True
            raise OSError("old-tree rename interrupted")

    monkeypatch.setattr(package_application, "durable_replace", lose_old_rename)
    with pytest.raises(OSError, match="old-tree rename"):
        value.apply(plan["receipt"])
    operation = store.pending_operations()[0]
    paths = value._paths(operation["id"], operation["payload"])
    staging = paths["staging_path"]
    recovery = paths["recovery_path"]
    scans = []
    original_scan = value.host.scan

    def deny_actual_staging(path):
        if Path(path) == staging:
            scans.append(Path(path))
            return {
                "available": True, "allowed": False, "verdict": "block",
                "summary": "new denial", "findings": [],
            }
        return original_scan(path)

    monkeypatch.setattr(package_application, "durable_replace", replace)
    monkeypatch.setattr(value.host, "scan", deny_actual_staging)
    with pytest.raises(PackagePolicyError, match="scan changed"):
        value.apply(plan["receipt"])

    assert scans == [staging]
    assert not target.exists()
    assert recovery.joinpath("SKILL.md").read_bytes() == b"# Managed\n"
    assert client.record_calls == []
