"""In-memory ``TenderFolderPlace`` for service tests."""

from __future__ import annotations

from domain.tender_folder import TenderPlace


class FakeTenderFolderPlace:
    """Names the default place *place*; a test sets ``place_path`` to move Tender's folder."""

    def __init__(self, place: str = "/home/deck") -> None:
        self.place_path = place

    def place(self) -> TenderPlace:
        return TenderPlace(place=self.place_path, mount_point=None, default=True)
