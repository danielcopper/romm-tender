"""Cover art: Tender's per-ROM cover cache, the grid copy Steam shows, and its cleanup.

The package's public API is the :class:`ArtworkService` façade and the orphan
sweep ``bootstrap/`` builds and hands it; its modules share the reading of
whether a cover in Steam's grid directory is Tender's.
"""

from services.artwork.orphan_sweep import ArtworkOrphanSweep, ArtworkOrphanSweepConfig
from services.artwork.service import ArtworkService, ArtworkServiceConfig

__all__ = ["ArtworkOrphanSweep", "ArtworkOrphanSweepConfig", "ArtworkService", "ArtworkServiceConfig"]
