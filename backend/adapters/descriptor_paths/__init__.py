"""Descriptor-relative, no-follow claim capture and claimed mutation of installed content.

Every path is walked by descriptor from an anchored root, refusing a symlink or
a mount crossing on the way. A source is claimed by its identity and, where the
caller asks for it (where a recovery bundle exists), its content; a claimed
rename or unlink (``rename_claimed``, ``remove_claimed``, ``remove_current``)
happens only after its claim is revalidated immediately before it.
``rename_noreplace_at`` is the bare no-replace rename beneath them and checks
nothing.
"""

from adapters.descriptor_paths._claim import claim_source, measure_tree, raise_if_aborted
from adapters.descriptor_paths._mutation import (
    hold_writer_exclusion,
    remove_claimed,
    remove_current,
    rename_claimed,
    rename_noreplace_at,
    staging_prefix,
)
from adapters.descriptor_paths._traversal import (
    containing_root,
    ensure_directory,
    identity_for_stat,
    mount_id_for_fd,
    open_directory_fd,
    open_regular_fd,
    require_directory,
)

__all__ = [
    "claim_source",
    "containing_root",
    "ensure_directory",
    "hold_writer_exclusion",
    "identity_for_stat",
    "measure_tree",
    "mount_id_for_fd",
    "open_directory_fd",
    "open_regular_fd",
    "raise_if_aborted",
    "remove_claimed",
    "remove_current",
    "rename_claimed",
    "rename_noreplace_at",
    "require_directory",
    "staging_prefix",
]
