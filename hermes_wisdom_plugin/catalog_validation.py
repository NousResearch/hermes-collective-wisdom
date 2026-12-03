"""Strict consumed-field checks shared by generic catalog endpoints."""
# JSON data must not coerce bools, integers or strings.
# pylint: disable=unidiomatic-typecheck,too-many-boolean-expressions
import re

from .errors import WisdomValidationError

_OPAQUE = re.compile(r"[A-Za-z0-9_-]{16,256}", re.ASCII)
_FINDING = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,191}", re.ASCII)



def validate_effect(request, fields):
    """Reject malformed authority before opening any scoped service."""
    if "action" in fields and request.get("action") not in {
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
