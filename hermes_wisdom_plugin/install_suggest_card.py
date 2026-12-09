"""The install suggestion card: Slack/Telegram, Desktop chat, and the words they share.

One card for one pending install suggestion (``auto_suggest.AutoSuggest._deliver_install``):
"Your team recommends <slug>", the author description, Hermes's reason, and three choices.
Install turns the card into the normal install review in place (files, compatibility, scanner
verdict and findings, acknowledgement bound to the exact findings, then the executor), after
the recommended row is reread; a recommendation that changed since the card was shown closes
the card instead. Not now dismisses this recommended version; Don't suggest this skill again
suppresses the team skill until the owner allows it. Both write the install store only. The
callback allowlist is the projected view, so an old or forged control is refused.
"""
# pylint: disable=protected-access

from __future__ import annotations

import copy
from typing import Any, Callable

from .auto_suggest import SuggestionStore
from .errors import WisdomConflict, WisdomError, WisdomValidationError
from .install_suggest import (
    INSTALL_STATE_KEY, install_card_title, install_recommended, install_reference,
)
from .native_review import (
    OPERATION_CARDS, NativeAction, NativeItem, NativeView, OperationCard, _safe,
)
from .top_skills import clean_text

OPERATION = "install_suggest"
INSTALL = "installsuggest.install"
DISMISS = "installsuggest.dismiss"
NEVER = "installsuggest.never"
CONTROLS = (("Install", INSTALL), ("Not now", DISMISS), ("Don't suggest this skill again", NEVER))
LABELS = dict((action, label) for label, action in CONTROLS)
QUESTION = "Install it?"
STALE = ("This recommendation changed since the card was shown (withdrawn, moved to another "
         "version, or already installed). Nothing was installed.")


def install_card_plan(suggestion: dict[str, Any]) -> dict[str, Any]:
    """The facts the card shows and the choice handlers need."""
    return {
        "operation": OPERATION, "allowed": False,
        "skill_name": clean_text(suggestion.get("skill"), 64),
        "skill_id": str(suggestion.get("skill_id") or ""),
        "version": int(suggestion.get("version") or 0),
        "description": clean_text(suggestion.get("description")),
        "reason": clean_text(suggestion.get("reason"), 160),
        "suggestion_id": str(suggestion.get("id") or ""),
    }


def install_suggest_view(record: dict[str, Any]) -> NativeView:
    """Pending: the three choices. Done: one line that says what happened."""
    raw_plan, raw_result = record.get("plan"), record.get("result")
    plan: dict[str, Any] = raw_plan if isinstance(raw_plan, dict) else {}
    name = _safe(plan.get("skill_name"))
    choice = raw_result.get("choice") if isinstance(raw_result, dict) else None
    if record.get("state") == "completed" and choice == "dismiss":
        return NativeView("Not installed", f"Hermes won't suggest this version of {name} again.",
                          dismissed=True)
    if record.get("state") == "completed" and choice == "never":
        return NativeView("Not installed", f"Hermes won't suggest {name} again. To undo: "
                          f"/wisdom suggestions allow install:{name}", dismissed=True)
    if record.get("state") == "completed" and choice == "stale":
        return NativeView("Not installed", STALE, dismissed=True)
    if record.get("state") != "pending":
        return NativeView("Hermes Collective Wisdom", f"Suggestion for {name} closed.",
                          dismissed=True)
    detail = [line for line in (
        plan.get("description") and _safe(plan.get("description")),
        plan.get("reason") and "Hermes's reason: " + _safe(plan.get("reason")),
    ) if line]
    return NativeView(
        "📥 " + install_card_title({"skill": name}),
        f"A team skill your organization marked Recommended (v{int(plan.get('version') or 0)}). "
        "Install opens the review first; nothing is installed until you confirm it.",
        [NativeItem(name, "\n".join(detail), literal_detail=True)],
        # Not now, then Install rightmost; Don't suggest again is a quiet link below them.
        actions=[NativeAction(LABELS[DISMISS], DISMISS, align="right"),
                 NativeAction(LABELS[INSTALL], INSTALL, primary=True, align="right"),
                 NativeAction(LABELS[NEVER], NEVER, row=1, link=True, align="right")],
        prompt=QUESTION,
    )


def install_store(controller: Any) -> SuggestionStore:
    """The install suggestion store of the native controller's profile."""
    return SuggestionStore(controller.state.state, controller.state.root, clock=controller.clock,
                           key=INSTALL_STATE_KEY)


def install_still_recommended(service: Any, skill_id: str, version: int) -> bool:
    """Reread the recommended row through ``service.skill_detail``; any failure is not current."""
    try:
        return install_recommended(service.skill_detail(skill_id), skill_id, int(version))
    except WisdomError:
        return False


def act_install_suggest(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    controller: Any, record: dict[str, Any], action: str, service: Any, invocation: Any,
    authority: Any,
) -> dict[str, Any]:
    """Apply one owner choice exactly once; the record is already owner-checked."""
    if authority() is not True:
        raise WisdomConflict("Collective Wisdom route changed")
    if action in {DISMISS, NEVER}:
        return _decline(controller, record, "dismiss" if action == DISMISS else "never",
                        invocation.platform)
    if action != INSTALL:
        raise WisdomValidationError("Collective Wisdom action was not recognized")
    return _install(controller, record, service, invocation)


def _decline(controller: Any, record: dict[str, Any], choice: str, source: str) -> dict[str, Any]:
    plan = record["plan"]
    done = {**record, "state": "completed", "result": {"choice": choice},
            "display_ready": False, "updated_at": controller.clock()}
    if not controller.state.compare_replace(record, done):
        raise WisdomConflict("Collective Wisdom review changed; open it again")
    store = install_store(controller)
    row_state = "dismissed" if choice == "dismiss" else "never"
    store.transition(plan["suggestion_id"], "presented", row_state)
    if choice == "dismiss":
        store.dismiss(plan["skill_id"], str(plan["version"]), source=source,
                      label=plan["skill_name"])
    else:
        store.set_suppressed(plan["skill_id"], True, source=source, label=plan["skill_name"])
    return copy.deepcopy(done)


def _install(controller: Any, record: dict[str, Any], service: Any,
             invocation: Any) -> dict[str, Any]:
    """Turn this card into the normal install review, in place, after the reread."""
    plan = record["plan"]
    claimed = {**record, "state": "preparing", "effect_action": INSTALL,
               "updated_at": controller.clock()}
    if not controller.state.compare_replace(record, claimed):
        raise WisdomConflict("Collective Wisdom review changed; open it again")
    store = install_store(controller)
    if not install_still_recommended(service, plan["skill_id"], plan["version"]):
        done = {**claimed, "state": "completed", "result": {"choice": "stale"},
                "display_ready": False}
        if not controller.state.compare_replace(claimed, done):
            raise WisdomConflict("Collective Wisdom review changed; open it again")
        store.transition(plan["suggestion_id"], "presented", "closed", stale=True)
        store.record("not_installed", plan["skill_name"], skill_id=plan["skill_id"],
                     version=plan["version"], why="not_recommended", source=invocation.platform)
        return copy.deepcopy(done)
    try:
        review = controller.request_install(service, invocation, install_reference({
            "skill_id": plan["skill_id"], "version": plan["version"]}))
    except Exception:
        controller.state.compare_replace(claimed, record)
        raise
    # The install review takes over this card; its unposted twin is retired.
    merged = {**review, "id": record["id"], "message_id": record["message_id"],
              "created_at": record["created_at"], "display_ready": False,
              "install_suggest": copy.deepcopy(plan)}
    replaced = controller.state.compare_replace(claimed, merged)
    controller.state.compare_replace(review, {**review, "state": "cancelled"})
    if not replaced:
        raise WisdomConflict("Collective Wisdom review changed; open it again")
    store.transition(plan["suggestion_id"], "presented", "confirmed")
    store.record("choice", plan["skill_name"], choice="install", skill_id=plan["skill_id"],
                 version=plan["version"], source=invocation.platform)
    return copy.deepcopy(merged)


OPERATION_CARDS[OPERATION] = OperationCard(install_suggest_view, act_install_suggest)


# The same card in the Desktop chat (the plugin's ``::wisdom-install{id="..."}`` directive).
# The suggestion row in the install store is the card's only record; the copy is the messaging
# card's, projected from ``install_suggest_view``.
DESKTOP_SOURCE = "desktop"
DESKTOP_CHOICES = {INSTALL: "install", DISMISS: "dismiss", NEVER: "never"}


def _desktop_open(store: SuggestionStore, row: dict[str, Any]) -> bool:
    return (row.get("state") == "presented" and row.get("expires_at", 0) > store.clock()
            and not store.suppressed(str(row.get("skill_id") or "")))


def _desktop_record(store: SuggestionStore, row: dict[str, Any]) -> dict[str, Any]:
    plan = install_card_plan(row)
    if _desktop_open(store, row):
        return {"state": "pending", "plan": plan}
    if row.get("state") == "dismissed":
        return {"state": "completed", "plan": plan, "result": {"choice": "dismiss"}}
    if row.get("state") == "never" or store.suppressed(plan["skill_id"]):
        return {"state": "completed", "plan": plan, "result": {"choice": "never"}}
    if row.get("stale"):
        return {"state": "completed", "plan": plan, "result": {"choice": "stale"}}
    return {"state": "closed", "plan": plan}


def _view_json(view: NativeView) -> dict[str, Any]:
    return {
        "title": view.title, "summary": view.summary, "notice": view.notice,
        "prompt": view.prompt,
        "items": [{"title": item.title, "detail": item.detail} for item in view.items],
        "actions": [{"label": action.label, "choice": DESKTOP_CHOICES[action.action],
                     "primary": action.primary, "link": action.link}
                    for action in view.actions if action.action in DESKTOP_CHOICES],
    }


def desktop_install_card(store: SuggestionStore, row: dict[str, Any]) -> dict[str, Any]:
    """The card the Desktop chat shows for one install suggestion row.

    ``confirmed``: the Desktop plugin walks the install review in the card against
    ``reference`` (`POST /install/review`, acknowledgements, `POST /install/confirm`).
    ``installed``: the review was confirmed and applied.
    """
    name = _safe(clean_text(row.get("skill"), 64))
    if row.get("state") == "confirmed":
        return {"state": "confirmed", "kind": "install", "reference": install_reference(row),
                "skill": name, "skill_id": str(row.get("skill_id") or ""),
                "version": int(row.get("version") or 0),
                **_view_json(NativeView("Hermes Collective Wisdom",
                                        f"{name}: you chose {LABELS[INSTALL]}."))}
    if row.get("state") == "installed":
        return {"state": "settled", "kind": "install", **_view_json(NativeView(
            "Hermes Collective Wisdom", name, [NativeItem(
                "Installed", f"{name} is installed from your team's catalog.")]))}
    record = _desktop_record(store, row)
    return {"state": "pending" if record["state"] == "pending" else "settled", "kind": "install",
            **_view_json(install_suggest_view(record))}


def desktop_install_answer(store: SuggestionStore, row: dict[str, Any], choice: str,
                           current: Callable[[str, int], bool]) -> dict[str, Any]:
    """Apply one owner choice from the Desktop install card exactly once.

    Not now and Don't suggest again write what ``/wisdom suggestions dismiss|never install:<slug>``
    write. Install rereads the recommended row through ``current(skill_id, version)``: when it
    still holds, the row becomes ``confirmed`` and the card walks the install review; otherwise
    the card closes as stale. ``cancel`` (the review's Cancel) reopens the choices; ``installed``
    (the Desktop confirmed and applied the review) settles the card.
    """
    suggestion_id = str(row["id"])
    skill_id, version = str(row.get("skill_id") or ""), int(row.get("version") or 0)
    if choice == "cancel":
        if store.transition(suggestion_id, "confirmed", "presented") is None:
            raise WisdomConflict("Collective Wisdom suggestion is no longer open")
        return desktop_install_card(store, store.get(suggestion_id) or row)
    if choice == "installed":
        if store.transition(suggestion_id, "confirmed", "installed") is None:
            raise WisdomConflict("Collective Wisdom suggestion is no longer open")
        store.record("installed", str(row.get("skill") or ""), skill_id=skill_id,
                     version=version, source=DESKTOP_SOURCE)
        return desktop_install_card(store, store.get(suggestion_id) or row)
    if choice not in DESKTOP_CHOICES.values():
        raise WisdomValidationError("Collective Wisdom action was not recognized")
    claimed = {"dismiss": "dismissed", "never": "never", "install": "preparing"}[choice]
    if not _desktop_open(store, row) or store.transition(
            suggestion_id, "presented", claimed) is None:
        raise WisdomConflict("Collective Wisdom suggestion is no longer open")
    name = str(row.get("skill") or "")
    if choice == "dismiss":
        store.dismiss(skill_id, str(version), source=DESKTOP_SOURCE, label=name)
    elif choice == "never":
        store.set_suppressed(skill_id, True, source=DESKTOP_SOURCE, label=name)
    elif current(skill_id, version) is not True:
        store.transition(suggestion_id, "preparing", "closed", stale=True)
        store.record("not_installed", name, skill_id=skill_id, version=version,
                     why="not_recommended", source=DESKTOP_SOURCE)
    else:
        store.transition(suggestion_id, "preparing", "confirmed")
        store.record("choice", name, choice="install", skill_id=skill_id, version=version,
                     source=DESKTOP_SOURCE)
    return desktop_install_card(store, store.get(suggestion_id) or row)
