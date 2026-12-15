"""Owner-local advisory installation status for catalog reads."""

from __future__ import annotations

import os
from importlib import import_module
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any

from .managed_target import removed_outside_wisdom, validate_managed_target
from .package import PackagePolicyError
from .qualification import _eligible_path  # Reuse the profile-safe local skill resolver fence.


_STATUS_UNAVAILABLE = {
    "state": "unavailable",
    "text": "Installation status unavailable",
    "installed_version": None,
    "latest_version": None,
}


class CatalogInstallationStatus:  # pylint: disable=too-few-public-methods
    """Project one owner-scoped aggregate into cheap catalog status labels."""

    def __init__(
        self, installed: Any, owner: dict[str, str], profile_home: Path, host: Any = None,
    ) -> None:
        self.owner = dict(owner)
        self.skills_root = Path(profile_home).expanduser().absolute() / "skills"
        self.host = host or _CatalogHost(self.skills_root)
        self._local_index: dict[str, Path] | None = None
        try:
            self._find_skill_dir = getattr(import_module("tools.skill_usage"), "_find_skill_dir")
        except (AttributeError, ImportError, RuntimeError):
            self._find_skill_dir = None
        try:
            # Confirm reads by skill ID before enforcing ownership. Keep foreign
            # records visible here too, but never expose their version or actions.
            rows = installed.installations(owner=None)
            self._managed = {
                row.get("skill_id"): row
                for row in rows
                if isinstance(row, dict) and isinstance(row.get("skill_id"), str)
            }
            self._managed_available = True
        except (OSError, RuntimeError, TypeError, ValueError):
            self._managed = {}
            self._managed_available = False

    def for_skill(
        self, skill_id: object, slug: object, latest_version: object = None
    ) -> dict[str, Any]:
        """Return display-ready local status without hashing package trees."""

        latest = _positive_version(latest_version)
        if not self._managed_available or not isinstance(skill_id, str) or not skill_id:
            return dict(_STATUS_UNAVAILABLE)
        record = self._managed.get(skill_id)
        if record is not None and (not self.owner.get("installation_id")
                                   or record.get("owner") != self.owner):
            # Re-enrollment can leave an old owner's active or inactive record.
            # Both install and uninstall refuse it; the resolver cannot override it.
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        if record is not None and record.get("state") == "active":
            return self._managed_status(record, latest)
        if record is not None and not self._record_target_valid(record):
            # A damaged history record would make every reinstall confirm refuse
            # (``InstallExecutor._begin_install`` validates it first), so do not
            # offer an install that cannot proceed.
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        # An uninstalled record is history, not a claim: the skill is offered
        # again exactly like one never installed here, and a reinstall replaces
        # the stale record (``InstallExecutor._begin_install``).
        return self._unmanaged_status(slug, latest)

    def _managed_status(self, record: dict[str, Any], latest: int | None) -> dict[str, Any]:
        version = _positive_version(record.get("version"))
        if version is not None and removed_outside_wisdom(self.host, record, self.owner):
            # Install is offered again; the stale record is replaced by that install.
            return {
                "state": "removed", "text": "Removed from this computer",
                "installed_version": version, "latest_version": latest,
            }
        if version is None or not self._record_target_available(record):
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        text = f"Installed v{version}"
        if latest is not None and latest > version:
            text += f" · update to v{latest} available"
        return {
            "state": "installed", "text": text,
            "installed_version": version, "latest_version": latest,
        }

    def _record_target_valid(self, record: dict[str, Any]) -> bool:
        try:
            target = validate_managed_target(
                self.host, record, self.owner, require_tree=False,
            )
        except (KeyError, OSError, PackagePolicyError, RuntimeError, TypeError, ValueError):
            return False
        # The confirm also refuses anything left or recreated at the history
        # record's target (``inactive managed target still exists``).
        return not os.path.lexists(target)

    def _record_target_available(self, record: dict[str, Any]) -> bool:
        try:
            target = validate_managed_target(
                self.host, record, self.owner, require_tree=False,
            )
            for raw_path in record["baseline"]:
                relative = PurePosixPath(raw_path)
                if (
                    relative.is_absolute() or not relative.parts or ".." in relative.parts
                    or not target.joinpath(*relative.parts).is_file()
                ):
                    return False
            return True
        except (KeyError, OSError, PackagePolicyError, RuntimeError, TypeError, ValueError):
            return False

    def _unmanaged_dir(self, slug: str) -> Path | None:
        """The host's ``_find_skill_dir`` answer for ``slug``, from one read of the skills tree.

        ``_find_skill_dir`` walks the whole profile skills tree and parses every
        frontmatter on each call. One status reader serves one discovery read of
        up to a hundred rows, so the same walk is done once and indexed by the
        name the host would match (first SKILL.md in walk order wins, external
        mounts excluded). A host without the walk primitives keeps the per-slug call.
        """
        if self._local_index is None:
            self._local_index = _index_local_skills()
        if self._local_index is _UNINDEXED:
            return self._find_skill_dir(slug)
        return self._local_index.get(slug)

    def _unmanaged_status(self, slug: object, latest: int | None) -> dict[str, Any]:
        if not isinstance(slug, str) or _safe_segment(slug, fail=False) is None:
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        if self._find_skill_dir is None:
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        try:
            found = self._unmanaged_dir(slug)
        except (OSError, RuntimeError, TypeError, ValueError):
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        if found is None:
            return {
                "state": "not_installed", "text": "Not installed",
                "installed_version": None, "latest_version": latest,
            }
        eligible = _eligible_path(
            slug, skills_root=self.skills_root,
            skill_resolver=lambda _name: Path(found),
        )
        if eligible is None:
            return {**_STATUS_UNAVAILABLE, "latest_version": latest}
        return {
            "state": "unmanaged_local",
            "text": "Local copy · published version unknown",
            "installed_version": None, "latest_version": latest,
        }


def _positive_version(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


_UNINDEXED: dict[str, Path] = {}  # identity sentinel: host lacks the walk primitives


def _index_local_skills() -> dict[str, Path]:
    """Name -> directory for every profile skill, as the host's ``_find_skill_dir`` resolves them.

    Same primitives, same order, same exclusion: the first ``SKILL.md`` the host's
    index walk yields for a frontmatter name (folder name without one) wins, and
    external mounts are skipped before any read. Missing primitives answer the
    ``_UNINDEXED`` sentinel so the caller keeps the host's per-slug resolver.
    """
    try:
        usage = import_module("tools.skill_usage")
        utils = import_module("agent.skill_utils")
        skills_dir, read_name = usage._skills_dir, usage.read_skill_name  # pylint: disable=protected-access
        walk, external = utils.iter_skill_index_files, utils.is_external_skill_path
    except (AttributeError, ImportError, RuntimeError):
        return _UNINDEXED
    base = skills_dir()
    index: dict[str, Path] = {}
    if not base.exists():
        return index
    for skill_md in walk(base, "SKILL.md"):
        if external(skill_md):
            continue
        index.setdefault(read_name(skill_md, fallback=skill_md.parent.name), skill_md.parent)
    return index


def _safe_segment(value: object, *, fail: bool = True) -> str | None:
    if isinstance(value, str) and value and Path(value).name == value and value not in {".", ".."}:
        return value
    if fail:
        raise ValueError("catalog skill slug is invalid")
    return None


class _CatalogHost:  # pylint: disable=too-few-public-methods
    """Lexical containment check used when no host validator is supplied.

    The runtime builds the catalog status without a host (``runtime._discovery``),
    so this is the validator that status reads use. The confirm validates with
    ``InstallationHost``; both reject the same record shapes
    (``validate_managed_target``), the host additionally applies the profile and
    hub name guards that a fresh install would meet.
    """

    def __init__(self, skills_root: Path) -> None:
        self.skills_root = skills_root

    def validate_target(self, target: Path) -> None:
        """Require the fallback target to remain below the profile skills root."""

        if target == self.skills_root or not target.is_relative_to(self.skills_root):
            raise PackagePolicyError("install target must be contained by skills")
