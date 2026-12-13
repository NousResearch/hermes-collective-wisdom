"""Strict consumed-field checks shared by generic catalog endpoints."""
# JSON data must not coerce bools, integers or strings.
# pylint: disable=unidiomatic-typecheck,too-many-boolean-expressions
import re

from .errors import WisdomValidationError

_OPAQUE = re.compile(r"[A-Za-z0-9_-]{16,256}", re.ASCII)
_FINDING = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,191}", re.ASCII)
_MANAGE = ("unpublish", "takedown", "restore", "publish")
_MAX_REASON = 1024


class ReasonTooLong(WisdomValidationError):
    """A lifecycle reason the Gateway would refuse for its size; it stores at most 1024 bytes."""

    def __init__(self):
        super().__init__("lifecycle reason is too long", code="reason_too_long")


def _validate_manage(request):
    """A lifecycle change names its action; every action but ``publish`` carries a reason."""
    action, reason = request.get("action"), request.get("reason")
    if type(action) is not str or action not in _MANAGE:
        raise WisdomValidationError("invalid action")
    if action == "publish":
        if reason is not None:
            raise WisdomValidationError("invalid reason")
        return
    if type(reason) is not str or not reason.strip() or len(reason) > _MAX_REASON:
        raise WisdomValidationError("invalid reason")
    try:
        size = len(reason.encode("utf-8"))
    except UnicodeError as exc:
        raise WisdomValidationError("invalid reason") from exc
    if size > _MAX_REASON:
        raise ReasonTooLong()


def validate_effect(request, fields):
    """Reject malformed authority before opening any scoped service."""
    if "reason" in fields:
        _validate_manage(request)
    elif "action" in fields and request.get("action") not in {
            "install", "update", "uninstall", "share"}:
        raise WisdomValidationError("invalid action")
    version = request.get("version")
    if "version" in fields and version is not None and (
        type(version) is not str or not 1 <= len(version) <= 16 or not version.isascii()
        or not version.isdecimal() or version.startswith("0")
    ):
        raise WisdomValidationError("invalid version")
    if "acknowledgements" in fields:
        values = request.get("acknowledgements")
        if (type(values) is not list or len(values) > 1000
                or any(type(value) is not str or not _FINDING.fullmatch(value) for value in values)
                or len(set(values)) != len(values)):
            raise WisdomValidationError("invalid acknowledgements")
