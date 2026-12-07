"""Tender's per-ROM cache files that follow a purged ROM aggregate."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from adapters.descriptor_paths import claim_source, remove_claimed
from domain.artwork_paths import COVER_CACHE_SUBDIR, cache_filename, cover_meta_filename
from domain.sgdb_artwork import is_cached_artwork
from models.prune import MutationOutcome

if TYPE_CHECKING:
    from models.prune import RecoveryArtifact, SourceClaim

# The asset types an older release cached under a name without an image id, and
# every type the cache holds, the cover from SteamGridDB included.
_UNNUMBERED_SGDB_TYPES = ("hero", "logo", "grid", "icon")
_SGDB_TYPES = (*_UNNUMBERED_SGDB_TYPES, "cover")


class PruneArtifactAdapter:
    """Own recovery discovery and deletion for Tender's cover/SGDB caches."""

    def __init__(self, *, cache_dir: str) -> None:
        """*cache_dir* is the CACHE root: this adapter owns ``covers/`` and ``artwork/``.

        Named for what it must be given rather than for the struct field it once
        came from. Hand it the data root and every path below is composed under
        a directory those caches do not live in, so a purge finds nothing and
        removes nothing — with no failure and nothing in the log.
        """
        self._cache_dir = cache_dir

    def recovery_artifacts(self, rom_ids: list[int]) -> list[RecoveryArtifact]:
        artifacts: list[RecoveryArtifact] = []
        for rom_id in rom_ids:
            for path, kind in self._paths(rom_id):
                artifacts.append({"source_path": path, "safe_root": self._cache_dir, "kind": kind, "rom_id": rom_id})
        return artifacts

    def remove(self, rom_ids: list[int], claims: dict[str, SourceClaim] | None = None) -> MutationOutcome:
        changed = False
        ambiguous = False
        for rom_id in rom_ids:
            for path, _kind in self._paths(rom_id):
                try:
                    claim = claims.get(path) if claims is not None else None
                    if claim is None:
                        claim = claim_source(path, self._cache_dir)
                    outcome = remove_claimed(path, self._cache_dir, claim)
                except Exception as exc:
                    return MutationOutcome(
                        success=False,
                        changed=changed,
                        ambiguous=ambiguous,
                        message=str(exc),
                    )
                changed |= outcome["changed"]
                ambiguous |= outcome["ambiguous"]
                if not outcome["success"]:
                    return MutationOutcome(
                        success=False,
                        changed=changed,
                        ambiguous=ambiguous,
                        message=outcome["message"],
                    )
        return {"success": True, "changed": changed, "ambiguous": ambiguous, "message": "Artifacts removed"}

    def _paths(self, rom_id: int) -> list[tuple[str, str]]:
        covers = os.path.join(self._cache_dir, COVER_CACHE_SUBDIR)
        artwork = os.path.join(self._cache_dir, "artwork")
        paths = [
            (os.path.join(covers, cache_filename(rom_id)), "cover_cache"),
            (os.path.join(covers, cover_meta_filename(rom_id)), "cover_validator"),
        ]
        names = {f"{rom_id}_{kind}.png" for kind in _UNNUMBERED_SGDB_TYPES}
        names.update(name for name in _listed(artwork) if any(is_cached_artwork(name, rom_id, k) for k in _SGDB_TYPES))
        paths.extend((os.path.join(artwork, name), "sgdb_cache") for name in sorted(names))
        return paths


def _listed(directory: str) -> list[str]:
    """The entries of *directory*, none when it is missing; a path under a link is refused by its claim."""
    if not os.path.isdir(directory):
        return []
    return os.listdir(directory)
