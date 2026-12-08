"""Review and execution adapter for the experimental skill catalog."""
# JSON wire validation deliberately rejects coercion and bool-as-int.
# pylint: disable=unidiomatic-typecheck,protected-access
from __future__ import annotations

from .catalog_provenance import bind
from .catalog_reviews import CatalogReviews
from .catalog_share import confirm_share, review_share
from .errors import WisdomValidationError
from .package import PackagePolicyError
from .setup_lock import managed_operation_guard
from .skill_catalog import OutcomeUnknown, endpoint, digest, expected_failure, _ID


def _checked_item(service, skill_id):
    """One skill's package refusal is that item's answer, never the whole batch's."""
    try:
        return service.check_installed_update(skill_id)
    except PackagePolicyError:
        return {"state": "unavailable", "latest_version": None}


class CatalogProvider(CatalogReviews):
    """Bind catalog confirmation to the existing durable Wisdom executor."""

    get_config = None  # the registering context's plugin settings reader

    @endpoint("ids", "cursor")
    def check(self, request):
        """Discover updates via the existing authoritative checker without review or writes."""
        ids = request.get("ids")
        if (type(ids) is not list or len(ids) > 100
                or any(type(value) is not str or not _ID.fullmatch(value) for value in ids)
                or len(set(ids)) != len(ids)):
            raise WisdomValidationError("invalid ids")
        with self.opened() as (service, owner):
            scope = digest([self._scope(request, owner, "check"), ids])
            if request.get("cursor") is not None:
                return self._page(request, scope)
            rows = {row["skill_id"]: row for row in service.installed.installations(owner=owner)
                    if row.get("state") == "active"
                    and (row.get("target_provenance") or {}).get("kind") != "publisher_source"}
            if any(value not in rows for value in ids):
                raise WisdomValidationError("unknown installation")
            selected = ids or sorted(rows)
            items = []
            for skill_id in selected:
                local = self.installation(rows[skill_id], owner)
                if local["managed_state"] != "installed" or "update" not in local["actions"]:
                    state = "removed" if local["managed_state"] == "removed" else "unavailable"
                    checked = {"state": state, "latest_version": None}
                else:
                    checked = _checked_item(service, skill_id)
                    state = checked["state"]
                state = {"unverifiable": "unavailable", "taken_down": "blocked",
                         "archived": "blocked"}.get(state, state)
                if state not in {"current", "update_available", "removed", "pending", "blocked"}:
                    state = "unavailable"
                latest = checked.get("latest_version")
                items.append({"identifier": local["identifier"],
                              "installed_version": local["installed_version"],
                              "latest_version": str(latest) if type(latest) is int else None,
                              "state": state,
                              "installation_revision": local["installation_revision"]})
            return self._page(request, scope, items)

    def _review_share(self, request):
        """The profile's own skill, by its local name, through the existing share pipeline."""
        if request.get("version") is not None:
            raise WisdomValidationError("share cannot select a version")
        with self.opened() as (service, owner):
            return review_share(self, service, owner, request["id"])

    @endpoint("action", "id", "review_token", "acknowledgements")
    def confirm(self, request):  # pylint: disable=too-many-locals,too-many-return-statements
        """Replay terminal authority first; otherwise consume exactly one native receipt."""
        with self.opened() as (service, _owner):
            record = self.record(service, request["review_token"])
            review = record["review"]
            if (request["action"] != review["action"]
                    or self.source + ":" + request["id"] != review["identifier"]):
                raise WisdomValidationError("confirmation identity changed")
            if record["action"] == "share":
                return confirm_share(self, service, record, request)
            with managed_operation_guard(service.installed.root,
                                         "catalog-confirm:" + request["id"], wait=True):
                receipts = self.receipts(service, record["action"])
                _plan, native = receipts._read(record["native_receipt_id"])
                row = service.installed.operation(native["operation_id"]) \
                    if native.get("operation_id") else None
                if row is not None and row["status"] == "done":
                    return self.project_operation(service, row)
                refused = self.authorize(service, record, request["acknowledgements"])
                if refused is not None:
                    raise WisdomValidationError(refused["error"]["message"],
                                                code=refused["error"]["code"])
                receipt = record["native_receipt_id"]
                try:
                    self._dispatch(service, record, request["acknowledgements"], receipts)
                except Exception as exc:
                    # An unexpected failure once the native journal exists may follow effects.
                    if not expected_failure(exc) and receipts._read(receipt)[1].get(
                            "operation_id"):
                        raise OutcomeUnknown() from exc
                    raise
                _plan, native = receipts._read(receipt)
                return self.project_operation(service, service.installed.operation(
                    native["operation_id"]))

    def _dispatch(self, service, record, acknowledgements, receipts):
        """Run the same native executor the reviewed receipt belongs to."""
        action, receipt = record["action"], record["native_receipt_id"]
        executor = (service._update_services()[1] if action == "update"
                    else service._installation_services()[1])
        bind(executor, self.plugin_key, self.get_config)
        if action == "uninstall":
            executor.uninstall_reviewed(receipt, receipts=receipts)
        elif action == "install":
            executor.apply(receipt, accept_partial=any(
                finding["category"] == "compatibility" and finding["acknowledgement_required"]
                and finding["id"] in acknowledgements
                for finding in record["review"]["scan"]["findings"]))
        else:
            executor.apply(receipt)
