"""The Slack/Telegram card for one automatic share suggestion.

Three choices, bound to the owner's private chat: Share turns this card into the
normal share review in place (package, scanner findings, acknowledge, exact
consent); Not now dismisses this revision; Don't ask again for this skill stops
suggestions for it until the owner allows it again. The callback allowlist is
the projected view, so an old or forged control is refused.
"""
# pylint: disable=protected-access

from __future__ import annotations

import copy
from typing import Any

from .auto_suggest import SuggestionStore
from .access import APPROVAL, CONNECT, message as access_message
from .connection import authority_lost, eligible, exact_source, retire, suggestions_allowed
from .errors import ShareCopyError, WisdomAuthError, WisdomConflict, WisdomValidationError
from .native_review import (
    _SHARE_HANDLING, OPERATION_CARDS, NativeAction, NativeItem, NativeView, OperationCard,
    _refused_preparation, _safe, _suggest_prepared_view,
)
from .package import SkillRefusal
from .publication_copy import publication_copy
from .top_skills import clean_text

OPERATION = "auto_suggest"
SHARE = "autosuggest.share"
DISMISS = "autosuggest.dismiss"
NEVER = "autosuggest.never"
CONTROLS = (("Share", SHARE), ("Not now", DISMISS), ("Don't ask again for this skill", NEVER))
LABELS = dict((action, label) for label, action in CONTROLS)
QUESTION = "Share it with your team?"


# What Hermes recorded about the skill in the session it was suggested from. A load is not a
# successful use and an edit is not an improvement, so the words claim neither.
SESSION_USE = {"created": "It was created in this session.",
               "patched": "It was changed in this session.",
               "edited": "It was changed in this session.",
               "loaded": "Hermes loaded it in this session."}


def _usage(suggestion: dict[str, Any]) -> dict[str, Any]:
    """The recorded session action and use count, each only when Hermes has a real value."""
    action, uses = suggestion.get("action"), suggestion.get("uses")
    return {**({"action": action} if isinstance(action, str) and action in SESSION_USE else {}),
            **({"uses": uses} if isinstance(uses, int) and not isinstance(uses, bool)
               and uses > 0 else {})}


def card_plan(suggestion: dict[str, Any]) -> dict[str, Any]:
    """The facts the card shows and the choice handlers need."""
    return {
        "operation": OPERATION, "allowed": False,
        "skill_name": clean_text(suggestion.get("skill"), 64),
        "description": clean_text(suggestion.get("description")),
        "reason": clean_text(suggestion.get("reason"), 160),
        "content_hash": str(suggestion.get("content_hash") or ""),
        "suggestion_id": str(suggestion.get("id") or ""),
        **_usage(suggestion),
    }


def record_parts(record: dict[str, Any]) -> tuple[dict[str, Any], str, str | None]:
    """A suggestion card record's plan, the safe skill name and the owner's choice, if any."""
    raw_plan, raw_result = record.get("plan"), record.get("result")
    plan: dict[str, Any] = raw_plan if isinstance(raw_plan, dict) else {}
    choice = raw_result.get("choice") if isinstance(raw_result, dict) else None
    return plan, _safe(plan.get("skill_name")), choice


def closed_view(name: str) -> NativeView:
    """A suggestion card that is neither pending nor answered by the owner."""
    return NativeView("Hermes Collective Wisdom", f"Suggestion for {name} closed.", dismissed=True)


def pending_detail(plan: dict[str, Any]) -> str:
    """The description and Hermes's reason, each on its own line when present."""
    return "\n".join(line for line in (
        plan.get("description") and _safe(plan.get("description")),
        plan.get("reason") and "Hermes's reason: " + _safe(plan.get("reason")),
    ) if line)


def why_now(plan: dict[str, Any]) -> str:
    """What Hermes recorded, in plain words: the session action and the all-time load count
    (Hermes's ``use_count``), or "" when Hermes has neither."""
    usage = _usage(plan)
    uses = usage.get("uses")
    count = uses and ("It has been loaded once so far." if uses == 1
                      else f"It has been loaded {uses} times so far.")
    return " ".join(part for part in (SESSION_USE.get(usage.get("action", "")), count) if part)


def _in_words(name: str) -> str:
    """A skill name as words ("incident-notes" -> "Incident notes"), for a card with nothing
    else to say what it is."""
    words = " ".join(name.replace("-", " ").replace("_", " ").split())
    return words[:1].upper() + words[1:]


def story_items(plan: dict[str, Any], name: str) -> list[NativeItem]:
    """What it does, why Hermes suggests it and why now, each when known. The raw name is
    not part of the story; it is shown in words only when there is no description."""
    rows = ((("What it does", plan.get("description")) if plan.get("description")
             else ("What it is", _in_words(name))),
            ("Why Hermes suggests it", plan.get("reason")), ("Why now", why_now(plan)))
    return [NativeItem(title, _safe(value), literal_detail=True) for title, value in rows if value]


def auto_suggest_view(record: dict[str, Any]) -> NativeView:
    """Pending: the three choices. Done: one line that says what happened."""
    plan, name, choice = record_parts(record)
    if record.get("state") == "completed" and choice == "dismiss":
        return NativeView("Not shared", f"Hermes won't suggest this version of {name} again.",
                          dismissed=True)
    if record.get("state") == "completed" and choice == "never":
        return NativeView("Not shared", f"Hermes won't suggest {name} again. To undo: "
                          f"/wisdom suggestions allow {name}", dismissed=True)
    if record.get("state") != "pending":
        return closed_view(name)
    return NativeView(
        "📤 Something that could help your team",
        "Your teammates could reuse this approach instead of starting from scratch.",
        story_items(plan, name),
        # Not now, then Share rightmost; Don't ask again is a quiet link below them.
        actions=[NativeAction(LABELS[DISMISS], DISMISS, align="right"),
                 NativeAction(LABELS[SHARE], SHARE, primary=True, align="right"),
                 NativeAction(LABELS[NEVER], NEVER, row=1, link=True, align="right")],
        prompt=QUESTION,
    )


def _store(controller: Any) -> SuggestionStore:
    return SuggestionStore(controller.state.state, controller.state.root, clock=controller.clock)


def owner_choice(action: str, authority: Any, *, dismiss: str, never: str, confirm: str) -> str:
    """One card control to ``dismiss``, ``never`` or ``confirm``; a changed route or an unknown
    (old, forged) control is refused."""
    if authority() is not True:
        raise WisdomConflict("Collective Wisdom route changed")
    if action in {dismiss, never}:
        return "dismiss" if action == dismiss else "never"
    if action != confirm:
        raise WisdomValidationError("Collective Wisdom action was not recognized")
    return "confirm"


def complete_record(controller: Any, record: dict[str, Any], choice: str) -> dict[str, Any]:
    """Settle a pending card record with the owner's choice, exactly once."""
    done = {**record, "state": "completed", "result": {"choice": choice},
            "display_ready": False, "updated_at": controller.clock()}
    if not controller.state.compare_replace(record, done):
        raise WisdomConflict("Collective Wisdom review changed; open it again")
    return done


def claim_record(controller: Any, record: dict[str, Any], action: str) -> dict[str, Any]:
    """Mark a pending card record as preparing its review, exactly once."""
    claimed = {**record, "state": "preparing", "effect_action": action,
               "updated_at": controller.clock()}
    if not controller.state.compare_replace(record, claimed):
        raise WisdomConflict("Collective Wisdom review changed; open it again")
    return claimed


def native_offer(store, record, service, *, state='presented'):
    """The review and its delivery reservation must still describe the same offer."""
    plan = record['plan']
    row = store.get(plan['suggestion_id']) or {}
    if (row.get('state') != state or row.get('owner') != record['owner']
            or row.get('skill') != plan['skill_name'] or row.get('expires_at', 0) <= store.clock()
            or row.get('route', {}).get('kind') != 'messaging'):
        return None
    if 'local_home' not in row['owner'] and not eligible(service, 'skill_id' in plan):
        retire(store, row)
        return None
    if 'skill_id' in plan:
        if (row.get('kind') != 'install' or row.get('skill_id') != plan['skill_id']
                or row.get('version') != plan['version']
                or not suggestions_allowed(service, 'install_suggest')):
            return None
    else:
        if row.get('content_hash') != plan['content_hash'] or not suggestions_allowed(service):
            return None
    return row if store.allows(row, reserved=True) else None


def confirm_offer(store, row, **fields):
    """Never record or adopt a successful choice after losing its reservation."""
    if not store.transition(row['id'], 'preparing', 'confirmed',
                            expected_row={**row, 'state': 'preparing'}, **fields):
        raise WisdomConflict('This suggestion has changed.')


def adopt_review(controller: Any, record: dict[str, Any], claimed: dict[str, Any],  # pylint: disable=too-many-arguments
                 request: Any, *, current: Any, store=None) -> dict[str, Any]:
    """Request the review; it takes over this card and its unposted twin is retired. A refused
    request puts the pending record back."""
    sid = record['plan'].get('suggestion_id')
    reserved = None
    try:
        if store is not None:
            reserved = store.transition(sid, 'presented', 'preparing', expected_row=store.get(sid))
            if reserved is None:
                raise WisdomConflict('This suggestion has changed.')
        if not current():
            raise WisdomAuthError('This suggestion has changed.')
        review = request()
        controller.state.compare_replace(review, {**review, "state": "cancelled"})
        if not current():
            raise WisdomAuthError('This suggestion has changed.')
        if reserved is not None:
            confirm_offer(store, reserved)
    except Exception as error:
        lost = authority_lost(error)
        if store is not None and reserved is not None:
            store.transition(sid, 'preparing', 'closed' if lost else 'presented',
                             expected_row=reserved)
        restored = {**record, 'state': 'cancelled'} if lost else record
        controller.state.compare_replace(claimed, restored)
        raise
    merged = {**review, "id": record["id"], "message_id": record["message_id"],
              "created_at": record["created_at"], "display_ready": False,
              ('install_suggest' if record['operation'] == 'install_suggest' else OPERATION):
                  copy.deepcopy(record["plan"])}
    replaced = controller.state.compare_replace(claimed, merged)
    if not replaced:
        raise WisdomConflict("Collective Wisdom review changed; open it again")
    return merged


def act_auto_suggest(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    controller: Any, record: dict[str, Any], action: str, service: Any, invocation: Any,
    authority: Any,
) -> dict[str, Any]:
    """Apply one owner choice exactly once; the record is already owner-checked."""
    choice = owner_choice(action, authority, dismiss=DISMISS, never=NEVER, confirm=SHARE)
    if choice != "confirm":
        return _decline(controller, record, choice, invocation.platform)
    return _confirm(controller, record, service, invocation, authority)


def _decline(controller: Any, record: dict[str, Any], choice: str, source: str) -> dict[str, Any]:
    plan = record["plan"]
    done = complete_record(controller, record, choice)
    if choice == "dismiss":
        _store(controller).dismiss(plan["skill_name"], plan["content_hash"], source=source)
    else:
        _store(controller).set_suppressed(plan["skill_name"], True, source=source)
    return copy.deepcopy(done)


def _unchanged(controller, record, service, state):
    plan = record['plan']
    store = _store(controller)
    name, digest = plan['skill_name'], plan['content_hash']
    if plan.get('manual') is True:
        return (service.share_candidate(name) or {}).get('content_hash') == digest
    return (native_offer(store, record, service, state=state) is not None
            and exact_source(service, name, digest))


def _confirm(controller: Any, record: dict[str, Any], service: Any,
             invocation: Any, authority: Any) -> dict[str, Any]:
    """Turn this card into the normal share review, in place."""
    plan = record["plan"]
    if 'local_home' in record['owner']:
        record = _connect(controller, record, service, authority)
        if 'local_home' in record['owner']:
            return record
    claimed = claim_record(controller, record, SHARE)

    def current():
        return (authority() is True and controller.clock() < record['expires_at']
                and controller.load(record['id']) == claimed
                and _unchanged(controller, record, service, 'preparing')
                and controller.display_current(claimed, service, invocation, authority)
                and authority() is True)

    merged = adopt_review(controller, record, claimed, lambda: controller.request_suggest(
        service, invocation, plan["skill_name"], may_apply=current),
        current=current, store=None if plan.get('manual') else _store(controller))
    if not plan.get('manual'):
        _store(controller).record("choice", plan["skill_name"], choice="share",
                                  source=invocation.platform)
    return copy.deepcopy(merged)


OPERATION_CARDS[OPERATION] = OperationCard(auto_suggest_view, act_auto_suggest)


def _connect(controller, record, service, authority):
    state = service.access()['state']
    if state == 'unavailable':
        raise WisdomAuthError(access_message(state))
    updated = {**record, 'operation': 'connect', 'display_ready': False}
    if state in {'ready', 'signed_out'} and not _unchanged(
            controller, record, service, 'presented'):
        updated.update(state='completed')
    elif state == 'ready':
        updated = {**record, 'owner': service.binding()}
        if not record['plan'].get('manual'):
            store = _store(controller)
            row = native_offer(store, record, service)
            if not row or not authority() or not store.transition(
                    row['id'], 'presented', 'presented', expected_row=row, owner=updated['owner']):
                raise WisdomConflict('This suggestion has changed.')
    elif state != 'signed_out':
        updated.update(state='completed', problem=state)
    if not authority() or not controller.state.compare_replace(record, updated):
        raise WisdomConflict('This suggestion has changed.')
    return updated


def _connect_view(record):
    if record.get('problem'):
        return NativeView('Not shared', access_message(record['problem']), dismissed=True)
    if record['state'] != 'pending':
        return NativeView('Suggestion closed', 'Nothing was shared.', dismissed=True)
    return NativeView('Connect with Nous', CONNECT, notice=APPROVAL,
                      actions=[NativeAction('Back from sign-in', 'connect.return', primary=True),
                               NativeAction('Cancel', 'cancel')])


def _return(controller, record, action, service, invocation, authority):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    if action != 'connect.return' or not authority():
        raise WisdomAuthError('This suggestion has changed.')
    return _confirm(controller, record, service, invocation, authority)


OPERATION_CARDS['connect'] = OperationCard(_connect_view, _return)


# The same card in the Desktop chat (the plugin's ``::wisdom-share{id="..."}`` directive).
# The suggestion row in the SuggestionStore is the card's only record; the copy is the
# messaging card's, projected from ``auto_suggest_view``.
DESKTOP_SOURCE = "desktop"
DESKTOP_CHOICES = {SHARE: "share", DISMISS: "dismiss", NEVER: "never"}


def _desktop_open(store: SuggestionStore, row: dict[str, Any]) -> bool:
    return (row.get("state") == "presented" and row.get("expires_at", 0) > store.clock()
            and store.allows(row))


def _desktop_record(store: SuggestionStore, row: dict[str, Any]) -> dict[str, Any]:
    """The native record ``auto_suggest_view`` projects for this suggestion row."""
    plan = card_plan(row)
    if _desktop_open(store, row):
        return {"state": "pending", "plan": plan}
    if row.get("state") == "dismissed":
        return {"state": "completed", "plan": plan, "result": {"choice": "dismiss"}}
    if row.get("state") == "never" or store.suppressed(plan["skill_name"]):
        return {"state": "completed", "plan": plan, "result": {"choice": "never"}}
    return {"state": "closed", "plan": plan}


def _view_json(view: NativeView) -> dict[str, Any]:
    # Retry on a "Skill needs attention" card prepares the draft again, like Share.
    choices = {**DESKTOP_CHOICES, "suggest.refresh": "share", "suggest.resume": "resume"}
    return {
        "title": view.title, "summary": view.summary, "notice": view.notice,
        "prompt": view.prompt,
        "items": [{"title": item.title, "detail": item.detail} for item in view.items],
        "actions": [{"label": action.label, "choice": choices[action.action],
                     "primary": action.primary or action.action == "suggest.refresh",
                     "link": action.link}
                    for action in view.actions if action.action in choices],
    }


def _confirmed_card(row: dict[str, Any], publication: dict[str, Any] | None) -> dict[str, Any]:
    """After Share: the draft's review in the card, or how it ended (kept or submitted)."""
    name = _safe(clean_text(row.get("skill"), 64))
    draft = {"draft_id": str(row.get("draft_id") or ""), "skill": name}
    if row.get("kept"):
        if row.get("uploaded_private"):
            return {"state": "settled", **_view_json(NativeView(
                "Hermes Collective Wisdom", name, [NativeItem(
                    "Not shared", "The private upload is retained. Nothing was shared with "
                    "your team. Resume review here to continue.")],
                actions=[NativeAction("Resume review", "suggest.resume")]))}
        return {"state": "settled", **_view_json(NativeView(
            "Hermes Collective Wisdom", name, [NativeItem(
                "Draft kept", "This skill is still a local draft. Nothing was shared. "
                "Resume it from Contribute in Collective Wisdom.")]))}
    if isinstance(publication, dict) and publication.get("phase") == "policy_review_required":
        return {"state": "review_required", **draft,
                "operation_id": str(publication.get("operation_id") or ""),
                **_view_json(NativeView("Hermes Collective Wisdom", name))}
    if isinstance(publication, dict):
        title, detail = publication_copy(publication)
        if title == "Published":
            title = "Shared"
        return {"state": "settled", "portal_url": publication.get("portal_url"),
                **_view_json(NativeView(
                    "Hermes Collective Wisdom", name, [NativeItem(title, detail)]))}
    # The Desktop plugin walks the draft's share review inside this card.
    return {"state": "confirmed", **draft, "handling": dict(_SHARE_HANDLING),
            **_view_json(NativeView("Hermes Collective Wisdom",
                                    f"{name}: you chose {LABELS[SHARE]}."))}


def recovery_card(row, publication):
    """Show the original operation, never a draft for the new offer's bytes."""
    if row['operation_id'] != publication.get('operation_id'):
        raise WisdomConflict('The earlier share changed. Check publication status.')
    title, detail = publication_copy(publication)
    return {'state': 'settled', 'operation_id': row['operation_id'],
            **_view_json(NativeView('Earlier share', _safe(row['skill']),
                                    [NativeItem(title, detail)]))}


def desktop_card(store: SuggestionStore, row: dict[str, Any],
                 publication: dict[str, Any] | None = None) -> dict[str, Any]:
    """The card the Desktop chat shows for one suggestion row, in the messaging card's words.

    ``publication`` is the retained outcome of the row's draft once it was submitted."""
    if row.get("state") == "confirmed":
        return _confirmed_card(row, publication)
    record = _desktop_record(store, row)
    return {"state": "pending" if record["state"] == "pending" else "settled",
            **_view_json(auto_suggest_view(record))}


def _keep(store: SuggestionStore, row: dict[str, Any]) -> None:
    """Cancel on the in-card share review: the private draft stays, nothing is shared."""
    if row.get("state") != "confirmed" or row.get("kept") or store.transition(
            str(row["id"]), "confirmed", "confirmed", kept=True) is None:
        raise WisdomConflict("Collective Wisdom suggestion is no longer open")


def desktop_answer(store: SuggestionStore, row: dict[str, Any], choice: str,
                   prepare: Any) -> dict[str, Any]:
    """Apply one owner choice from the Desktop card exactly once.

    Not now and Don't ask again write what ``/wisdom suggestions dismiss|never`` write. Share
    prepares the private draft through ``prepare(skill)`` (the Desktop share path) and keeps it
    on the row; the card then walks its review. A skill that cannot be shared as written says
    why in the card and stays open. Keep (the review's Cancel) keeps the draft unshared.
    """
    if choice == "keep":
        _keep(store, row)
        return desktop_card(store, store.get(str(row["id"])) or row)
    if choice not in DESKTOP_CHOICES.values():
        raise WisdomValidationError("Collective Wisdom action was not recognized")
    suggestion_id, name = str(row["id"]), str(row.get("skill") or "")
    content_hash = str(row.get("content_hash") or "")
    claimed = {"dismiss": "dismissed", "never": "never", "share": "preparing"}[choice]
    if not _desktop_open(store, row) or store.transition(
            suggestion_id, "presented", claimed) is None:
        raise WisdomConflict("Collective Wisdom suggestion is no longer open")
    if choice == "dismiss":
        store.dismiss(name, content_hash, source=DESKTOP_SOURCE)
    elif choice == "never":
        store.set_suppressed(name, True, source=DESKTOP_SOURCE)
    else:
        try:
            draft = prepare(name)
            draft_id = str((draft or {}).get("draft_id") or "")
            if not draft_id:
                raise WisdomValidationError("Collective Wisdom draft was not prepared")
        except (ShareCopyError, SkillRefusal) as exc:
            # Owner-fixable and plugin-authored: the messaging "Skill needs attention" card.
            store.transition(suggestion_id, "preparing", "presented")
            plan = (_refused_preparation(name, exc) if isinstance(exc, SkillRefusal) else {
                "skill_name": name, "editorial_status": "incomplete",
                "editorial_problem": str(exc)})
            return {"state": "attention", **_view_json(_suggest_prepared_view(plan))}
        except Exception as error:
            store.transition(suggestion_id, 'preparing',
                             'closed' if authority_lost(error) else 'presented',
                             expected_row={**row, 'state': 'preparing'})
            raise
        confirm_offer(store, row, draft_id=draft_id)
        store.record("choice", name, choice="share", source=DESKTOP_SOURCE)
    current = store.get(suggestion_id)
    return desktop_card(store, current if current is not None else row)
