"""Feature-detected catalog registration; no accounts or network at import/load."""
from __future__ import annotations

from contextlib import contextmanager
from importlib import import_module

from .catalog_provider import CatalogProvider
from .install_host import InstallationHost



def catalog_supported(ctx):
    """A catalog-capable host offers the registrar, and the profile granted its capability."""
    granted = getattr(ctx, "has_capability", None)
    return (callable(getattr(ctx, "register_skill_catalog", None)) and callable(granted)
            and granted("skills.catalog") is True)


def register_catalog(ctx, runtime):
    """Only the new registrar plus explicit grant exposes Team in Skills."""
    if not catalog_supported(ctx):
        return None
    registrar = ctx.register_skill_catalog
    base = import_module("hermes_cli.skill_catalog").SkillCatalogProvider

    class Provider(CatalogProvider, base):
        """Identity remains literal class data for host descriptor validation."""

    @contextmanager
    def services():
        service = runtime._service()  # pylint: disable=protected-access
        try:
            yield service
        finally:
            runtime._close_service(service)  # pylint: disable=protected-access

    provider = Provider(services, runtime.plugin_id, InstallationHost(runtime.profile[1]))
    # The descriptor outlives a login. Never freeze a previous team's name here.
    provider.get_config = getattr(ctx, "get_config", None)
    handle = registrar(provider)
    if handle is not None:
        runtime.registrations.append(handle)
    return provider
