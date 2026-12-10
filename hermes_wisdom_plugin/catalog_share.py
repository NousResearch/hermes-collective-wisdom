"""Share the profile's own skill through the generic catalog review and confirm.

The catalog adds no publication path of its own. Review prepares the same
owner-private draft and exact publication receipt as ``hermes wisdom share``;
confirm submits that receipt once. The receipt pre-binds scanner warnings, so
confirm first requires the generic acknowledgements to match the reviewed
findings exactly. A retried or lost confirm reports the operation the receipt
started instead of submitting again.
"""
# Strict JSON contracts deliberately reject bool-as-int and coercion.
# pylint: disable=unidiomatic-typecheck
from __future__ import annotations

import base64
import shlex
import uuid
from pathlib import Path

from .catalog_reviews import _PREFIX, findings, scan_verdict
from .errors import ShareCopyError, WisdomConflict, WisdomError, WisdomValidationError
from .package import PackagePolicyError
from .publication_copy import publication_copy
from .setup_lock import managed_operation_guard
from .share_command import _already_shared, _catalog, _latest
from .share_sources import ShareSources
from .skill_catalog import _OPAQUE, digest
from .terminal_ui import gateway_findings, text

_AWAITING_REVIEW = frozenset({"policy_review_required", "approval_rejected"})
_TTL_SECONDS = 900
_SEVERITIES = frozenset({"info", "low", "medium", "high", "critical"})
_HANDLING = {
    "open": "Your team can install it right away; the server scans it again first.",
    "moderated": "A team reviewer approves it before your team can install it.",
    "managed": "Your team's policy decides how it is published.",
}


def _wire_path(value):
    """A relative display path the catalog contract accepts, else None."""
    if type(value) is not str or not value or "\\" in value or ":" in value:
        return None
    try:
        if len(value.encode("utf-8")) > 1024 or any(
                part in ("", ".", "..") or len(part.encode("utf-8")) > 255
                for part in value.split("/")):
            return None
    except UnicodeError:
        return None
    return None if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value) else value


def _share_path(host, name):
    """The local skill's folder relative to its search root, shown as "Share from"."""
    try:
        sources = ShareSources(host)
        source = sources.resolve(name).resolve()
        roots = [Path(root).resolve() for _tier, root in sources.roots]
        root = max((item for item in roots if source.is_relative_to(item)),
                   key=lambda item: len(item.parts))
        relative = source.relative_to(root).as_posix()
    except (OSError, ValueError, WisdomError):
        return name
    return _wire_path(relative) or name


def _next_version(detail, owner):
    """The version a share publishes: one after the owner's latest, else the first."""
    latest = _latest(detail).get("version")
    if (type(latest) is int and latest > 0
            and (detail.get("skill") or {}).get("created_by_user_id") == owner["account_id"]):
        return str(latest + 1)
    return "1"


def _refusal(category, message):
    """A share the skill's own files or copy prevent; nothing can be confirmed."""
    return {"kind": "refused", "policy": "block", "summary": text(message, limit=2048),
            "finding": {"id": "share-refused", "severity": "high", "category": category,
                        "file": None, "line": None,
                        "description": text(message, limit=4096),
                        "acknowledgement_required": False}}


def _plan(service, owner, name):
    """The same preparation and exact receipt ``hermes wisdom share`` builds."""
    if not service.may_publish():
        return _refusal("permission", "This account cannot share skills with your team.")
    pending = service.share_status(name)
    if pending is not None:
        return _pending_plan(service, owner, name, pending)
    prepared = service.suggest(name, allow_model_review=False)
    if prepared.get("editorial_problem"):
        return _refusal("share_copy", prepared["editorial_problem"])
    detail = _catalog(service, name)
    settled = _settled(service, owner, prepared, detail)
    if settled is not None:
        return settled
    security = prepared.get("security_check") or {}
    warning = security.get("local_status") == "warning_required"
    if security.get("upload_allowed") is not True and not warning:
        return {"kind": "refused", "prepared": prepared, "version": _next_version(detail, owner),
                "policy": ("unavailable" if security.get("local_status") == "unavailable"
                           else "block"),
                "summary": text(security.get("summary") or "Local checks blocked this share.",
                                limit=2048)}
    review = service.publication_review(prepared["draft_id"], accept_warnings=warning)
    return {"kind": "publish", "prepared": review, "version": _next_version(detail, owner)}


def _settled(service, owner, prepared, detail):
    """The unchanged skill's existing outcome, when there is nothing new to share."""
    if _already_shared(prepared, detail, owner):
        version = _latest(detail)["version"]
        return {"kind": "status", "prepared": prepared, "version": str(version),
                "summary": f"Nothing to share: v{version} already matches your local skill."}
    earlier = service.draft_publication(prepared["draft_id"])
    if earlier is not None and earlier.get("state") == "done":
        # This exact draft was already submitted; its outcome stands until the skill changes.
        return {"kind": "status", "prepared": prepared,
                "summary": "Nothing new to share. " + _outcome(earlier)[2]}
    return None


def _pending_plan(service, owner, name, pending):
    """Finish an earlier share awaiting review; never prepare a second one beside it."""
    operation_id = pending.get("operation_id")
    if pending.get("phase") not in _AWAITING_REVIEW or not operation_id:
        return {"kind": "status", "summary": _outcome(pending)[2]}
    review = service.publication_review(str(operation_id), accept_warnings=True)
    if review.get("operation_id") != operation_id:
        raise WisdomConflict("The earlier share changed; check publication status")
    return {"kind": "publish", "prepared": review,
            "version": _next_version(_catalog(service, name), owner)}


def _wire_finding(row):
    """Bound scanner-reported text, paths and lines to what the catalog contract accepts."""
    line = row.get("line")
    return {"id": row["id"],
            "severity": row["severity"] if row.get("severity") in _SEVERITIES else "medium",
            "category": text(row.get("category") or "", limit=64) or "security",
            "file": _wire_path(row.get("file")),
            "line": line if type(line) is int and 1 <= line <= 2147483647 else None,
            "description": text(row.get("description") or "", limit=4096),
            "acknowledgement_required": row["acknowledgement_required"]}


def _gateway_findings(prepared):
    """Gateway's stored scan of an uploaded draft; advisories need acknowledgement."""
    required = prepared.get("review_required") == "gateway_advisory"
    rows = [_wire_finding({**row, "id": "gateway-" + digest([index, row]),
                           "category": row.get("category") or "gateway",
                           "acknowledgement_required": required})
            for index, row in enumerate(gateway_findings(prepared))]
    if required and not rows:
        check = (prepared.get("server_checks") or {}).get("security_check") or {}
        rows.append({"id": "gateway-" + digest(check), "severity": "medium",
                     "category": "gateway", "file": None, "line": None,
                     "description": text(check.get("summary") or "Review the Gateway finding.",
                                         limit=4096),
                     "acknowledgement_required": True})
    return rows


def _blocked_checks(prepared):
    """Credential checks that block a share, without the matched values."""
    checks = (prepared.get("security_check") or {}).get("checks") or []
    return [{"id": "local-" + row["key"], "severity": "critical",
             "category": text(row["key"], limit=64), "file": None, "line": None,
             "description": text(f"{row.get('label') or row['key']}: "
                                 f"{(row.get('details') or [''])[0]}", limit=4096),
             "acknowledgement_required": False}
            for row in checks
            if isinstance(row, dict) and row.get("status") == "blocked"
            and isinstance(row.get("key"), str) and row["key"]]


def _share_findings(plan, prepared):
    if plan["kind"] == "status":
        return []
    if "finding" in plan:
        return [plan["finding"]]
    local = [_wire_finding(row) for row in findings({"local_scan": prepared.get("local_scan")})]
    if prepared.get("operation_id"):
        # The confirmation that uploaded this draft acknowledged its local warnings.
        local = [{**row, "acknowledgement_required": False} for row in local]
        return local + _gateway_findings(prepared)
    return local + _blocked_checks(prepared)


def _files(prepared):
    return [{"path": item["path"], "change": "add",
             "size": len(base64.b64decode(item["content_base64"], validate=True))}
            for item in prepared.get("files") or []]


def _summary(plan, prepared, name):
    """One line on how the team gets it, then the copy its card shows. Hermes titles a share and
    shows its version, so a new share's first line names neither; a resumed one says it resumes."""
    if plan["kind"] != "publish":
        return plan["summary"]
    title = text(prepared.get("editorial_name") or name, limit=256)
    handling = _HANDLING.get(str(prepared.get("publication_mode")), _HANDLING["managed"])
    first = (f"Finish sharing {title} as version {plan['version']}. {handling}"
             if prepared.get("operation_id") else handling)
    lines = [first, text(prepared.get("description") or "", limit=2048),
             text(prepared.get("copy_provenance_line") or "", limit=512)]
    return "\n".join(line for line in lines if line)


def project_share(plan, name, *, identifier, target, now, token, review_id):
    # pylint: disable=too-many-arguments,too-many-locals
    """Pure projection of one share plan onto the catalog review contract."""
    prepared = plan.get("prepared") or {}
    found = _share_findings(plan, prepared)
    required = [row["id"] for row in found if row["acknowledgement_required"]]
    files = _files(prepared)
    complete = len(found) <= 1000 and len(files) <= 2000
    policy = plan.get("policy") or ("acknowledge" if required else "allow")
    confirmable = plan["kind"] == "publish" and complete and policy in {"allow", "acknowledge"}
    scan = prepared.get("local_scan")
    return {
        "review_id": review_id, "action": "share", "identifier": identifier,
        "version": plan.get("version"), "installation_revision": None,
        "target_relative_path": target, "summary": _summary(plan, prepared, name),
        "files": files, "preview_complete": complete,
        "scan": {"verdict": scan_verdict(prepared) if scan else "unknown", "policy": policy,
                 "summary": text((scan or {}).get("summary") or "", limit=4096),
                 "findings": found, "complete": complete},
        "acknowledgements_required": required,
        "policy_revision": (digest([prepared.get("publication_mode"),
                                    prepared.get("policy_version")])
                            if prepared.get("receipt") else None),
        "content_digest": (prepared.get("hashes") or {}).get("content"),
        "setup_guidance": [], "confirmable": confirmable,
        "review_token": token if confirmable else None,
        "expires_at_ms": int((now + _TTL_SECONDS) * 1000) if confirmable else None,
    }


def review_share(catalog, service, owner, name):
    """Review one local skill for sharing; persist authority only when confirmable."""
    try:
        plan = _plan(service, owner, name)
    except ShareCopyError as exc:
        plan = _refusal("share_copy", str(exc))
    except PackagePolicyError as exc:
        plan = _refusal("package", f"Can't share {name}: {exc}. "
                                   "Shared skills can contain text and scripts only.")
    token, review_id = uuid.uuid4().hex, uuid.uuid4().hex
    review = project_share(plan, name, identifier=catalog.source + ":" + name,
                           target=_share_path(catalog.host, name), now=catalog.clock(),
                           token=token, review_id=review_id)
    if review["confirmable"]:
        service.installed.save_review(_PREFIX + token, {
            "review": review, "owner": owner, "action": "share",
            "publication_receipt": plan["prepared"]["receipt"],
            "implementation_revision": catalog.implementation_revision,
        })
    return review


def _submit(service, receipt):
    """Submit once; a failure after the receipt started its operation reports that state."""
    try:
        return service.publication_submit(receipt)
    except Exception:  # pylint: disable=broad-exception-caught
        operation_id = service.publication_for_receipt(receipt)
        if operation_id is None:
            raise
        return service.publication_status(operation_id)


def confirm_share(catalog, service, record, request):
    """Consume the reviewed receipt exactly once; replays read the retained operation."""
    review = record["review"]
    receipt = record["publication_receipt"]
    with managed_operation_guard(service.installed.root, "catalog-confirm:" + request["id"],
                                 wait=True):
        operation_id = service.publication_for_receipt(receipt)
        if operation_id is not None:
            return share_operation(service.publication_status(operation_id), review)
        if set(request["acknowledgements"]) != set(review["acknowledgements_required"]):
            raise WisdomValidationError("Acknowledge exactly the reviewed findings.",
                                        code="acknowledgement_required")
        if catalog.clock() * 1000 >= review["expires_at_ms"]:
            raise WisdomValidationError("review expired", code="review_expired")
        return share_operation(_submit(service, receipt), review)


def _done(result):
    title, detail = publication_copy(result)
    publication = result.get("publication_state")
    if publication == "published":
        version = (result.get("publication_result") or {}).get("version")
        message = "Shared with your team" + (f" as v{version}." if type(version) is int else ".")
        recovery = result.get("detail")  # the source could not be linked locally
        if isinstance(recovery, str) and recovery:
            message += " " + text(recovery, limit=1024)
        return "completed", "shared", message
    if publication == "pending_moderation":
        return "pending", None, f"{title}. {detail}"
    return "failed", "refused", f"{title}. {detail}"


def _outcome(result):  # pylint: disable=too-many-return-statements
    """(state, outcome, message) of one publication result, never resending anything."""
    status = "hermes wisdom publication status " + shlex.quote(
        text(result.get("operation_id") or "", limit=256))
    state = result.get("state")
    if state == "done":
        return _done(result)
    if state == "rejected" and result.get("code") == "slug_owned":
        return ("failed", "refused", "Not shared: another author already shares a skill "
                "with this name. Rename your skill.")
    if state == "rejected" and result.get("code") == "scan_blocked":
        return ("failed", "refused", "Not shared: the server scan blocked this package. "
                "Review the findings with: " + status)
    if state == "rejected":
        title, detail = publication_copy(result)
        return "failed", "refused", f"{title}. {detail}"
    if state == "pending" and result.get("review_required") == "gateway_advisory":
        return ("pending", None, "The Gateway's checks found items to review. Review the "
                "share again to acknowledge them; nothing was published.")
    if state == "pending":
        return "pending", None, "Sharing has not finished. Check it with: " + status
    return ("unknown", None, "We could not confirm the result, and nothing will be resent. "
            "Check it with: " + status)


def share_operation(result, review):
    """Project one publication result onto the catalog operation contract."""
    state, outcome, message = _outcome(result)
    operation_id = result.get("operation_id")
    if type(operation_id) is not str or not _OPAQUE.fullmatch(operation_id):
        operation_id = review["review_id"]
    return {"operation_id": operation_id, "identifier": review["identifier"],
            "action": "share", "state": state, "outcome": outcome,
            "managed_state": "unmanaged_local", "message": message,
            "installation_revision": None}
