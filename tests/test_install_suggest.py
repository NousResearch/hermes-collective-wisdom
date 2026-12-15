"""Install suggestions from the org-recommended pool, in the same background fork as share.

The pool is read from the Gateway listing (``recommendation`` per skill, #478), filtered to
recommended skills not installed here and not yet judged, and listed in the fork's prompt. The
fork's ``wisdom_install_suggestion`` call records one suggestion; nothing is shown yet (slice 1).
"""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name
# pylint: disable=too-many-arguments,too-many-locals,too-many-instance-attributes
# pylint: disable=dangerous-default-value

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from installed_test_support import JsonState
from test_auto_suggest import DUE
from test_auto_suggest_fork import ORIGIN, _Host, _learn, _turn, approval_prompt
from test_runtime_composition import Model

from hermes_wisdom_plugin import auto_suggest_host, listing_cache
from hermes_wisdom_plugin.auto_suggest import FORK_TASK, TOOL, InstallPool, SuggestionStore
from hermes_wisdom_plugin.client import SkillList, SkillSummary
from hermes_wisdom_plugin.contract import org_directory_name
from hermes_wisdom_plugin.errors import WisdomNotFound, WisdomValidationError
from hermes_wisdom_plugin.install_suggest import (
    INSTALL_LISTING_TTL_SECONDS, INSTALL_POOL_LIMIT, INSTALL_SETTING, INSTALL_STATE_KEY,
    INSTALL_TOOL, INSTALL_TOOL_SCHEMA, install_approval_prompt, install_candidates,
    install_lines,
)
from hermes_wisdom_plugin.runtime import InvocationService

RECOMMENDED = {"version": 2, "proposal_id": "p-1", "source": "admin_approval",
               "set_at": "2026-12-07T10:00:00Z", "set_by_user_id": None, "reason": None}


def _row(skill_id="skill-1", slug="incident-handoff", *, version=2, recommendation=RECOMMENDED,
         status="not_installed", description="Summarize an incident for the handoff.",
         install_count=3, state="active", system_spec=None, latest=None):
    return {
        "id": skill_id, "slug": slug, "state": state, "created_by_user_id": "u-1",
        "latest_version": latest if latest is not None else version,
        "author_description": description, "verified_facts": None, "explanation": None,
        "install_count": install_count, "takedown_generation": 0, "system_spec": system_spec,
        "recommendation": recommendation,
        "installation_status": {"state": status, "text": "", "installed_version": None,
                                "latest_version": version},
    }


def _pool(rows, **changes):
    options = {"suppressed": lambda _skill_id: False, "seen": lambda _skill_id, _version: False,
               "local_os": "linux"}
    options.update(changes)
    return install_candidates(rows, **options)


# The listing contract --------------------------------------------------------------------------

def test_skill_summary_types_the_recommendation_and_the_listing_the_policy():
    page = SkillList.model_validate({
        "skills": [{**{key: value for key, value in _row().items()
                       if key != "installation_status"}}],
        "next_cursor": None, "promotion_policy": "review",
    })
    assert page.promotion_policy == "review"
    [item] = page.skills
    assert item.recommendation is not None
    assert (item.recommendation.version, item.recommendation.source) == (2, "admin_approval")
    assert item.model_dump(mode="json")["recommendation"]["set_at"] == "2026-12-07T10:00:00Z"


def test_a_listing_without_promotion_fields_still_parses():
    row = {key: value for key, value in _row().items()
           if key not in {"installation_status", "recommendation"}}
    item = SkillSummary.model_validate(row)
    assert item.recommendation is None
    assert SkillList.model_validate({"skills": [row], "next_cursor": None}).promotion_policy is None


@pytest.mark.parametrize("bad", [{"version": 0}, {"version": "2"}, {"source": "friend"},
                                 {"set_at": 5}])
def test_a_malformed_recommendation_is_refused(bad):
    with pytest.raises(ValueError):
        SkillSummary.model_validate({
            **{key: value for key, value in _row().items() if key != "installation_status"},
            "recommendation": {**RECOMMENDED, **bad},
        })


# The pool ----------------------------------------------------------------------------------------

def test_the_pool_holds_recommended_skills_that_are_not_installed_here():
    [found] = _pool([_row()])
    assert found == {
        "skill_id": "skill-1", "slug": "incident-handoff", "version": 2,
        "description": "Summarize an incident for the handoff.",
        "set_at": "2026-12-07T10:00:00Z", "install_count": 3,
    }


@pytest.mark.parametrize("why, row, changes", [
    ("not recommended", _row(recommendation=None), {}),
    ("recommendation missing", {key: value for key, value in _row().items()
                                if key != "recommendation"}, {}),
    ("installed", _row(status="installed"), {}),
    ("removed on purpose", _row(status="removed"), {}),
    ("local copy", _row(status="unmanaged_local"), {}),
    ("status unavailable", _row(status="unavailable"), {}),
    ("status missing", {key: value for key, value in _row().items()
                        if key != "installation_status"}, {}),
    ("archived", _row(state="archived"), {}),
    ("never for this skill", _row(), {"suppressed": lambda skill_id: skill_id == "skill-1"}),
    ("this version judged", _row(), {"seen": lambda skill_id, version: version == "2"}),
    ("other platform", _row(system_spec={"hermes": {"minimum_version": "0.1"},
                                         "platforms": ["darwin"]}), {}),
    ("not a dict", "skill-1", {}),
])
def test_everything_else_stays_out_of_the_pool(why, row, changes):
    assert _pool([row], **changes) == [], why


def test_the_pool_names_the_recommended_version_not_the_latest():
    """m13: under review policy the recommendation can lag the latest published version."""
    [found] = _pool([_row(recommendation={**RECOMMENDED, "version": 1}, latest=3)])
    assert found["version"] == 1
    assert install_lines([found])[0].startswith("- incident-handoff (v1): ")


def test_a_newer_recommended_version_is_a_new_candidate():
    seen = {("skill-1", "1")}
    rows = [_row(recommendation={**RECOMMENDED, "version": 2}, version=2)]
    assert len(_pool(rows, seen=lambda skill_id, version: (skill_id, version) in seen)) == 1


def test_declared_platforms_that_include_this_machine_pass_the_hint():
    spec = {"hermes": {"minimum_version": "0.1"}, "platforms": ["Linux", "darwin"]}
    assert len(_pool([_row(system_spec=spec)])) == 1
    assert len(_pool([_row(system_spec={"hermes": {"minimum_version": "0.1"}})])) == 1


def test_the_pool_is_ordered_by_recency_then_installs_and_capped():
    rows = [
        _row("old-popular", "old-popular", install_count=50,
             recommendation={**RECOMMENDED, "set_at": "2026-11-01T00:00:00Z"}),
        _row("new-quiet", "new-quiet", install_count=0,
             recommendation={**RECOMMENDED, "set_at": "2026-12-01T00:00:00Z"}),
        _row("new-popular", "new-popular", install_count=9,
             recommendation={**RECOMMENDED, "set_at": "2026-12-01T00:00:00Z"}),
    ] + [_row(f"filler-{index}", f"filler-{index}", install_count=index,
              recommendation={**RECOMMENDED, "set_at": "2026-10-01T00:00:00Z"})
         for index in range(INSTALL_POOL_LIMIT + 3)]
    found = _pool(rows)
    assert [item["slug"] for item in found[:3]] == ["new-popular", "new-quiet", "old-popular"]
    assert len(found) == INSTALL_POOL_LIMIT


def test_prompt_lines_name_slug_version_and_a_clipped_description():
    [line] = install_lines(_pool([_row(description="x" * 400)]))
    assert line.startswith("- incident-handoff (v2): ")
    assert len(line) <= 200 and line.endswith("...")
    assert install_lines([]) == []


def test_the_install_tool_schema_takes_a_slug_and_a_short_reason():
    assert INSTALL_TOOL == "wisdom_install_suggestion" and INSTALL_TOOL != TOOL
    assert INSTALL_TOOL_SCHEMA["name"] == INSTALL_TOOL
    properties = INSTALL_TOOL_SCHEMA["parameters"]["properties"]
    assert INSTALL_TOOL_SCHEMA["parameters"]["required"] == ["skill"]
    assert properties["reason"]["maxLength"] == 160
    assert "never" in INSTALL_TOOL_SCHEMA["description"].casefold()


# The controller, through the fake fork host ------------------------------------------------------

class _InstallHost(_Host):
    """The fork host of test_auto_suggest_fork plus a scripted org-recommended pool."""

    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        self.settings[INSTALL_SETTING] = True
        self.pool = [{**_pool([_row()])[0], 'owner': {'account_id': 'a'}}]
        self.pool_reads = 0
        self.pool_error: Exception | None = None
        self.install_script: list[dict] = [{"skill": "incident-handoff",
                                            "reason": "You were writing a handoff."}]
        self.install_results: list = []
        self.install_store = SuggestionStore(self.store.state, tmp_path, clock=self.clock,
                                             key=INSTALL_STATE_KEY)
        self.current = True  # What the reread of the recommended row answers.
        self.current_checks: list[tuple[str, int]] = []

    def install_pool(self):
        self.pool_reads += 1
        if self.pool_error is not None:
            raise self.pool_error
        return list(self.pool)

    def install_current(self, skill_id, version, expected=None):
        assert expected in (None, {'account_id': 'a'})
        self.current_checks.append((skill_id, version))
        return self.current

    def fork_session(self, token, prompt, **options):  # pylint: disable=arguments-differ
        handle = super().fork_session(token, prompt, **options)
        if handle is None:
            return None
        assert self.live is not None
        for args in self.install_script:
            try:
                self.install_results.append(json.loads(self.live.install_tool(
                    dict(args), turn_origin=self.origin, session_id="s1", task_id="t")))
            except PermissionError as error:
                self.install_results.append(error)
        return handle

    def build(self, **changes):  # pylint: disable=arguments-differ
        changes.setdefault('install_pool', InstallPool(
            self.install_pool, lambda: {'account_id': 'a'}))
        changes.setdefault("install_store", self.install_store)
        changes.setdefault("install_current", self.install_current)
        return super().build(**changes)


def _install_events(host):
    return [(row["event"], row["skill"]) for row in host.install_store.snapshot()["decisions"]]


def test_the_fork_sees_the_pool_and_may_call_both_tools(tmp_path):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    fork = host.forks[0]
    assert len(host.forks) == 1
    assert fork["tools"] == (TOOL, INSTALL_TOOL)
    assert "recommended by my organization" in fork["prompt"]
    assert "- incident-handoff (v2): Summarize an incident for the handoff." in fork["prompt"]
    assert INSTALL_TOOL in fork["prompt"] and "incident" in fork["prompt"]
    assert "skill-1" not in fork["prompt"], "ids and hashes stay out of the prompt"
    assert fork["max_iterations"] == 5 and host.pool_reads == 1


def test_the_forks_install_call_records_exactly_one_suggestion(tmp_path):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert host.install_results[0]["status"] == "suggested"
    [row] = host.install_store.snapshot()["pending"].values()
    assert (row["skill"], row["skill_id"], row["version"]) == ("incident-handoff", "skill-1", 2)
    assert row["reason"] == "You were writing a handoff." and row["session_id"] == "s1"
    assert row["route"]["platform"] == "cli" and row["state"] == "pending"
    assert row["description"] == "Summarize an incident for the handoff."
    assert _install_events(host) == [
        ("candidate", "incident-handoff"), ("asked", "incident-handoff"),
        ("verdict", "incident-handoff"), ("injected", "incident-handoff"),
    ]
    # A host without cards: one injected turn asks the model to show the card.
    assert host.injected == [(install_approval_prompt("incident-handoff"), "user", {})]
    assert host.install_store.snapshot()["day"]["shown"] == 1


def test_the_share_path_is_unchanged_by_an_install_suggestion(tmp_path):
    host = _InstallHost(tmp_path)
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert host.fork_results[0]["status"] == "suggested"
    assert host.install_results[0]["status"] == "suggested"
    assert [content for content, _role, _target in host.injected] == [
        approval_prompt("incident"), install_approval_prompt("incident-handoff"),
    ], "the share suggestion is still delivered first, then the install suggestion"
    assert len(host.store.snapshot()["pending"]) == 1
    assert len(host.install_store.snapshot()["pending"]) == 1


@pytest.mark.parametrize("second", [
    {"skill": "incident-handoff", "reason": "again"},  # Once per fork.
    {"skill": "other-skill", "reason": "not offered"},
])
def test_a_fork_suggests_at_most_one_offered_install(tmp_path, second):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = [{"skill": "incident-handoff", "reason": "fits"}, second]
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert host.install_results[0]["status"] == "suggested"
    assert isinstance(host.install_results[1], PermissionError)
    assert len(host.install_store.snapshot()["pending"]) == 1


def test_a_slug_outside_the_pool_is_refused_even_as_the_first_call(tmp_path):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = [{"skill": "other-skill", "reason": "x"}]
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert isinstance(host.install_results[0], PermissionError)
    assert host.install_store.snapshot()["pending"] == {}


def test_live_agent_and_other_plugins_cannot_suggest_an_install(tmp_path):
    host = _InstallHost(tmp_path)
    controller = host.build()
    with pytest.raises(PermissionError):
        controller.install_tool({"skill": "incident-handoff"}, session_id="s1")
    with pytest.raises(PermissionError):  # A fork, but no check is running.
        controller.install_tool({"skill": "incident-handoff"}, turn_origin=ORIGIN, session_id="s1")
    host.fork_script = []
    host.origin = "plugin_fork:other-plugin"
    _learn(controller)
    _turn(controller, signals=DUE)
    assert isinstance(host.install_results[0], PermissionError)
    assert host.install_store.snapshot()["pending"] == {}


def test_the_install_tool_binds_to_the_forks_own_session(tmp_path):
    """m16: a call carrying another session id is refused."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    original = host.fork_session

    def fork_session(token, prompt, **options):
        handle = original(token, prompt, **options)
        with pytest.raises(PermissionError):
            host.live.install_tool({"skill": "incident-handoff"}, turn_origin=host.origin,
                                   session_id="s2")
        host.install_results.append(json.loads(host.live.install_tool(
            {"skill": "incident-handoff"}, turn_origin=host.origin, session_id="s1")))
        return handle

    host.fork_session = fork_session
    controller = host.build()
    _turn(controller, signals=DUE)
    assert host.install_results[0]["status"] == "suggested"


def test_the_install_tool_refuses_once_the_offer_is_settled(tmp_path):
    """m17: the fork ended without a pick and the offer is settled (closed) but still the
    controller's current offer while its log rows are written; a fork-origin call in that
    window is refused."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    late: list = []
    record = host.install_store.record

    def recording(event, skill, **detail):
        if event == "verdict":
            with pytest.raises(PermissionError):
                host.live.install_tool({"skill": "incident-handoff"}, turn_origin=host.origin,
                                       session_id="s1")
            late.append(skill)
        record(event, skill, **detail)

    host.install_store.record = recording
    controller = host.build()
    _turn(controller, signals=DUE)
    assert late == ["incident-handoff"]
    assert host.install_store.snapshot()["pending"] == {}


def test_the_install_tool_refuses_an_expired_offer(tmp_path):
    """m18: a fork that outlives the offer's TTL can no longer pick."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    original = host.fork_session

    def fork_session(token, prompt, **options):
        handle = original(token, prompt, **options)
        host.clock.now += 30 * 60 + 1
        with pytest.raises(PermissionError):
            host.live.install_tool({"skill": "incident-handoff"}, turn_origin=host.origin,
                                   session_id="s1")
        return handle

    host.fork_session = fork_session
    controller = host.build()
    _turn(controller, signals=DUE)
    assert host.install_store.snapshot()["pending"] == {}


def test_share_candidates_are_held_back_when_the_share_day_is_closed(tmp_path):
    """m23: once today's share card is spent, the fork judges the pool alone; the share
    candidate is neither offered nor marked, and waits for a later day."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    assert host.store.reserve_today(1) is not None
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    fork = host.forks[0]
    assert len(host.forks) == 1 and fork["tools"] == (TOOL, INSTALL_TOOL)
    assert "These are my own Hermes skills" not in fork["prompt"]
    assert "Review incident notes." not in fork["prompt"], "the share candidate is not offered"
    assert not host.store.seen("incident", "sha-i")
    assert host.store.snapshot()["decisions"] == [], "the candidate stays queued, unseen"


def test_auto_suggest_off_stops_install_checks_too(tmp_path):
    """m40: ``auto_suggest: false`` is the switch for the whole background check."""
    host = _InstallHost(tmp_path)
    host.settings["auto_suggest"] = False
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert not host.forks and host.pool_reads == 0


def test_the_install_store_has_its_own_key_by_default(tmp_path):
    """m39: a controller built without an install store still never writes the share key."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    controller = host.build(install_store=None)
    assert controller.install_store.key == INSTALL_STATE_KEY
    _turn(controller, signals=DUE)
    assert host.store.snapshot()["decisions"] == []
    assert controller.install_store.snapshot()["decisions"], "the install log took the rows"


def test_a_finished_fork_that_picks_nothing_leaves_the_pool_for_later_sessions(tmp_path):
    """B1: "no fit" is a property of this session's work, not of the skill. Nothing durable
    is written for an unpicked entry; the next session may be the work it fits."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert not host.install_store.seen("skill-1", "2")
    assert host.install_store.state.get(INSTALL_STATE_KEY)["seen"] == {}
    assert _install_events(host)[-1] == ("verdict", "incident-handoff")
    assert host.install_store.snapshot()["pending"] == {}
    # Another session of this profile is asked about the same recommended version again.
    controller.on_llm_call(session_id="s2", side_question_token="tok2", platform="cli",
                           review_signals=DUE)
    assert len(host.forks) == 2 and host.forks[1]["tools"] == (TOOL, INSTALL_TOOL)
    assert "- incident-handoff (v2)" in host.forks[1]["prompt"]


def test_one_session_never_re_asks_about_the_same_recommended_version(tmp_path):
    """B1's cost bound: the judged set is per session, in memory."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _turn(controller, signals=DUE)
    assert len(host.forks) == 1 and host.pool_reads == 1
    _turn(controller, signals=DUE)
    assert len(host.forks) == 1, "the pool holds nothing this session has not judged"
    host.pool.append({**_pool([_row('skill-2', 'release-notes')])[0], 'owner': {'account_id': 'a'}})
    _turn(controller, signals=DUE)
    assert len(host.forks) == 2
    assert "- release-notes (v2)" in host.forks[1]["prompt"]
    assert "incident-handoff" not in host.forks[1]["prompt"]


class _PoolRuntime:  # pylint: disable=too-few-public-methods
    """A runtime whose service answers one scripted listing for the host's own pool reader."""

    def __init__(self, rows):
        self.rows = rows

    def _service(self):
        rows = self.rows
        return SimpleNamespace(binding=lambda: {"account_id": "a-1"},
                               search_skills=lambda *, listing_ttl: list(rows))

    def _close_service(self, _service):
        return None


def _offered_slugs(fork):
    return sorted(line.split(" ")[1] for line in fork["prompt"].splitlines()
                  if line.startswith("- team-skill-"))


def test_every_recommended_skill_is_offered_over_a_sessions_due_turns(tmp_path):
    """B1 (round 2): the cap is applied after the per-session judged filter, so with 20
    recommended skills and forks that pick nothing every skill is offered over a session's due
    turns, while the prompt never carries more than ``INSTALL_POOL_LIMIT`` lines."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []  # The fork finishes ok and picks nothing.
    rows = [_row(f"skill-{index:02d}", f"team-skill-{index:02d}", install_count=100 - index,
                 recommendation={**RECOMMENDED, "set_at": "2026-12-01T00:00:00Z"})
            for index in range(20)]
    controller = host.build(install_pool=auto_suggest_host._install_pool(
        _PoolRuntime(rows), host.install_store))  # The production wiring of the cap.
    offered = []
    for session in ("s1", "s1", "s1", "s2", "s2", "s3"):
        before = len(host.forks)
        controller.on_llm_call(session_id=session, side_question_token="tok", platform="cli",
                               review_signals=DUE)
        offered.append([slug for fork in host.forks[before:] for slug in _offered_slugs(fork)])
    assert [len(slugs) for slugs in offered] == [8, 8, 4, 8, 8, 8]
    assert INSTALL_POOL_LIMIT == 8
    assert max(len(_offered_slugs(fork)) for fork in host.forks) == INSTALL_POOL_LIMIT
    assert sorted(offered[0] + offered[1] + offered[2]) == sorted(
        f"team-skill-{index:02d}" for index in range(20)), "one session judges all twenty"
    assert offered[0] == offered[3] == offered[5], "each new session starts from the top"


def test_a_pick_that_is_never_shown_is_not_marked_judged(tmp_path):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert host.install_results[0]["status"] == "suggested"
    assert not host.install_store.seen("skill-1", "2"), "only a shown card is remembered"


def test_the_install_day_is_checked_before_a_fork_with_no_share_candidates(tmp_path):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    assert host.install_store.reserve_today(1) is not None  # Today's install card is spent.
    controller = host.build()
    _turn(controller, signals=DUE)
    assert not host.forks and host.pool_reads == 0, "no fork, no listing read"
    _learn(controller)
    _turn(controller, signals=DUE)
    assert len(host.forks) == 1 and host.pool_reads == 0
    assert host.forks[0]["tools"] == (TOOL,), "share alone: the pool is not judged today"
    host.settings["install_suggest_daily_limit"] = 2
    _turn(controller, signals=DUE)
    assert len(host.forks) == 2 and host.pool_reads == 1
    assert host.forks[1]["tools"] == (TOOL, INSTALL_TOOL)


def test_the_install_day_is_read_only_on_a_due_turn(tmp_path):
    """S6 (round 2): the install day is plugin state; with the default on, reading it before
    the cadence gate would cost one state read per attended turn of every session. It is read
    after the gate, on due turns only, and still before any fork starts."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.install_script = []
    state = host.install_store.state
    reads = []
    real_get = state.get

    def counting_get(key, default=None):
        reads.append(key)
        return real_get(key, default)

    state.get = counting_get
    controller = host.build()
    for _ in range(5):
        _turn(controller, signals={**DUE, "skill_review_due": False})
    _turn(controller, tools=2)  # The plugin's own counter, below its interval.
    assert INSTALL_STATE_KEY not in reads, "not due: the install store is not read"
    assert not host.forks and host.pool_reads == 0
    _turn(controller, signals=DUE)
    assert INSTALL_STATE_KEY in reads and len(host.forks) == 1
    assert host.forks[0]["tools"] == (TOOL, INSTALL_TOOL)
    # A closed day still stops the fork before the pool is read (B1).
    host.install_store.reserve_today(1)
    reads.clear()
    controller.on_llm_call(session_id="s2", side_question_token="tok", platform="cli",
                           review_signals=DUE)
    assert INSTALL_STATE_KEY in reads and len(host.forks) == 1 and host.pool_reads == 1


def test_a_pick_is_dropped_when_the_recommendation_is_gone_before_it_is_recorded(tmp_path):
    """S5: the row is reread before anything is kept; withdrawn, moved to another version or
    installed meanwhile means no pending row (and so no card)."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.current = False
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert host.install_results[0]["status"] == "suggested"
    assert host.current_checks == [("skill-1", 2)]
    assert host.install_store.snapshot()["pending"] == {}
    assert _install_events(host)[-1] == ("not_shown", "incident-handoff")
    assert host.install_store.snapshot()["decisions"][-1]["why"] == "not_recommended"


def test_a_pick_dropped_by_the_reread_is_judged_for_this_session(tmp_path):
    """S1 (round 2): the dropped pick is not marked durably and the day is not reserved, so
    without a session-side mark the same session would fork and reread it on every due turn
    (one fork per due turn all day when the detail read keeps failing). It joins the
    session's judged set instead: one fork, one reread; another session is asked again."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    host.current = False  # Not recommended any more, or the detail read keeps failing.
    controller = host.build()
    forks = []
    for _ in range(6):
        _turn(controller, signals=DUE)
        forks.append(len(host.forks))
    assert forks == [1, 1, 1, 1, 1, 1]
    assert host.current_checks == [("skill-1", 2)]
    snapshot = host.install_store.snapshot()
    assert not host.install_store.seen("skill-1", "2"), "nothing durable for a dropped pick"
    assert snapshot["day"].get("shown", 0) == 0 and not snapshot["day"].get("blocked")
    assert snapshot["pending"] == {}
    # Another session of this profile is asked (and the row reread) again.
    controller.on_llm_call(session_id="s2", side_question_token="tok2", platform="cli",
                           review_signals=DUE)
    assert len(host.forks) == 2 and "- incident-handoff (v2)" in host.forks[1]["prompt"]


@pytest.mark.parametrize("outcome", ["cancelled", "timeout"])
def test_an_interrupted_fork_judges_no_install(tmp_path, outcome):
    host = _InstallHost(tmp_path)
    host.fork_outcome = outcome
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    assert not host.install_store.seen("skill-1", "2")
    assert _install_events(host)[-1] == ("not_asked", "incident-handoff")


def test_the_check_fires_for_the_pool_alone_when_the_session_learned_nothing(tmp_path):
    host = _InstallHost(tmp_path)
    host.fork_script = []
    controller = host.build()
    _turn(controller, signals=DUE)
    fork = host.forks[0]
    assert len(host.forks) == 1
    assert fork["tools"] == (TOOL, INSTALL_TOOL)
    assert "These are my own Hermes skills" not in fork["prompt"]
    assert host.install_results[0]["status"] == "suggested"


def test_off_keeps_the_share_fork_byte_identical(tmp_path):
    """Explicit ``install_suggest: false`` (the only off value, as for ``auto_suggest``)."""
    host = _InstallHost(tmp_path)
    host.settings[INSTALL_SETTING] = False
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    fork = host.forks[0]
    assert len(host.forks) == 1
    assert host.pool_reads == 0
    assert fork["tools"] == (TOOL,) and fork["max_iterations"] == 4
    assert "recommended" not in fork["prompt"]
    assert host.install_store.snapshot()["decisions"] == []


def test_on_by_default_reads_the_pool_and_names_both_tools(tmp_path):
    """Slice 2 (Q9): unset means on, like ``auto_suggest``, now that the card ships."""
    host = _InstallHost(tmp_path)
    del host.settings[INSTALL_SETTING]
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    fork = host.forks[0]
    assert len(host.forks) == 1
    assert host.pool_reads == 1
    assert fork["tools"] == (TOOL, INSTALL_TOOL) and fork["max_iterations"] == 5
    assert "recommended" in fork["prompt"]


def test_without_a_pool_or_candidates_nothing_starts(tmp_path):
    host = _InstallHost(tmp_path)
    host.pool = []
    controller = host.build()
    _turn(controller, signals=DUE)
    assert not host.forks and host.pool_reads == 1


@pytest.mark.parametrize("error", [RuntimeError("gateway down"), PermissionError("signed out")])
def test_a_failing_pool_read_is_an_empty_pool(tmp_path, error):
    host = _InstallHost(tmp_path)
    host.pool_error = error
    host.fork_script = []
    host.install_script = []
    controller = host.build()
    _learn(controller)
    _turn(controller, signals=DUE)
    fork = host.forks[0]
    assert len(host.forks) == 1
    assert fork["tools"] == (TOOL,) and "recommended" not in fork["prompt"]


def test_the_two_stores_never_mix(tmp_path):
    host = _InstallHost(tmp_path)
    host.install_store.set_suppressed("skill-1", True, source="test")
    assert not host.store.suppressed("skill-1")
    share = host.store.state.get("wisdom-auto-suggest") or {}
    assert "skill-1" not in (share.get("suppressed") or {})
    assert "skill-1" in host.install_store.state.get(INSTALL_STATE_KEY)["suppressed"]


# The real service: pool from a Gateway page with local install state ---------------------------

class _RealHost:
    """A real ``InvocationService`` over a temp profile with a fake Gateway client.

    ``rows`` is the listing the fake Gateway answers (recommendation rows included);
    ``gateway_reads`` counts listing walks; ``bindings`` scripts what ``binding()`` answers on
    successive calls (the last value repeats).
    """

    def __init__(self, tmp_path, monkeypatch, rows):
        self.profile = ("fixture", tmp_path / "profile")
        self.root = tmp_path / "runtime-state"
        self.state = JsonState(self.root)
        self.owner = {"profile_name": self.profile[0], "profile_home": str(self.profile[1]),
                      "account_id": "account-1", "organization_id": "org-1",
                      "base_url": "https://gateway.example", "installation_id": "install-1"}
        binding = {key: self.owner[key] for key in (
            "profile_name", "profile_home", "account_id", "organization_id", "base_url")}
        self.bindings = [binding]
        self.rows = rows
        self.details: dict[str, dict] = {}
        self.gateway_reads = 0
        self.detail_reads = 0
        self.services: list = []
        self.monkeypatch = monkeypatch
        monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile", lambda: self.profile)
        monkeypatch.setattr(auto_suggest_host, "host_session", lambda: {"source": "cli"})
        # The host's per-slug skill resolver (``tools.skill_usage._find_skill_dir``), over this
        # profile's skills tree: the real reader is not importable in the plugin's own venv.
        skills = self.profile[1] / "skills"
        monkeypatch.setattr("hermes_wisdom_plugin.catalog_status.import_module", lambda _n: (
            SimpleNamespace(_find_skill_dir=lambda slug: (
                skills / slug if (skills / slug / "SKILL.md").is_file() else None))))
        self.ctx = SimpleNamespace(state=self.state, has_capability=lambda _name: True)
        self.host = SimpleNamespace(
            root=self.root, _service=self.service, _close_service=lambda value: value.close(),
            native=SimpleNamespace(auto_suggest_available=lambda _p: False,
                                   present_auto_suggest=lambda *_a: None))

    def _binding(self):
        value = self.bindings[0]
        if len(self.bindings) > 1:
            self.bindings.pop(0)
        return value

    def _list(self, **_kwargs):
        self.gateway_reads += 1
        return Model(value={"skills": self.rows, "next_cursor": None,
                            "promotion_policy": "review"},
                     skills=[Model(value=row) for row in self.rows], next_cursor=None)

    def _skill(self, skill_id):
        self.detail_reads += 1
        detail = self.details.get(skill_id)
        if detail is None:
            raise WisdomNotFound("Wisdom skill not found")
        return Model(value={"skill": detail, "versions": []}, versions=[])

    def service(self):
        value = InvocationService(self.root, self.profile, state=self.state)
        value.account = SimpleNamespace(portal_base_url="https://portal.example",
                                        organization_id="org-1")
        value.client = SimpleNamespace(list_skills=self._list, skill=self._skill,
                                       version=lambda _skill_id, _version: None,
                                       close=lambda: None)
        self.monkeypatch.setattr(value, "require_setup", lambda: None)
        self.monkeypatch.setattr(value, "discovery_owner", lambda: self.owner)
        self.monkeypatch.setattr(value, "check_owner", lambda: self.owner)
        self.monkeypatch.setattr(value, "binding", self._binding)
        self.services.append(value)
        return value

    def build(self, settings=None):
        values = {INSTALL_SETTING: True, **(settings or {})}
        return auto_suggest_host.build(self.ctx, self.host, self.profile, values.get,
                                       fork_task=FORK_TASK, installs=True)


def _real_rows(tmp_path):
    profile_home = tmp_path / "profile"
    org_root = profile_home / "skills" / "_wisdom" / org_directory_name("org-1")
    target = org_root / "installed-one"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("# Managed\n", encoding="utf-8")
    local = profile_home / "skills" / "local-twin"
    local.mkdir(parents=True)
    (local / "SKILL.md").write_text("---\nname: local-twin\ndescription: Mine.\n---\n")
    rows = [
        _row("skill-installed", "installed-one"),
        _row("skill-twin", "local-twin"),
        _row("skill-plain", "plain-skill", recommendation=None),
        _row("skill-wanted", "wanted-skill"),
    ]
    for row in rows:
        row.pop("installation_status")
    return rows, target


def test_the_host_pool_reads_the_real_listing_and_local_install_state(tmp_path, monkeypatch):
    rows, target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    first = real.service()
    first.installed.record_install({
        "skill_id": "skill-installed", "slug": "installed-one", "version": 2,
        "content_hash": "sha256:one", "baseline": {"SKILL.md": "sha256:one"},
        "target_path": str(target), "update_mode": "MANUAL", "state": "active",
        "owner": real.owner,
    })
    first.close()
    controller = real.build()
    assert controller.install_pool is not None
    found = controller.install_pool()
    assert [item["slug"] for item in found] == ["wanted-skill"]
    assert found[0]["skill_id"] == "skill-wanted" and found[0]["version"] == 2
    assert all(value._closed for value in real.services)
    # The same read, once the install log knows this version: nothing left to suggest.
    controller.install_store.mark_seen("skill-wanted", "2", "asked")
    assert controller.install_pool() == []


def test_the_pool_reads_the_shared_listing_cache_with_its_own_fifteen_minute_bound(
        tmp_path, monkeypatch):
    """S3: no second cache. The pool walks the Gateway once per quarter hour per binding,
    through the ``ListingCache`` every catalog reader shares; the catalog's own 60 s bound
    is that reader's, not the pool's."""
    rows, _target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    clock = [1000.0]
    monkeypatch.setattr(listing_cache.SHARED, "_clock", lambda: clock[0])
    controller = real.build()
    assert INSTALL_LISTING_TTL_SECONDS == 15 * 60
    assert "wanted-skill" in [item["slug"] for item in controller.install_pool()]
    clock[0] += 120.0  # Past the catalog reader's bound, inside the pool's.
    assert "wanted-skill" in [item["slug"] for item in controller.install_pool()]
    assert real.gateway_reads == 1, "the second pool read is served from the shared cache"
    catalog = real.service()
    catalog.search_skills()  # The Wisdom tab's reader: its 60 s bound has lapsed.
    catalog.close()
    assert real.gateway_reads == 2
    clock[0] += 15 * 60 + 1  # Past the pool's bound on the catalog's walk: it walks again.
    controller.install_pool()
    assert real.gateway_reads == 3
    # A Gateway write made by this process drops the shared walk for the pool too.
    listing_cache.invalidate()
    controller.install_pool()
    assert real.gateway_reads == 4


def test_the_host_pool_is_empty_before_enrollment(tmp_path, monkeypatch):
    profile = ("fixture", tmp_path / "profile")
    state = JsonState(tmp_path / "state")

    def service():
        def require_setup():
            raise WisdomValidationError("Run hermes wisdom setup in your terminal first",
                                        code="setup_required")
        return SimpleNamespace(binding=lambda: {"account_id": "a"},
                               search_skills=lambda **_kwargs: require_setup(),
                               close=lambda: None)

    monkeypatch.setattr(auto_suggest_host, "host_session", lambda: {"source": "cli"})
    ctx = SimpleNamespace(state=state, has_capability=lambda _name: True)
    host = SimpleNamespace(root=tmp_path, _service=service,
                           _close_service=lambda value: value.close(),
                           native=SimpleNamespace(auto_suggest_available=lambda _p: False,
                                                  present_auto_suggest=lambda *_a: None))
    controller = auto_suggest_host.build(ctx, host, profile, lambda key, default: (
        True if key == INSTALL_SETTING else default), fork_task=FORK_TASK, installs=True)
    assert controller.install_pool() == []


@pytest.mark.parametrize("why, detail, status", [
    ("still recommended at v2, not installed", _row(), "not_installed"),
    ("recommendation withdrawn", _row(recommendation=None), "not_installed"),
    ("recommended at another version now", _row(recommendation={**RECOMMENDED, "version": 3},
                                               latest=3), "not_installed"),
    ("archived", _row(state="archived"), "not_installed"),
    ("installed meanwhile", _row(), "installed"),
    ("the detail names another skill", _row("skill-other"), "not_installed"),
    ("gone", None, "not_installed"),
])
def test_the_host_rereads_the_recommended_row_by_skill_id(tmp_path, monkeypatch, why, detail,
                                                           status):
    """S5: ``install_current`` reads the Gateway detail (its ``skill.recommendation``) and the
    local installation status again; only the exact recommended version, active and
    ``not_installed``, is current."""
    rows, target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    if detail is not None:
        detail = {key: value for key, value in detail.items() if key != "installation_status"}
        real.details["skill-1"] = detail
    if status == "installed":
        first = real.service()
        first.installed.record_install({
            "skill_id": "skill-1", "slug": "incident-handoff", "version": 2,
            "content_hash": "sha256:one", "baseline": {"SKILL.md": "sha256:one"},
            "target_path": str(target), "update_mode": "MANUAL", "state": "active",
            "owner": real.owner,
        })
        first.close()
    controller = real.build()
    assert controller.install_current is not None
    expected = why.startswith("still recommended")
    assert controller.install_current("skill-1", 2) is expected, why
    assert real.detail_reads == 1
    assert all(value._closed for value in real.services)


def test_the_host_pool_is_empty_when_the_owner_changes_during_the_read(tmp_path, monkeypatch):
    """m26: the owner is rechecked after the listing read, not only before it."""
    rows, _target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    real.bindings = [real.bindings[0], {**real.bindings[0], "account_id": "account-2"}]
    controller = real.build()
    assert controller.install_pool() == []
    assert real.gateway_reads == 1


def test_the_host_keeps_install_memory_under_its_own_state_key(tmp_path, monkeypatch):
    """m30: Never for a team skill never lands in the share store."""
    rows, _target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    controller = real.build()
    assert controller.install_store.key == INSTALL_STATE_KEY
    controller.install_store.set_suppressed("skill-wanted", True, source="test")
    assert "skill-wanted" in (real.state.get(INSTALL_STATE_KEY) or {})["suppressed"]
    assert not (real.state.get("wisdom-auto-suggest") or {}).get("suppressed")
    assert "skill-wanted" not in [item["slug"] for item in controller.install_pool()]


def test_the_host_reread_fails_closed_on_an_owner_change(tmp_path, monkeypatch):
    rows, _target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    real.details["skill-1"] = {key: value for key, value in _row().items()
                               if key != "installation_status"}
    real.bindings = [real.bindings[0], {**real.bindings[0], "account_id": "account-2"}]
    controller = real.build()
    assert controller.install_current("skill-1", 2) is False


def test_the_pool_is_wired_only_with_the_fork_task(tmp_path, monkeypatch):
    """S2: no auxiliary task, no install tool (``__init__``), so no pool either."""
    rows, _target = _real_rows(tmp_path)
    real = _RealHost(tmp_path, monkeypatch, rows)
    controller = auto_suggest_host.build(real.ctx, real.host, real.profile,
                                         lambda key, default: True, fork_task=None,
                                         installs=True)
    assert controller.install_pool is None and not controller._installs_on()
    controller = auto_suggest_host.build(real.ctx, real.host, real.profile,
                                         lambda key, default: True, fork_task=FORK_TASK)
    assert controller.install_pool is None, "the tool was not registered: no pool"
