"""Versioned enrollment disclosure and owner binding for pre-enrollment share cards."""
from typing import Any

from .errors import WisdomAuthError, WisdomConflict, WisdomValidationError
from .setup_lock import managed_operation_guard


def accept_enrollment(service: Any, root: Any, *, may_apply: Any) -> dict[str, Any]:
    """One explicit card acceptance at a time; retries retain the enrollment intent."""
    with managed_operation_guard(root, "enrollment-card"):
        return service.setup(accept_disclosure=True, may_apply=may_apply)

DISCLOSURE_VERSION = "wisdom-desktop-v1"
PRE_ENROLLMENT_CODES = frozenset({"setup_required", "not_configured", "registration_incomplete"})


def review_owner(service: Any, *, before_enrollment: bool = False) -> dict[str, str]:
    """Use account binding only for explicitly pre-enrollment controls."""
    if before_enrollment:
        return service.binding()
    try:
        return service.native_owner()
    except (WisdomConflict, WisdomValidationError) as exc:
        if exc.code not in PRE_ENROLLMENT_CODES:
            raise
        return service.binding()


def record_owner(service: Any, record: dict[str, Any]) -> dict[str, str]:
    """Ordinary mutations retain the installation owner; local offers do not need one.

    A suggestion offer keeps the account binding it was captured with, so enrolling
    from one card does not strand the others; an offer captured with an installation
    identity keeps that ownership.
    """
    if record.get("operation") == "enrollment":
        return review_owner(service, before_enrollment=True)
    if record.get("operation") == "auto_suggest":
        captured = record.get("owner")
        try:
            return review_owner(service, before_enrollment=(
                isinstance(captured, dict) and "installation_id" not in captured))
        except WisdomAuthError:
            if captured is not None:
                raise
            # A new informational offer needs read authority, not mutation scope.
            # Never change an existing record's captured ownership shape.
            return service.binding()
    return service.native_owner()
