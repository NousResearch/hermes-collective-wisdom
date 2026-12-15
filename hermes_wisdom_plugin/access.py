"""Access copy and short-lived local offers. Never project credentials into a view."""
from .account import TEAM_DISABLED
from .errors import WisdomAuthError

CONNECT = ("Connect with Nous in Hermes Settings → Providers → Accounts. "
           "If you manage this profile, you can also use /login in a private chat.")
APPROVAL = "Nothing is shared with your team or installed without your approval."
UNAVAILABLE = "Collective Wisdom is temporarily unavailable. Check your Nous account in Hermes."


def message(state):
    """Only a definite absence of sign-in offers login."""
    return {"ready": "", "team_disabled": TEAM_DISABLED, "signed_out": CONNECT}.get(
        state, UNAVAILABLE)


def status(service, *, operations=False):
    """Preserve pending operation visibility without requiring a device for access."""
    access = service.access()
    result = {**access, "configured": access["state"] == "ready"}
    if operations and result["configured"]:
        device = service.status(include_operations=True)
        if "pending_operations" in device:
            result["pending_operations"] = device["pending_operations"]
    return result


def local_owner(service):
    """A positive profile marker, never an omitted or previously bound owner."""
    name, home = service.profile
    return {"profile_name": name, "local_home": str(home)}


def offer_owner(service):
    """Pin to a login unless Hermes positively reports no signed-in user."""
    state = service.access()["state"]
    if state == "signed_out":
        return local_owner(service)
    if state != "ready":
        raise WisdomAuthError(message(state))
    return service.binding()
