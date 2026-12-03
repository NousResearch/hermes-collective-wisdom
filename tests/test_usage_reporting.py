"""Opt-in team usage: only team-installed skill loads leave, as idempotent daily rows."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from installed_test_support import JsonState, installed_store
from test_release_scope import _context, _load_root_plugin, _unload

from hermes_wisdom_plugin.errors import WisdomNotFound, WisdomUnavailable
from hermes_wisdom_plugin.runtime import InvocationService
from hermes_wisdom_plugin.usage_reporting import UsageReporter

OWNER = {"profile_name": "default", "profile_home": "/profile", "account_id": "member-1",
         "organization_id": "org-1", "base_url": "https://gateway.invalid",
         "installation_id": "installation-1"}
DAY = 86400.0
NOON = 20_000 * DAY + 43200.0  # 2024-10-04T12:00:00Z


class Service:
    """The invocation-service surface the reporter uses; the network is a recorder."""

    def __init__(self, store, sent):
        self.installed = store
        self.sent = sent
        self.refuse: set[str] = set()
        self.fail = False

    def native_owner(self):
        return dict(OWNER)

    def record_team_usage(self, rows):
        if self.fail:
            raise WisdomUnavailable()
        if self.refuse & {row["skill_key"] for row in rows}:
            raise WisdomNotFound("published_reference_required", status=404)
        self.sent.append([dict(row) for row in rows])


@pytest.fixture
def reporting(tmp_path):
    skills = tmp_path / "skills"
    store = installed_store(tmp_path / "state")
    for skill_id, slug, kind in (("skill-team", "team-skill", "install"),
                                 ("skill-other", "other-skill", "install"),
                                 ("skill-mine", "my-published", "publisher_source")):
        target = skills / "_wisdom" / "org-1" / slug
        target.mkdir(parents=True)
        store.record_install({
            "skill_id": skill_id, "slug": slug, "version": 2, "state": "active",
            "content_hash": "sha256:" + "a" * 64, "baseline": {}, "target_path": str(target),
            "owner": dict(OWNER), "target_provenance": {"kind": kind}})
    (skills / "local-skill").mkdir()
    sent: list[list[dict]] = []
    service = Service(store, sent)
    runtime = SimpleNamespace(state=JsonState(tmp_path / "plugin"), root=tmp_path / "plugin",
                              _service=lambda: service, _close_service=lambda _service: None)
    settings = {"usage_reporting": True}
    clock = [NOON]
    reporter = UsageReporter(
        runtime, lambda key, default=None: settings.get(key, default), clock=lambda: clock[0],
        interval=0, start=lambda work: work(),
        resolver=lambda name: next((path for path in skills.rglob(name) if path.is_dir()), None))
    return reporter, service, sent, settings, clock


def _load(reporter, name, count=1):
    for _ in range(count):
        reporter.on_skill_lifecycle(action="loaded", skill_name=name, provenance="local")


def test_only_team_installed_loads_are_reported_by_published_id(reporting):
    reporter, _service, sent, _settings, _clock = reporting
    _load(reporter, "team-skill", 2)
    _load(reporter, "local-skill")
    _load(reporter, "my-published")
    reporter.on_skill_lifecycle(action="patched", skill_name="team-skill")
    assert [row for batch in sent for row in batch][-1] == {
        "skill_key": "skill-team", "day": "2024-10-04", "count": 2,
        "content_hash": "sha256:" + "a" * 64}
    stored = json.dumps(reporter.store.state.get("wisdom-usage-reports"))
    assert "local-skill" not in stored and "my-published" not in stored
    assert all(row["skill_key"] == "skill-team" for batch in sent for row in batch)


def test_daily_rows_replace_counts_and_unchanged_days_are_not_resent(reporting):
    reporter, _service, sent, _settings, clock = reporting
    _load(reporter, "team-skill")
    _load(reporter, "team-skill")
    assert [batch[0]["count"] for batch in sent] == [1, 2]
    _load(reporter, "local-skill")
    assert len(sent) == 2, "nothing changed, so nothing is resent"
    clock[0] += DAY
    _load(reporter, "team-skill")
    assert sent[-1] == [{"skill_key": "skill-team", "day": "2024-10-05", "count": 1,
                         "content_hash": "sha256:" + "a" * 64}]
    assert list(reporter.store.state.get("wisdom-usage-reports")["days"]) == ["2024-10-05"]


def test_unavailable_gateway_keeps_counts_and_only_refused_skills_are_dropped(reporting):
    reporter, service, sent, _settings, _clock = reporting
    service.fail = True
    _load(reporter, "team-skill", 3)
    _load(reporter, "other-skill")
    assert not sent
    service.fail = False
    service.refuse = {"skill-team"}
    _load(reporter, "local-skill")  # The next flush retries both kept rows in one batch.
    assert sent == [[{"skill_key": "skill-other", "day": "2024-10-04", "count": 1,
                      "content_hash": "sha256:" + "a" * 64}]]
    service.refuse = set()
    sent.clear()
    _load(reporter, "local-skill")
    assert not sent, "a row Gateway refused is not resent"


def test_reporting_is_off_by_default_and_follows_the_live_setting(reporting):
    reporter, _service, sent, settings, _clock = reporting
    settings["usage_reporting"] = False
    _load(reporter, "team-skill")
    reporter.on_skill_lifecycle(action="loaded", skill_name="team-skill")
    assert not sent and reporter.store.state.get("wisdom-usage-reports") is None
    settings.pop("usage_reporting")
    _load(reporter, "team-skill")
    assert not sent
    settings["usage_reporting"] = True
    reporter.close()
    _load(reporter, "team-skill")
    assert not sent


def test_upload_is_rate_limited_but_counts_stay_durable(reporting):
    reporter, _service, sent, _settings, clock = reporting
    reporter.interval = 600
    _load(reporter, "team-skill")
    _load(reporter, "team-skill")
    assert [batch[0]["count"] for batch in sent] == [1]
    clock[0] += 600
    _load(reporter, "team-skill")
    assert [batch[0]["count"] for batch in sent] == [1, 3]


@pytest.mark.parametrize("opted_in", [False, True])
def test_plugin_registers_the_usage_hook_only_after_opt_in(tmp_path, monkeypatch, opted_in):
    module_name, plugin = _load_root_plugin()
    runtime_module = __import__(f"{module_name}.hermes_wisdom_plugin.runtime",
                                fromlist=["runtime"])
    monkeypatch.setattr(runtime_module, "current_profile", lambda: ("default", tmp_path))
    entries, context = _context(tmp_path)
    context.get_config = lambda key, default=None: opted_in if key == "usage_reporting" \
        else default
    try:
        plugin.register(context)
        expected = ["pre_gateway_dispatch"] + (["on_skill_lifecycle"] if opted_in else [])
        assert entries["hooks"] == expected
        entries["unload"]()
    finally:
        _unload(module_name)


def test_share_authority_is_the_publish_credential_scope(tmp_path, monkeypatch):
    from hermes_wisdom_plugin.errors import WisdomAuthError  # pylint: disable=import-outside-toplevel

    service = InvocationService(tmp_path, ("default", Path(tmp_path)),
                                state=JsonState(tmp_path / "state"))
    monkeypatch.setattr(service, "_publish_credentials", object)
    assert service.may_publish() is True

    def denied():
        raise WisdomAuthError("no wisdom:publish")

    monkeypatch.setattr(service, "_publish_credentials", denied)
    assert service.may_publish() is False
