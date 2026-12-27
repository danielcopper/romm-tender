"""Tender's firmware store, end to end over a real folder tree: downloads into it, the links out of it, and removal.

Each test builds a home under ``tmp_path`` with a RetroDECK BIOS folder, Tender's
folder and its data folder, and states the emulators' demand through the fake
resolver, whose places lie in that tree and whose presence is read off it — so
a link Tender places is a real symlink, and the resolver reads the bytes behind
it the way it does on a machine.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from _factories import _make_conflict_rules
from fakes.fake_active_core_resolver import FakeActiveCoreResolver
from fakes.fake_core_info_provider import FakeCoreInfoProvider, libretro_option, standalone_option
from fakes.fake_firmware_resolver import FakeFirmwareResolver
from fakes.fake_listing_refiler import FakeListingRefiler
from fakes.fake_platform_core_reader import FakePlatformCoreReader
from fakes.fake_platform_systems import RETRODECK_SOURCE, FakePlatformSystems, platform_answer
from fakes.fake_retrodeck_folders import FakeRetroDeckFolders
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.running_loop import running_loop
from fakes.system_time import FakeClock

from adapters.firmware_file import FirmwareFileAdapter
from domain.bios_file import BiosFile
from domain.emulator_sources import ALL_SOURCES_SWITCHED_OFF, NO_SOURCE_DETECTED
from domain.firmware_wants import IDENTITY_ARCHIVE, IDENTITY_FILE, FolderFile
from domain.platform_system import (
    CONTRADICTED,
    FOUND,
    NO_SYSTEM,
    NOT_HERE,
    SEVERAL,
    SWITCHED_OFF,
    UNASKED,
    UNMATCHED,
    PlatformKeys,
    SystemPair,
    system_key,
)
from domain.source_roots import SourceRoot, SourceRoots
from domain.tender_folder import FOLDER_NOT_CURRENT, not_current_message
from lib.errors import Refused
from services.firmware import FirmwareService, FirmwareServiceConfig
from services.firmware.deletion import FirmwareDeletionIncomplete
from services.firmware.store import FirmwareStore, FirmwareStoreConfig

if TYPE_CHECKING:
    from domain.firmware_store import FirmwareLink
    from domain.platform_system import SystemArgument

_YABA = "yabasanshiro_libretro.so"
_KRONOS = "kronos_libretro.so"


def _md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


class _Romm:
    """RomM's firmware surface over a fixed library: the platform list, and each file's bytes."""

    def __init__(self) -> None:
        self.files: dict[int, tuple[str, str, bytes, str | None]] = {}
        self.served: dict[int, bytes] = {}
        self.downloads: list[int] = []

    def add(self, firmware_id: int, platform: str, name: str, data: bytes, *, md5: str | None = "") -> None:
        self.files[firmware_id] = (platform, name, data, _md5(data) if md5 == "" else md5)

    def list_platforms(self) -> list[dict[str, Any]]:
        platforms: dict[str, dict[str, Any]] = {}
        for firmware_id, (platform, name, data, md5) in self.files.items():
            entry = platforms.setdefault(
                platform, {"id": len(platforms) + 1, "slug": platform, "fs_slug": platform, "firmware": []}
            )
            entry["firmware"].append(
                {
                    "id": firmware_id,
                    "file_name": name,
                    "file_size_bytes": len(data),
                    "md5_hash": md5,
                    "platform_id": entry["id"],
                }
            )
        return list(platforms.values())

    def download_firmware(self, firmware_id: int, filename: str, dest: str) -> None:
        self.downloads.append(firmware_id)
        Path(dest).write_bytes(self.served.get(firmware_id, self.files[firmware_id][2]))


class _LaunchReadingResolver(FakeFirmwareResolver):
    """The fake, with the source's launch reading — the emulators it states are not installed, per system where
    ``not_installed_in`` names one — whether its catalogue is sealed, everywhere or for the systems in
    ``sealed_in``, and the systems in ``unread_in`` whose reading did not happen."""

    not_installed: frozenset[str] = frozenset()
    not_installed_in: dict[str, frozenset[str]] = {}  # noqa: RUF012 - replaced whole by a test, never mutated
    sealed: bool = False
    sealed_in: frozenset[str] = frozenset()
    unread_in: frozenset[str] = frozenset()

    def __call__(self, system: SystemArgument | None = None):
        key = None if system is None else system_key(system)
        missing = self.not_installed_in.get(key or "", self.not_installed)
        catalogue = replace(
            super().__call__(system), not_installed=missing, sealed=self.sealed or key in self.sealed_in
        )
        if key in self.unread_in:
            return replace(catalogue, placements=(), resolved=False, source=None, roots=None)
        return catalogue


@dataclass
class _TenderFolder:
    """The Tender folder the settings name, its refusal while it cannot be reached, and the one for any other folder."""

    named: Path
    unreachable: Refused | None = None
    prepared: int = 0

    def prepare(self) -> str:
        self.prepared += 1
        if self.unreachable is not None:
            raise self.unreachable
        return str(self.named)

    def not_current_refusal(self, folder: str) -> Refused | None:
        if os.path.realpath(folder) == os.path.realpath(self.named):
            return None
        return Refused(
            "folder_unreachable", not_current_message(folder, str(self.named)), folder=folder, state=FOLDER_NOT_CURRENT
        )


@dataclass
class _Machine:
    """One home under ``tmp_path`` and the service over it."""

    service: FirmwareService
    store: FirmwareStore
    resolver: _LaunchReadingResolver
    romm: _Romm
    uow: FakeUnitOfWork
    core_info: FakeCoreInfoProvider
    platform_systems: FakePlatformSystems
    bios: Path
    tender: Path
    data: Path
    folder: _TenderFolder

    def store_path(self, platform: str, name: str) -> Path:
        return self.tender / "bios" / platform / name

    def links(self) -> dict[str, FirmwareLink]:
        return {link.place: link for link in self.uow.firmware_links.iter_all()}


def _roots(bios: Path, provenance: str = "read") -> SourceRoots:
    return SourceRoots(
        roots=(SourceRoot(name="bios", path=str(bios), provenance=provenance, settings_file=None),), findings=()
    )


def _zone(monkeypatch, zone: str):
    """Run in *zone*, set back on the way out — ``tzset`` is what the C library reads ``TZ`` through."""
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture(autouse=True)
def _utc(monkeypatch):
    """A backup folder is named on the machine's own clock; these tests read it at UTC unless one says otherwise."""
    yield from _zone(monkeypatch, "UTC")


@pytest.fixture
def machine(tmp_path) -> _Machine:
    bios = tmp_path / "retrodeck" / "bios"
    bios.mkdir(parents=True)
    tender = tmp_path / "Tender"
    tender.mkdir()
    data = tmp_path / "data"
    files = FirmwareFileAdapter()
    resolver = _LaunchReadingResolver(bios_root=str(bios), present_probe=files.exists, roots=_roots(bios))
    romm = _Romm()
    uow = FakeUnitOfWork()
    uows = FakeUnitOfWorkFactory(uow)
    clock = FakeClock(now=datetime(2026, 10, 21, 20, 0, 0, tzinfo=UTC))
    logger = logging.getLogger("test")
    platform_systems = FakePlatformSystems()
    folder = _TenderFolder(tender)
    store = FirmwareStore(
        config=FirmwareStoreConfig(
            romm_api=romm,
            firmware_file_store=files,
            platform_firmware_resolver=resolver,
            platform_systems=platform_systems,
            prepare_folder=folder.prepare,
            not_current_refusal=lambda: folder.not_current_refusal,
            uow_factory=uows,
            clock=clock,
            data_dir=str(data),
            logger=logger,
        )
    )
    core_info = FakeCoreInfoProvider(options=[libretro_option("yabasanshiro_libretro", "YabaSanshiro")])
    service = FirmwareService(
        config=FirmwareServiceConfig(
            romm_api=romm,
            loop=running_loop(),
            logger=logger,
            log_debug=lambda msg: None,
            clock=clock,
            firmware_file_store=files,
            platform_firmware_resolver=resolver,
            firmware_identifier=lambda md5: ("gb_bios.bin",) if md5 == "1" * 32 else (),
            store=store,
            retrodeck_folders=FakeRetroDeckFolders(bios=str(bios)),
            core_info=core_info,
            platform_systems=platform_systems,
            platform_core_reader=FakePlatformCoreReader(),
            active_core=FakeActiveCoreResolver(),
            uow_factory=uows,
            conflict_rules=_make_conflict_rules(),
            refiling=FakeListingRefiler(),
        )
    )
    return _Machine(service, store, resolver, romm, uow, core_info, platform_systems, bios, tender, data, folder)


_SATURN = b"saturn bios bytes"


def _saturn(machine: _Machine) -> None:
    """Saturn's BIOS, wanted by YabaSanshiro in the BIOS folder and by Kronos in ``kronos/``."""
    (machine.bios / "kronos").mkdir()
    for emulator, place in (
        (_YABA, machine.bios / "saturn_bios.bin"),
        (_KRONOS, machine.bios / "kronos" / "saturn_bios.bin"),
    ):
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[emulator],
            place=str(place),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )


def _master_system_of_several(machine: _Machine) -> None:
    """The Master System in two systems, one of which its games download into, and its BIOS on RomM."""
    several = (SystemPair("esde", "mark3"), SystemPair("esde", "mastersystem"))
    machine.platform_systems.answers["sms"] = platform_answer(SEVERAL, "sms", several, name="sms")
    machine.romm.add(1, "sms", "sega_101.bin", _SATURN)


def _rows(entry: dict[str, Any]) -> list[dict[str, Any]]:
    return [*entry["files"], *(row for tab in entry["emulator_tabs"] for row in tab.get("rows") or ())]


class TestADownloadLandsInTheStore:
    async def test_a_file_lands_once_in_its_platforms_store_folder_and_is_linked_at_every_emulators_place(
        self, machine
    ):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        result = await machine.service.download_all_firmware("saturn", "saturn")

        stored = machine.store_path("saturn", "sega_101.bin")
        assert stored.read_bytes() == _SATURN
        assert os.readlink(machine.bios / "saturn_bios.bin") == str(stored)
        assert os.readlink(machine.bios / "kronos" / "saturn_bios.bin") == str(stored)
        assert set(machine.links()) == {
            str(machine.bios / "saturn_bios.bin"),
            str(machine.bios / "kronos" / "saturn_bios.bin"),
        }
        assert (result["downloaded"], result["placed"], result["left_in_place"]) == (1, 2, 0)

    async def test_a_foreign_tmp_beside_the_store_place_is_left_as_it_is(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        stored = machine.store_path("saturn", "sega_101.bin")
        foreign = stored.with_name("sega_101.bin.tmp")
        foreign.parent.mkdir(parents=True)
        foreign.write_text("someone else's")

        await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")

        assert foreign.read_text() == "someone else's"
        assert sorted(stored.parent.iterdir()) == [stored, foreign]

    async def test_nothing_is_written_into_retrodecks_bios_folder_but_links(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        await machine.service.download_all_firmware("saturn", "saturn")

        written = [path for path in machine.bios.rglob("*") if path.is_file() and not path.is_symlink()]
        assert written == []

    async def test_bytes_that_do_not_match_romms_checksum_are_discarded_and_nothing_changes(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        machine.romm.served[1] = b"damaged"

        with pytest.raises(Refused) as refused:
            await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")

        assert refused.value.reason == "bios_download_damaged"
        assert refused.value.message == "The download was damaged. Try again."
        assert list((machine.tender / "bios").rglob("*.*")) == []
        assert not (machine.bios / "saturn_bios.bin").exists()
        assert list(machine.uow.firmware_store.iter_all()) == []

    async def test_a_file_romm_states_no_checksum_for_is_not_downloaded(self, machine):
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN, md5=None)

        with pytest.raises(Refused) as refused:
            await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")

        assert refused.value.reason == "no_checksum"
        assert refused.value.message == "RomM states no checksum for sega_101.bin, so Tender cannot check a download."
        assert machine.romm.downloads == []

    async def test_a_name_that_reaches_another_platforms_folder_is_refused(self, machine):
        machine.romm.add(1, "saturn", "../dc/dc_boot.bin", _SATURN)

        with pytest.raises(Refused) as refused:
            await machine.service.download_platform_firmware_file("saturn", "saturn", "../dc/dc_boot.bin")

        assert refused.value.reason == "path_traversal"
        assert machine.romm.downloads == []
        assert not (machine.tender / "bios" / "dc").exists()

    async def test_a_name_that_is_a_whole_path_is_refused(self, machine):
        name = str(machine.store_path("saturn", "sega_101.bin"))
        machine.romm.add(1, "saturn", name, _SATURN)

        with pytest.raises(Refused) as refused:
            await machine.service.download_platform_firmware_file("saturn", "saturn", name)

        assert refused.value.reason == "path_traversal"
        assert machine.romm.downloads == []
        assert list(machine.uow.firmware_store.iter_all()) == []

    async def test_a_link_goes_into_a_folder_that_is_a_link_back_onto_the_bios_folder(self, machine):
        (machine.bios / "pcsx2").mkdir()
        folder = machine.bios / "pcsx2" / "bios"
        folder.symlink_to(machine.bios)
        machine.core_info.options = [libretro_option("pcsx2_libretro", "LRPS2")]
        machine.resolver.declare(
            "bios",
            required_by=["pcsx2_libretro.so"],
            place=str(folder),
            relative_path="pcsx2/bios",
            declares_directory=True,
            folder_md5s=frozenset({_md5(b"usa")}),
        )
        machine.romm.add(1, "ps2", "SCPH-39001.bin", b"usa")

        await machine.service.download_all_firmware("ps2", "ps2")

        assert list(machine.links()) == [str(folder / "SCPH-39001.bin")]
        assert os.readlink(machine.bios / "SCPH-39001.bin") == str(machine.store_path("ps2", "SCPH-39001.bin"))

    async def test_a_platform_that_leaves_the_store_is_refused(self, machine):
        machine.romm.add(1, "../roms", "sega_101.bin", _SATURN)

        with pytest.raises(Refused) as refused:
            await machine.service.download_platform_firmware_file("../roms", "../roms", "sega_101.bin")

        assert refused.value.reason == "path_traversal"
        assert machine.romm.downloads == []
        assert not (machine.tender / "roms").exists()

    async def test_a_second_download_of_a_stored_file_fetches_nothing(self, machine):
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")

        again = await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")

        assert machine.romm.downloads == [1]
        assert again["downloaded"] == 0


class TestByContent:
    async def test_a_file_under_an_alias_fills_the_requirement_it_is_identified_for(self, machine):
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(machine.bios / "saturn_bios.bin"),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )
        machine.romm.add(1, "saturn", "sega_100.bin", _SATURN)

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        (row,) = [f for f in entry["files"] if f["declared_by"] == _YABA]
        assert row["file_name"] == "saturn_bios.bin"
        assert row["library"]["file_name"] == "sega_100.bin"
        assert row["library"]["matched"] == "content"
        assert row["on_server"] is True

    async def test_a_name_in_other_letters_is_linked_under_the_declared_name(self, machine):
        psp = b"psp bios"
        machine.core_info.options = [libretro_option("pcsx_rearmed_libretro", "PCSX ReARMed")]
        machine.resolver.declare(
            "psxonpsp660.bin",
            required_by=["pcsx_rearmed_libretro.so"],
            place=str(machine.bios / "psxonpsp660.bin"),
            identity_md5=_md5(psp),
            identity_kind=IDENTITY_FILE,
        )
        machine.romm.add(1, "psx", "PSXONPSP660.BIN", psp)

        await machine.service.download_all_firmware("psx", "psx")

        assert os.readlink(machine.bios / "psxonpsp660.bin") == str(machine.store_path("psx", "PSXONPSP660.BIN"))

    async def test_a_library_file_the_resolver_does_not_know_fills_no_requirement(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "mystery.bin", b"nobody knows these")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        claimed = [f for f in entry["files"] if f["declared_by"] is not None]
        assert all(f["library"] is None for f in claimed)
        (unclaimed,) = [f for f in entry["files"] if f["declared_by"] is None]
        assert unclaimed["file_name"] == "mystery.bin"
        assert unclaimed["md5"] == _md5(b"nobody knows these")

    async def test_two_files_with_the_same_bytes_both_lie_in_the_store_and_the_link_points_to_the_first(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        machine.romm.add(2, "saturn", "Sega_100.bin", _SATURN)

        await machine.service.download_all_firmware("saturn", "saturn")

        assert machine.store_path("saturn", "sega_101.bin").exists()
        assert machine.store_path("saturn", "Sega_100.bin").exists()
        assert os.readlink(machine.bios / "saturn_bios.bin") == str(machine.store_path("saturn", "Sega_100.bin"))

    async def test_an_archive_and_a_file_with_no_known_checksum_are_matched_by_name_and_say_so(self, machine):
        machine.resolver.declare(
            "neogeo.zip",
            required_by=[_YABA],
            place=str(machine.bios / "neogeo.zip"),
            identity_md5="a" * 32,
            identity_kind=IDENTITY_ARCHIVE,
        )
        machine.resolver.declare("keys.txt", required_by=[_YABA], place=str(machine.bios / "keys.txt"))
        machine.romm.add(1, "saturn", "NEOGEO.ZIP", b"repacked")
        machine.romm.add(2, "saturn", "keys.txt", b"keys")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        matched = {f["file_name"]: f["library"]["matched"] for f in entry["files"] if f["library"]}
        assert matched == {"neogeo.zip": "archive_name", "keys.txt": "no_checksum_name"}


class TestAPlaceOutsideTheBiosFolder:
    async def test_cemus_keys_are_linked_where_the_resolver_names_them_and_read_present_only_then(
        self, machine, tmp_path
    ):
        cemu = tmp_path / "data" / "Cemu"
        cemu.mkdir(parents=True)
        machine.core_info.options = [standalone_option("Cemu", emulator="CEMU")]
        machine.resolver.declare("keys.txt", required_by=["CEMU"], place=str(cemu / "keys.txt"))
        machine.romm.add(1, "wiiu", "keys.txt", b"keys")

        before = (await machine.service.get_platform_firmware_status("wiiu", "wiiu"))["platform"]
        await machine.service.download_all_firmware("wiiu", "wiiu")
        after = (await machine.service.get_platform_firmware_status("wiiu", "wiiu"))["platform"]

        assert os.readlink(cemu / "keys.txt") == str(machine.store_path("wiiu", "keys.txt"))
        assert [f["downloaded"] for f in before["files"] if f["file_name"] == "keys.txt"] == [False]
        assert [f["downloaded"] for f in after["files"] if f["file_name"] == "keys.txt"] == [True]

    async def test_a_folder_that_does_not_exist_is_not_created_and_the_row_names_it(self, machine, tmp_path):
        cemu = tmp_path / "data" / "Cemu"
        machine.core_info.options = [standalone_option("Cemu", emulator="CEMU")]
        machine.resolver.declare("keys.txt", required_by=["CEMU"], place=str(cemu / "keys.txt"))
        machine.romm.add(1, "wiiu", "keys.txt", b"keys")

        await machine.service.download_all_firmware("wiiu", "wiiu")
        entry = (await machine.service.get_platform_firmware_status("wiiu", "wiiu"))["platform"]

        assert not cemu.exists()
        (row,) = [f for f in entry["files"] if f["file_name"] == "keys.txt"]
        assert row["place_refusal"] == {"reason": "folder_missing", "folder": str(cemu), "source": "retrodeck"}


class TestASourceWhoseRootsCouldNotBeAsked:
    @pytest.mark.parametrize(
        ("press", "args"),
        [
            ("download_all_firmware", ("saturn", "saturn")),
            ("download_required_firmware", ("saturn", "saturn")),
            ("download_platform_firmware_file", ("saturn", "saturn", "sega_101.bin")),
            ("update_bios_links", ("saturn", "saturn")),
        ],
    )
    async def test_no_bios_press_places_a_link_there(self, machine, press, args):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")
        for place in machine.links():
            os.unlink(place)
        machine.resolver.roots = None

        await getattr(machine.service, press)(*args)
        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        assert not os.path.lexists(machine.bios / "saturn_bios.bin")
        assert not os.path.lexists(machine.bios / "kronos" / "saturn_bios.bin")
        (row,) = [f for f in entry["files"] if f["declared_by"] == _YABA]
        assert row["place_refusal"]["reason"] == "root_assumed"
        assert row["place_refusal"]["source"] == "retrodeck"


class TestTwoSources:
    async def test_a_file_two_sources_need_lies_once_and_is_linked_into_both(self, machine, tmp_path):
        other_bios = tmp_path / "emudeck" / "bios"
        other_bios.mkdir(parents=True)
        other = FakeFirmwareResolver(
            bios_root=str(other_bios), present_probe=os.path.exists, source="emudeck", roots=_roots(other_bios)
        )
        other.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(other_bios / "saturn_bios.bin"),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )
        machine.resolver.other_sources.append(other)
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(machine.bios / "saturn_bios.bin"),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        result = await machine.service.download_all_firmware("saturn", "saturn")

        stored = str(machine.store_path("saturn", "sega_101.bin"))
        assert os.readlink(machine.bios / "saturn_bios.bin") == stored
        assert os.readlink(other_bios / "saturn_bios.bin") == stored
        assert [s.file_name for s in machine.uow.firmware_store.iter_all()] == ["sega_101.bin"]
        assert result["placed"] == 2


class TestAPlaceSomethingElseLiesAt:
    async def test_no_link_is_placed_over_it_and_the_result_counts_it(self, machine):
        _saturn(machine)
        (machine.bios / "saturn_bios.bin").write_bytes(b"the user's own copy")
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        result = await machine.service.download_all_firmware("saturn", "saturn")

        assert (machine.bios / "saturn_bios.bin").read_bytes() == b"the user's own copy"
        assert not (machine.bios / "saturn_bios.bin").is_symlink()
        assert (result["placed"], result["left_in_place"]) == (1, 1)

    async def test_download_required_counts_what_it_left_in_place(self, machine):
        _saturn(machine)
        (machine.bios / "saturn_bios.bin").write_bytes(b"the user's own copy")
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        result = await machine.service.download_required_firmware("saturn", "saturn", _KRONOS)

        assert (result["downloaded"], result["placed"], result["left_in_place"]) == (1, 1, 1)

    async def test_the_row_says_another_file_lies_there(self, machine):
        _saturn(machine)
        (machine.bios / "saturn_bios.bin").write_bytes(b"the user's own copy")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        (row,) = [f for f in entry["files"] if f["declared_by"] == _YABA]
        assert row["link"] == "occupied"


class TestReplacingAWrongFile:
    def _wrong(self, machine) -> Path:
        place = machine.bios / "saturn_bios.bin"
        place.write_bytes(b"a wrong image")
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(place),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
            checked="mismatch",
        )
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        return place

    async def test_download_required_leaves_it_and_the_row_offers_replace(self, machine):
        place = self._wrong(machine)

        await machine.service.download_required_firmware("saturn", "saturn")
        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        assert place.read_bytes() == b"a wrong image"
        (row,) = [f for f in entry["files"] if f["declared_by"] == _YABA]
        assert row["replace_offered"] is True
        assert entry["backup_root"] == str(machine.data / "backups" / "bios")

    async def test_replace_moves_it_to_the_backup_folder_and_links_tenders_copy(self, machine):
        place = self._wrong(machine)

        result = await machine.service.replace_bios_file("saturn", "saturn", str(place))

        backup = machine.data / "backups" / "bios" / "2026-10-21_20-00-00" / str(place).lstrip("/")
        assert result["backup_path"] == str(backup)
        assert backup.read_bytes() == b"a wrong image"
        assert os.readlink(place) == str(machine.store_path("saturn", "sega_101.bin"))

    async def test_the_backup_folder_is_named_on_the_machines_own_clock(self, machine, monkeypatch):
        monkeypatch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        place = self._wrong(machine)

        result = await machine.service.replace_bios_file("saturn", "saturn", str(place))

        # 20:00 UTC on 21 October is 22:00 in Berlin, still on summer time.
        backup = machine.data / "backups" / "bios" / "2026-10-21_22-00-00" / str(place).lstrip("/")
        assert result["backup_path"] == str(backup)
        assert backup.read_bytes() == b"a wrong image"

    async def test_a_link_that_cannot_be_placed_puts_the_old_file_back(self, machine, monkeypatch):
        place = self._wrong(machine)

        def refuse(_target, _place):
            raise PermissionError("simulated: read-only")

        monkeypatch.setattr(machine.store._files, "symlink", refuse)
        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        assert refused.value.reason == "replace_failed"
        assert refused.value.message == (
            f"Could not place a link at {place}: simulated: read-only. The old file is back where it was."
        )
        assert not place.is_symlink()
        assert place.read_bytes() == b"a wrong image"
        assert list((machine.data / "backups" / "bios").rglob("saturn_bios.bin")) == []

    async def test_the_old_file_stays_in_the_backup_where_its_place_is_taken_by_then(self, machine, monkeypatch):
        place = self._wrong(machine)

        def taken(_target, at):
            # Something else lands at the place between the backup and the link.
            Path(at).write_bytes(b"someone else's file")
            raise FileExistsError(17, "File exists")

        monkeypatch.setattr(machine.store._files, "symlink", taken)
        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        backup = machine.data / "backups" / "bios" / "2026-10-21_20-00-00" / str(place).lstrip("/")
        assert refused.value.reason == "replace_failed"
        assert refused.value.message == (
            f"Could not place a link at {place}: File exists. The old file stays in {backup}."
        )
        assert place.read_bytes() == b"someone else's file"
        assert backup.read_bytes() == b"a wrong image"

    async def test_the_old_file_stays_in_the_backup_where_it_cannot_be_put_back(self, machine, monkeypatch):
        place = self._wrong(machine)
        files = machine.store._files
        move_aside = files.move_aside

        def refuse(_target, _place):
            raise PermissionError(13, "Permission denied")

        def no_way_back(src, dst):
            if dst == str(place):
                raise OSError(18, "Invalid cross-device link")
            move_aside(src, dst)

        monkeypatch.setattr(files, "symlink", refuse)
        monkeypatch.setattr(files, "move_aside", no_way_back)
        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        backup = machine.data / "backups" / "bios" / "2026-10-21_20-00-00" / str(place).lstrip("/")
        assert refused.value.reason == "replace_failed"
        assert refused.value.message == (
            f"Could not place a link at {place}: Permission denied. The old file stays in {backup}."
        )
        assert not os.path.lexists(place)
        assert backup.read_bytes() == b"a wrong image"

    async def test_no_replace_without_a_library_copy_proven_by_its_checksum(self, machine):
        place = machine.bios / "keys.txt"
        place.write_bytes(b"wrong")
        machine.resolver.declare("keys.txt", required_by=[_YABA], place=str(place), checked="mismatch")
        machine.romm.add(1, "saturn", "keys.txt", b"keys")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]
        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        (row,) = [f for f in entry["files"] if f["file_name"] == "keys.txt"]
        assert row["replace_offered"] is False
        assert refused.value.reason == "not_replaceable"
        assert place.read_bytes() == b"wrong"

    async def test_a_file_the_resolver_reads_as_met_is_never_replaced(self, machine):
        place = machine.bios / "saturn_bios.bin"
        place.write_bytes(_SATURN)
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(place),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
            checked="verified",
        )
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        with pytest.raises(Refused):
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        assert not place.is_symlink()


class TestBringingLinksUpToDate:
    async def test_a_link_deleted_by_hand_is_placed_again(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        (machine.bios / "saturn_bios.bin").unlink()

        before = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]
        result = await machine.service.update_bios_links("saturn", "saturn")

        (row,) = [f for f in before["files"] if f["declared_by"] == _YABA]
        assert row["link"] == "not_linked"
        assert os.readlink(machine.bios / "saturn_bios.bin") == str(machine.store_path("saturn", "sega_101.bin"))
        assert result["placed"] == 1

    async def test_switching_the_emulator_places_its_links_from_the_store_and_downloads_nothing(self, machine):
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[_KRONOS],
            place=str(machine.bios / "kronos_only.bin"),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        machine.romm.add(2, "saturn", "unrelated.bin", b"x")
        await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")
        machine.romm.downloads.clear()
        (machine.bios / "kronos_only.bin").unlink()

        await machine.service.update_bios_links("saturn", "saturn")

        assert machine.romm.downloads == []
        assert (machine.bios / "kronos_only.bin").is_symlink()

    async def test_a_link_of_tenders_with_no_store_copy_left_is_removed(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        machine.store_path("saturn", "sega_101.bin").unlink()

        await machine.service.update_bios_links("saturn", "saturn")

        assert not os.path.lexists(machine.bios / "saturn_bios.bin")
        assert machine.links() == {}

    async def test_a_link_that_moved_with_its_folder_keeps_its_record(self, machine, tmp_path):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        moved = tmp_path / "sd" / "bios"
        moved.parent.mkdir()
        os.rename(machine.bios, moved)
        machine.resolver.placements = [
            type(p)(**{**p.__dict__, "place": p.place.replace(str(machine.bios), str(moved))})
            for p in machine.resolver.placements
        ]
        machine.resolver.roots = _roots(moved)

        await machine.service.update_bios_links("saturn", "saturn")

        assert set(machine.links()) == {str(moved / "saturn_bios.bin"), str(moved / "kronos" / "saturn_bios.bin")}


class TestOnlyAnInstalledEmulatorIsLinkedFor:
    async def test_no_link_goes_to_an_emulator_its_source_states_is_not_installed(self, machine):
        _saturn(machine)
        machine.resolver.not_installed = frozenset({_KRONOS})
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        await machine.service.download_all_firmware("saturn", "saturn")

        assert (machine.bios / "saturn_bios.bin").is_symlink()
        assert not os.path.lexists(machine.bios / "kronos" / "saturn_bios.bin")
        assert set(machine.links()) == {str(machine.bios / "saturn_bios.bin")}

    async def test_a_link_no_installed_emulator_wants_any_more_is_removed(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        machine.resolver.not_installed = frozenset({_KRONOS})

        result = await machine.service.update_bios_links("saturn", "saturn")

        assert not os.path.lexists(machine.bios / "kronos" / "saturn_bios.bin")
        assert (machine.bios / "saturn_bios.bin").is_symlink()
        assert set(machine.links()) == {str(machine.bios / "saturn_bios.bin")}
        assert machine.store_path("saturn", "sega_101.bin").exists()
        assert result["removed"] == 1

    async def test_a_file_someone_put_where_that_link_was_is_left_alone(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        kronos = machine.bios / "kronos" / "saturn_bios.bin"
        own = machine.bios / "my_saturn.bin"
        own.write_bytes(b"the user's own copy")
        kronos.unlink()
        kronos.symlink_to(own)
        machine.resolver.not_installed = frozenset({_KRONOS})

        await machine.service.update_bios_links("saturn", "saturn")

        assert os.readlink(kronos) == str(own)
        assert str(kronos) not in machine.links()

    async def test_an_unwanted_link_under_a_root_only_assumed_stays(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        machine.resolver.not_installed = frozenset({_KRONOS})
        machine.resolver.roots = _roots(machine.bios, "assumed")

        await machine.service.update_bios_links("saturn", "saturn")

        assert (machine.bios / "kronos" / "saturn_bios.bin").is_symlink()
        assert str(machine.bios / "kronos" / "saturn_bios.bin") in machine.links()

    async def test_a_link_in_a_source_not_read_stays(self, machine, tmp_path):
        other_bios = tmp_path / "emudeck" / "bios"
        other_bios.mkdir(parents=True)
        other = FakeFirmwareResolver(
            bios_root=str(other_bios), present_probe=os.path.exists, source="emudeck", roots=_roots(other_bios)
        )
        other.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(other_bios / "saturn_bios.bin"),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )
        machine.resolver.other_sources.append(other)
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        # Switched off, or its reading failed: its wants were not read, so nothing there is judged.
        other.resolved = False

        await machine.service.update_bios_links("saturn", "saturn")

        assert (other_bios / "saturn_bios.bin").is_symlink()
        assert str(other_bios / "saturn_bios.bin") in machine.links()

    async def test_its_row_says_the_emulator_is_not_installed_rather_than_not_linked_yet(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        machine.resolver.not_installed = frozenset({_KRONOS})

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        rows = _rows(entry)
        refusals = {row["declared_by"]: row["place_refusal"] for row in rows}
        assert refusals[_KRONOS] == {"reason": "not_installed", "folder": None, "source": "retrodeck"}
        assert refusals[_YABA] is None

    async def test_a_sealed_list_never_decides_that_a_link_is_unwanted(self, machine, tmp_path):
        other_bios = tmp_path / "emudeck" / "bios"
        other_bios.mkdir(parents=True)
        other = _LaunchReadingResolver(
            bios_root=str(other_bios), present_probe=os.path.exists, source="emudeck", roots=_roots(other_bios)
        )
        other.sealed = True
        other.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(other_bios / "saturn_bios.bin"),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
        )
        machine.resolver.other_sources.append(other)
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        assert (other_bios / "saturn_bios.bin").is_symlink()
        # The sealed list no longer names the place: an incomplete list is no evidence nobody wants it.
        other.placements = []

        await machine.service.update_bios_links("saturn", "saturn")

        assert (other_bios / "saturn_bios.bin").is_symlink()
        assert str(other_bios / "saturn_bios.bin") in machine.links()

    async def test_a_link_another_platforms_emulator_still_wants_stays(self, machine):
        boot = b"gb boot rom"
        place = machine.bios / "gb_bios.bin"
        for platform in ("gb", "gbc"):
            machine.romm.add({"gb": 1, "gbc": 2}[platform], platform, "gb_bios.bin", boot)
        machine.resolver.declare(
            "gb_bios.bin", required_by=[_YABA], place=str(place), identity_md5=_md5(boot), identity_kind=IDENTITY_FILE
        )
        await machine.service.download_all_firmware("gb", "gb")
        await machine.service.download_all_firmware("gbc", "gbc")
        # No emulator for Game Boy wants the place any more; Game Boy Color's still does.
        machine.resolver.not_installed_in = {"gb": frozenset({_YABA})}

        await machine.service.update_bios_links("gb", "gb")

        assert os.readlink(place) == str(machine.store_path("gb", "gb_bios.bin"))
        assert str(place) in machine.links()

    async def test_a_link_no_platform_with_store_files_wants_goes(self, machine):
        boot = b"gb boot rom"
        place = machine.bios / "gb_bios.bin"
        for platform in ("gb", "gbc"):
            machine.romm.add({"gb": 1, "gbc": 2}[platform], platform, "gb_bios.bin", boot)
        machine.resolver.declare(
            "gb_bios.bin", required_by=[_YABA], place=str(place), identity_md5=_md5(boot), identity_kind=IDENTITY_FILE
        )
        await machine.service.download_all_firmware("gb", "gb")
        await machine.service.download_all_firmware("gbc", "gbc")
        machine.resolver.not_installed_in = {"gb": frozenset({_YABA}), "gbc": frozenset({_YABA})}

        await machine.service.update_bios_links("gb", "gb")

        assert not os.path.lexists(place)
        assert str(place) not in machine.links()

    async def test_no_replace_for_an_emulator_its_source_states_is_not_installed(self, machine):
        place = machine.bios / "saturn_bios.bin"
        place.write_bytes(b"a wrong image")
        machine.resolver.declare(
            "saturn_bios.bin",
            required_by=[_YABA],
            place=str(place),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
            checked="mismatch",
        )
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        machine.resolver.not_installed = frozenset({_YABA})

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]
        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        (row,) = [f for f in entry["files"] if f["declared_by"] == _YABA]
        assert row["replace_offered"] is False
        assert refused.value.reason == "not_replaceable"
        assert place.read_bytes() == b"a wrong image"


_BOOT = b"gb boot rom"


class TestALinkAnotherPlatformMayStillWant:
    """Game Boy's link at a place Game Boy Color's emulator wants too, once no emulator of Game Boy's wants it."""

    async def _unwanted_on_gb(self, machine: _Machine) -> Path:
        place = machine.bios / "gb_bios.bin"
        machine.romm.add(1, "gb", "gb_bios.bin", _BOOT)
        machine.resolver.declare(
            "gb_bios.bin", required_by=[_YABA], place=str(place), identity_md5=_md5(_BOOT), identity_kind=IDENTITY_FILE
        )
        await machine.service.download_all_firmware("gb", "gb")
        assert place.is_symlink()
        machine.resolver.not_installed_in = {"gb": frozenset({_YABA})}
        machine.platform_systems.listed = frozenset({PlatformKeys("gb", "gb"), PlatformKeys("gbc", "gbc")})
        return place

    def _gbc_wants_nothing(self, machine: _Machine) -> None:
        machine.resolver.not_installed_in = {"gb": frozenset({_YABA}), "gbc": frozenset({_YABA})}

    def _stays(self, machine: _Machine, place: Path) -> None:
        assert os.readlink(place) == str(machine.store_path("gb", "gb_bios.bin"))
        assert str(place) in machine.links()

    def _goes(self, machine: _Machine, place: Path) -> None:
        assert not os.path.lexists(place)
        assert str(place) not in machine.links()

    async def test_a_listed_platform_without_store_files_that_wants_the_place_keeps_it(self, machine):
        place = await self._unwanted_on_gb(machine)

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    @pytest.mark.parametrize(
        "system",
        ["gbc", (SystemPair("esde", "gbc"), SystemPair("esde", "sgb"))],
        ids=["one system", "several systems"],
    )
    async def test_another_folder_of_the_same_slug_that_wants_the_place_keeps_it(self, machine, system):
        """#2217 D16: a folder sharing the slug may be another system, so it is asked too."""
        place = await self._unwanted_on_gb(machine)
        self._gbc_wants_nothing(machine)
        machine.resolver.not_installed_in = {"gb": frozenset({_YABA})}
        japan = PlatformKeys("gb", "gbjp")
        machine.platform_systems.listed = frozenset({PlatformKeys("gb", "gb"), japan})
        several = isinstance(system, tuple) and not isinstance(system, SystemPair)
        machine.platform_systems.answers["gbjp"] = platform_answer(SEVERAL if several else FOUND, japan, system)

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    async def test_it_goes_once_no_listed_platform_wants_it(self, machine):
        place = await self._unwanted_on_gb(machine)
        self._gbc_wants_nothing(machine)

        await machine.service.update_bios_links("gb", "gb")

        self._goes(machine, place)

    async def test_a_platform_whose_system_could_not_be_asked_keeps_it(self, machine):
        place = await self._unwanted_on_gb(machine)
        self._gbc_wants_nothing(machine)
        machine.platform_systems.answers["gbc"] = platform_answer(
            UNASKED, "gbc", name="gbc", source=None, unasked="server_unreachable"
        )

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    async def test_a_source_not_read_for_another_platforms_system_keeps_it(self, machine):
        place = await self._unwanted_on_gb(machine)
        self._gbc_wants_nothing(machine)
        machine.resolver.unread_in = frozenset({"gbc"})

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    async def test_without_a_kept_listing_of_romms_platforms_it_stays(self, machine):
        place = await self._unwanted_on_gb(machine)
        self._gbc_wants_nothing(machine)
        machine.platform_systems.listed = None

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    async def test_a_sealed_list_that_states_the_place_keeps_it(self, machine):
        place = await self._unwanted_on_gb(machine)
        machine.resolver.sealed_in = frozenset({"gbc"})

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    async def test_a_platform_whose_system_is_switched_off_is_asked_all_the_same(self, machine):
        place = await self._unwanted_on_gb(machine)
        machine.platform_systems.answers["gbc"] = platform_answer(SWITCHED_OFF, "gbc", "gbc", name="gbc", source=None)

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)

    async def test_a_platform_with_no_system_wants_nothing(self, machine):
        place = await self._unwanted_on_gb(machine)
        machine.platform_systems.answers["gbc"] = platform_answer(NO_SYSTEM, "gbc", name="gbc", source=None)

        await machine.service.update_bios_links("gb", "gb")

        self._goes(machine, place)

    async def test_each_system_is_read_once_however_many_platforms_share_it(self, machine):
        await self._unwanted_on_gb(machine)
        self._gbc_wants_nothing(machine)
        machine.platform_systems.listed = frozenset(
            {PlatformKeys("gb", "gb"), PlatformKeys("gbc", "gbc"), PlatformKeys("gbc-hacks", "gbc-hacks")}
        )
        machine.platform_systems.mapping = {"gbc-hacks": "gbc"}
        machine.resolver.calls.clear()

        await machine.service.update_bios_links("gb", "gb")

        assert machine.resolver.calls.count("gbc") == 1

    async def test_the_asking_stops_once_every_link_is_known_to_be_wanted(self, machine):
        place = await self._unwanted_on_gb(machine)
        machine.platform_systems.listed = frozenset(
            {PlatformKeys("gb", "gb"), PlatformKeys("gbc", "gbc"), PlatformKeys("sgb", "sgb")}
        )
        machine.resolver.calls.clear()

        await machine.service.update_bios_links("gb", "gb")

        self._stays(machine, place)
        assert "gbc" in machine.resolver.calls
        assert "sgb" not in machine.resolver.calls

    async def test_a_folder_another_platforms_emulator_reads_keeps_the_links_of_the_images_it_recognises(self, machine):
        folder = machine.bios / "pcsx2" / "bios"
        folder.mkdir(parents=True)
        images = {"SCPH-39001.bin": b"usa", "SCPH-70004.bin": b"europe"}
        machine.core_info.options = [libretro_option("pcsx2_libretro", "LRPS2")]
        machine.resolver.declare(
            "bios",
            required_by=["pcsx2_libretro.so"],
            place=str(folder),
            relative_path="pcsx2/bios",
            declares_directory=True,
            folder_md5s=frozenset(_md5(data) for data in images.values()),
        )
        for firmware_id, (name, data) in enumerate(images.items(), start=1):
            machine.romm.add(firmware_id, "ps2", name, data)
        await machine.service.download_all_firmware("ps2", "ps2")
        machine.resolver.not_installed_in = {"ps2": frozenset({"pcsx2_libretro.so"})}
        machine.platform_systems.listed = frozenset(
            {PlatformKeys("ps2", "ps2"), PlatformKeys("ps2-homebrew", "ps2-homebrew")}
        )
        # The folder another platform's emulator reads recognises the USA image only.
        machine.resolver.placements = [
            replace(placement, folder_md5s=frozenset({_md5(b"usa")})) for placement in machine.resolver.placements
        ]

        await machine.service.update_bios_links("ps2", "ps2")

        assert os.readlink(folder / "SCPH-39001.bin") == str(machine.store_path("ps2", "SCPH-39001.bin"))
        assert not os.path.lexists(folder / "SCPH-70004.bin")

    async def test_a_download_keeps_it_where_a_listed_platform_still_wants_it(self, machine):
        place = await self._unwanted_on_gb(machine)

        await machine.service.download_all_firmware("gb", "gb")

        self._stays(machine, place)

    async def test_a_replacement_keeps_it_where_a_listed_platform_still_wants_it(self, machine):
        place = await self._unwanted_on_gb(machine)
        other = machine.bios / "gb_colors.bin"
        other.write_bytes(b"a wrong palette")
        machine.romm.add(2, "gb", "gb_colors.bin", b"the right palette")
        machine.resolver.declare(
            "gb_colors.bin",
            required_by=[_KRONOS],
            place=str(other),
            identity_md5=_md5(b"the right palette"),
            identity_kind=IDENTITY_FILE,
            checked="mismatch",
        )

        await machine.service.replace_bios_file("gb", "gb", str(other))

        assert other.is_symlink()
        self._stays(machine, place)


class TestAPlaceAnotherPlatformsLinkServes:
    async def test_it_reads_linked_for_that_platform_and_its_own_copy_takes_over_once_that_goes(self, machine):
        boot = b"gb boot rom"
        for platform in ("gb", "gbc"):
            machine.romm.add({"gb": 1, "gbc": 2}[platform], platform, "gb_bios.bin", boot)
        machine.resolver.declare(
            "gb_bios.bin",
            required_by=[_YABA],
            place=str(machine.bios / "gb_bios.bin"),
            identity_md5=_md5(boot),
            identity_kind=IDENTITY_FILE,
        )
        await machine.service.download_all_firmware("gb", "gb")
        await machine.service.download_all_firmware("gbc", "gbc")

        machine.uow.kv_config.set("platform_names", json.dumps({"gb": "Game Boy", "gbc": "Game Boy Color"}))
        gbc = (await machine.service.get_platform_firmware_status("gbc", "gbc"))["platform"]
        (row,) = [f for f in gbc["files"] if f["declared_by"] == _YABA]
        assert (row["link"], row["linked_for"], row["linked_for_name"]) == ("linked_elsewhere", "gb", "Game Boy")

        await machine.service.delete_platform_bios("gb", "gb")
        await machine.service.update_bios_links("gbc", "gbc")

        assert os.readlink(machine.bios / "gb_bios.bin") == str(machine.store_path("gbc", "gb_bios.bin"))


class TestDeleting:
    async def test_a_rows_delete_removes_the_store_file_and_every_link_to_it(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")

        result = await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert not machine.store_path("saturn", "sega_101.bin").exists()
        assert not os.path.lexists(machine.bios / "saturn_bios.bin")
        assert not os.path.lexists(machine.bios / "kronos" / "saturn_bios.bin")
        assert machine.links() == {}
        assert result["deleted_count"] == 1

    async def test_the_platform_count_takes_every_store_copy(self, machine):
        """Two copies of the same bytes, and a copy only another emulator asks for, all count and all go."""
        _saturn(machine)
        other = b"kronos only"
        machine.resolver.declare(
            "kronos_extra.bin",
            required_by=[_KRONOS],
            place=str(machine.bios / "kronos" / "kronos_extra.bin"),
            identity_md5=_md5(other),
            identity_kind=IDENTITY_FILE,
        )
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        machine.romm.add(2, "saturn", "Sega_100.bin", _SATURN)
        machine.romm.add(3, "saturn", "kronos_extra.bin", other)
        await machine.service.download_all_firmware("saturn", "saturn")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]
        deleted = await machine.service.delete_platform_bios("saturn", "saturn")

        assert entry["deletable_count"] == 3
        assert deleted["deleted_count"] == 3

    async def test_a_games_answer_offers_the_delete_of_a_store_file(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")

        answer = await machine.service.check_platform_bios("saturn", "saturn")

        stored = [row for row in _rows(answer) if row["store_file"] == "sega_101.bin"]
        assert stored
        assert {(row["delete_name"], row["deletable_count"]) for row in stored} == {("sega_101.bin", 1)}
        assert answer["deletable_count"] == 1

    async def test_a_file_the_user_placed_stays(self, machine):
        _saturn(machine)
        (machine.bios / "saturn_bios.bin").write_bytes(b"mine")
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")

        await machine.service.delete_platform_bios("saturn", "saturn")

        assert (machine.bios / "saturn_bios.bin").read_bytes() == b"mine"

    async def test_a_link_under_an_assumed_root_stays_with_its_record_and_goes_once_the_root_is_read(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        machine.resolver.roots = _roots(machine.bios, provenance="assumed")

        result = await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert not machine.store_path("saturn", "sega_101.bin").exists()
        assert os.path.lexists(machine.bios / "saturn_bios.bin")
        assert {(kept["kind"], kept["source"]) for kept in result["kept"]} == {("link", "retrodeck")}
        assert {kept["place"] for kept in result["kept"]} == {
            str(machine.bios / "saturn_bios.bin"),
            str(machine.bios / "kronos" / "saturn_bios.bin"),
        }
        assert len(machine.links()) == 2

        machine.resolver.roots = _roots(machine.bios)
        await machine.service.update_bios_links("saturn", "saturn")

        assert not os.path.lexists(machine.bios / "saturn_bios.bin")
        assert machine.links() == {}

    async def test_a_bios_file_downloaded_before_the_store_stays_and_its_delete_removes_it_there(self, machine):
        older = machine.bios / "saturn_bios.bin"
        older.write_bytes(_SATURN)
        machine.uow.bios_files.save(
            BiosFile.mark_downloaded(
                platform_folder="saturn",
                file_name="sega_101.bin",
                file_path=str(older),
                downloaded_at="2026-01-01T00:00:00",
            )
        )
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]
        assert older.read_bytes() == _SATURN
        (row,) = [f for f in entry["files"] if f["declared_by"] == _YABA]
        assert row["delete_name"] == "sega_101.bin"

        await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert not older.exists()
        assert list(machine.uow.bios_files.iter_all()) == []

    async def test_a_rows_delete_whose_older_download_fails_to_go_says_what_it_removed(self, machine, monkeypatch):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        older = machine.bios / "sega_101.bin"
        older.write_bytes(_SATURN)
        machine.uow.bios_files.save(
            BiosFile.mark_downloaded(
                platform_folder="saturn",
                file_name="sega_101.bin",
                file_path=str(older),
                downloaded_at="2026-01-01T00:00:00",
            )
        )
        remove_file = machine.store._files.remove_file

        def refuse_the_older(path: str) -> None:
            if path == str(older):
                raise PermissionError(13, "Permission denied")
            remove_file(path)

        monkeypatch.setattr(machine.store._files, "remove_file", refuse_the_older)

        result = await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert result == FirmwareDeletionIncomplete(
            reason="delete_incomplete",
            message="Deleted 1 file(s). Could not delete sega_101.bin: [Errno 13] Permission denied",
            deleted_count=1,
        )
        assert not machine.store_path("saturn", "sega_101.bin").exists()
        assert older.exists()


class TestAFolderTheEmulatorLists:
    async def test_every_recognised_ps2_bios_is_linked_into_the_folder_under_its_name_and_has_a_row(self, machine):
        folder = machine.bios / "pcsx2" / "bios"
        folder.mkdir(parents=True)
        images = {"SCPH-39001.bin": b"usa", "SCPH-70004.bin": b"europe"}
        machine.core_info.options = [libretro_option("pcsx2_libretro", "LRPS2")]
        machine.resolver.declare(
            "bios",
            required_by=["pcsx2_libretro.so"],
            place=str(folder),
            relative_path="pcsx2/bios",
            declares_directory=True,
            folder_md5s=frozenset(_md5(data) for data in images.values()),
        )
        for firmware_id, (name, data) in enumerate(images.items(), start=1):
            machine.romm.add(firmware_id, "ps2", name, data)

        await machine.service.download_all_firmware("ps2", "ps2")
        entry = (await machine.service.get_platform_firmware_status("ps2", "ps2"))["platform"]

        for name in images:
            assert os.readlink(folder / name) == str(machine.store_path("ps2", name))
        rows = {f["file_name"]: f for f in entry["files"] if f["in_folder"] == "pcsx2/bios"}
        assert set(rows) == set(images)
        assert all(row["declared_kind"] == "file" for row in rows.values())

    async def test_a_file_in_the_folder_that_is_not_tenders_has_a_row_and_no_delete(self, machine):
        folder = machine.bios / "pcsx2" / "bios"
        folder.mkdir(parents=True)
        (folder / "mine.bin").write_bytes(b"mine")
        machine.core_info.options = [libretro_option("pcsx2_libretro", "LRPS2")]
        machine.resolver.declare(
            "bios",
            required_by=["pcsx2_libretro.so"],
            place=str(folder),
            relative_path="pcsx2/bios",
            declares_directory=True,
            folder_files=(FolderFile(path=str(folder / "mine.bin"), satisfied=True, description="Europe"),),
        )

        entry = (await machine.service.get_platform_firmware_status("ps2", "ps2"))["platform"]

        (row,) = [f for f in entry["files"] if f["file_name"] == "mine.bin"]
        assert (row["satisfied"], list(row["images"]), row["deletable_count"]) == (True, ["Europe"], 0)


class TestOnlyTheStore:
    async def test_for_an_emulator_the_resolver_does_not_cover_a_download_lands_in_the_store_only(self, machine):
        machine.core_info.options = [standalone_option("Ryubing", emulator="RYUBING")]
        machine.resolver.describe_emulator("RYUBING", declaration="unsupported")
        machine.romm.add(1, "switch", "prod.keys", b"keys")

        await machine.service.download_all_firmware("switch", "switch")
        entry = (await machine.service.get_platform_firmware_status("switch", "switch"))["platform"]

        assert machine.store_path("switch", "prod.keys").exists()
        assert list(machine.bios.rglob("*")) == []
        assert entry["store_only"] == "unsupported"

    async def test_for_a_platform_no_source_answers_for_a_download_lands_in_the_store_only(self, machine):
        machine.platform_systems.answers["switch"] = platform_answer(
            UNASKED, "switch", name="switch", source=None, unasked=NO_SOURCE_DETECTED
        )
        machine.romm.add(1, "switch", "prod.keys", b"keys")

        result = await machine.service.download_all_firmware("switch", "switch")
        entry = (await machine.service.get_platform_firmware_status("switch", "switch"))["platform"]

        assert result["downloaded"] == 1
        assert machine.store_path("switch", "prod.keys").exists()
        assert entry["store_only"] == "no_source"

    @pytest.mark.parametrize(
        ("unasked", "source", "unanswered", "reason"),
        [
            (ALL_SOURCES_SWITCHED_OFF, None, None, "switched_off"),
            ("server_unreachable", None, NO_SOURCE_DETECTED, "no_source"),
            ("server_unreachable", None, ALL_SOURCES_SWITCHED_OFF, "switched_off"),
            ("catalogue_invalid", RETRODECK_SOURCE, None, "catalogue_invalid"),
            ("server_unreachable", RETRODECK_SOURCE, None, "server_unreachable"),
        ],
    )
    async def test_a_platform_no_source_was_asked_for_says_why_it_was_not(
        self, machine, unasked, source, unanswered, reason
    ):
        machine.platform_systems.answers["switch"] = platform_answer(
            UNASKED, "switch", name="switch", source=source, unasked=unasked, unanswered=unanswered
        )

        entry = (await machine.service.get_platform_firmware_status("switch", "switch"))["platform"]

        assert entry["store_only"] == reason

    @pytest.mark.parametrize(
        ("state", "system", "reason"),
        [
            (NO_SYSTEM, None, "no_platform_system"),
            (UNMATCHED, None, "platform_unmatched"),
            (CONTRADICTED, None, "platform_pairs_contradict"),
            (SWITCHED_OFF, "switch", "platform_system_off"),
            (NOT_HERE, "switch", "platform_system_not_here"),
        ],
    )
    async def test_a_platform_with_no_system_to_use_says_its_own_reason_never_no_source(
        self, machine, state, system, reason
    ):
        """The source answered; what it answered is why the download is linked nowhere."""
        machine.platform_systems.answers["switch"] = platform_answer(state, "switch", system, name="switch")
        machine.romm.add(1, "switch", "prod.keys", b"keys")

        await machine.service.download_all_firmware("switch", "switch")
        entry = (await machine.service.get_platform_firmware_status("switch", "switch"))["platform"]

        assert machine.store_path("switch", "prod.keys").exists()
        assert entry["store_only"] == reason

    @pytest.mark.parametrize(
        ("slug", "systems"),
        [("saturn", ("saturn", "saturnjp")), ("sms", ("mark3", "mastersystem"))],
    )
    async def test_a_platform_of_several_systems_is_linked_nowhere_and_says_so(self, machine, slug, systems):
        """#2225 D8: a link lands in one system's place, so several systems take the store only."""
        _saturn(machine)
        several = tuple(SystemPair("esde", system) for system in systems)
        machine.platform_systems.answers[slug] = platform_answer(SEVERAL, slug, several, name=slug)
        machine.romm.add(1, slug, "sega_101.bin", _SATURN)

        result = await machine.service.download_all_firmware(slug, slug)
        links = await machine.service.update_bios_links(slug, slug)
        entry = (await machine.service.get_platform_firmware_status(slug, slug))["platform"]

        assert machine.store_path(slug, "sega_101.bin").exists()
        assert [path for path in machine.bios.rglob("*") if path.is_symlink()] == []
        assert (result["placed"], links["placed"]) == (0, 0)
        assert entry["store_only"] == "platform_systems_several"

    @pytest.mark.parametrize(
        ("press", "more"),
        [("download_platform_firmware_file", ("sega_101.bin",)), ("download_required_firmware", (_YABA,))],
    )
    async def test_a_download_of_several_systems_links_nothing_into_the_one_games_land_in(self, machine, press, more):
        _saturn(machine)
        _master_system_of_several(machine)

        result = await getattr(machine.service, press)("sms", "sms", *more)

        assert machine.store_path("sms", "sega_101.bin").exists()
        assert [path for path in machine.bios.rglob("*") if path.is_symlink()] == []
        assert (result["downloaded"], result["placed"]) == (1, 0)

    async def test_no_file_is_replaced_for_the_system_games_of_several_land_in(self, machine):
        _saturn(machine)
        _master_system_of_several(machine)
        place = machine.bios / "smsbios.bin"
        place.write_bytes(b"a wrong image")
        machine.resolver.declare(
            "smsbios.bin",
            required_by=[_YABA],
            place=str(place),
            identity_md5=_md5(_SATURN),
            identity_kind=IDENTITY_FILE,
            checked="mismatch",
        )

        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("sms", "sms", str(place))

        assert refused.value.reason == "not_replaceable"
        assert place.read_bytes() == b"a wrong image"

    async def test_a_game_s_answer_carries_what_its_store_only_line_is_worded_from(self, machine):
        several = (SystemPair("esde", "saturn"), SystemPair("esde", "saturnjp"))
        machine.platform_systems.answers["saturn"] = platform_answer(SEVERAL, "saturn", several, name="Saturn")

        answer = await machine.service.check_platform_bios("saturn", "saturn")

        assert answer["store_only"] == "platform_systems_several"
        assert answer["platform_system"]["systems"] == ["saturn", "saturnjp"]
        assert answer["emulator_source"] == {"kind": "retrodeck", "starts_games": True}

    async def test_download_all_fetches_a_file_no_emulator_asks_for_and_lists_it_as_used_by_none(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "extra.bin", b"nobody asks")

        await machine.service.download_all_firmware("saturn", "saturn")
        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        (row,) = [f for f in entry["files"] if f["file_name"] == "extra.bin"]
        assert (row["declared_by"], row["store_file"], row["delete_name"]) == (None, "extra.bin", "extra.bin")


class TestAStoreFileWithoutARecord:
    async def test_matching_bytes_are_taken_over_without_a_download(self, machine):
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        path = machine.store_path("saturn", "sega_101.bin")
        path.parent.mkdir(parents=True)
        path.write_bytes(_SATURN)

        result = await machine.service.download_all_firmware("saturn", "saturn")

        assert machine.romm.downloads == []
        assert [s.file_name for s in machine.uow.firmware_store.iter_all()] == ["sega_101.bin"]
        assert result["backups"] == []

    async def test_other_bytes_go_to_the_backup_folder_before_the_download(self, machine):
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        path = machine.store_path("saturn", "sega_101.bin")
        path.parent.mkdir(parents=True)
        path.write_bytes(b"something else")

        result = await machine.service.download_all_firmware("saturn", "saturn")

        (backup,) = result["backups"]
        assert Path(backup).read_bytes() == b"something else"
        assert path.read_bytes() == _SATURN


class TestTendersFolderRecords:
    async def test_the_store_names_the_folder_its_files_lie_under_and_forgetting_removes_the_links(self, machine):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")

        assert machine.store.recorded_folders() == frozenset({str(machine.tender)})
        machine.store.forget_records_under(str(machine.tender))

        assert machine.store.recorded_folders() == frozenset()
        assert not os.path.lexists(machine.bios / "saturn_bios.bin")
        assert machine.store_path("saturn", "sega_101.bin").exists()
        assert machine.links() == {}


class TestAStoreFileUnderAFolderWhoseRecordsMayNotChange:
    async def _recorded_elsewhere(self, machine) -> Path:
        """Saturn's BIOS in the store under Tender's folder, then the settings naming a folder on a drive."""
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        elsewhere = machine.tender.parent / "SD" / "Tender"
        elsewhere.mkdir(parents=True)
        machine.folder.named = elsewhere
        return elsewhere

    def _not_current(self, machine, elsewhere: Path) -> str:
        return (
            f"Tender's files are recorded under {machine.tender}, but the settings name {elsewhere} as Tender's folder."
        )

    async def test_a_rows_delete_that_reaches_only_that_file_is_refused_with_the_reason(self, machine):
        elsewhere = await self._recorded_elsewhere(machine)

        with pytest.raises(Refused) as refused:
            await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert refused.value.reason == "folder_unreachable"
        assert refused.value.message == self._not_current(machine, elsewhere)
        assert refused.value.details == {"folder": str(machine.tender), "state": FOLDER_NOT_CURRENT}
        assert machine.store_path("saturn", "sega_101.bin").read_bytes() == _SATURN
        assert os.readlink(machine.bios / "saturn_bios.bin") == str(machine.store_path("saturn", "sega_101.bin"))
        assert len(machine.links()) == 2
        assert [s.folder for s in machine.uow.firmware_store.iter_all()] == [str(machine.tender)]

    async def test_the_platforms_delete_removes_what_lies_under_the_named_folder_and_leaves_the_rest(self, machine):
        elsewhere = await self._recorded_elsewhere(machine)
        machine.romm.add(2, "saturn", "kronos_extra.bin", b"kronos only")
        await machine.service.download_platform_firmware_file("saturn", "saturn", "kronos_extra.bin")

        result = await machine.service.delete_platform_bios("saturn", "saturn")

        assert result == FirmwareDeletionIncomplete(
            reason="delete_incomplete",
            message=f"Deleted 1 file(s). Left sega_101.bin where it is: {self._not_current(machine, elsewhere)}",
            deleted_count=1,
        )
        assert not (elsewhere / "bios" / "saturn" / "kronos_extra.bin").exists()
        assert machine.store_path("saturn", "sega_101.bin").exists()
        assert [s.file_name for s in machine.uow.firmware_store.iter_all()] == ["sega_101.bin"]

    async def test_a_rows_delete_that_also_removes_an_older_download_says_what_it_removed_and_what_it_left(
        self, machine
    ):
        elsewhere = await self._recorded_elsewhere(machine)
        older = machine.bios / "sega_101.bin"
        self._older_download(machine, older)

        result = await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert result == FirmwareDeletionIncomplete(
            reason="delete_incomplete",
            message=f"Deleted 1 file(s). Left sega_101.bin where it is: {self._not_current(machine, elsewhere)}",
            deleted_count=1,
        )
        assert not older.exists()
        assert machine.store_path("saturn", "sega_101.bin").exists()

    def _older_download(self, machine, older: Path) -> None:
        older.parent.mkdir(parents=True, exist_ok=True)
        older.write_bytes(_SATURN)
        machine.uow.bios_files.save(
            BiosFile.mark_downloaded(
                platform_folder="saturn",
                file_name="sega_101.bin",
                file_path=str(older),
                downloaded_at="2026-01-01T00:00:00",
            )
        )

    async def test_a_rows_delete_whose_older_download_fails_to_go_answers_incomplete_with_both(
        self, machine, monkeypatch
    ):
        elsewhere = await self._recorded_elsewhere(machine)
        older = machine.bios / "sega_101.bin"
        self._older_download(machine, older)
        remove_file = machine.store._files.remove_file

        def refuse_the_older(path: str) -> None:
            if path == str(older):
                raise PermissionError(13, "Permission denied")
            remove_file(path)

        monkeypatch.setattr(machine.store._files, "remove_file", refuse_the_older)

        result = await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert result == FirmwareDeletionIncomplete(
            reason="delete_incomplete",
            message=(
                "Could not delete sega_101.bin: [Errno 13] Permission denied. "
                f"Left sega_101.bin where it is: {self._not_current(machine, elsewhere)}"
            ),
            deleted_count=0,
        )
        assert older.exists()
        assert machine.store_path("saturn", "sega_101.bin").exists()

    async def test_a_rows_delete_whose_older_download_is_kept_answers_incomplete(self, machine, tmp_path):
        elsewhere = await self._recorded_elsewhere(machine)
        older = tmp_path / "old-bios" / "sega_101.bin"
        self._older_download(machine, older)

        result = await machine.service.delete_bios_file("saturn", "saturn", "sega_101.bin")

        assert result == FirmwareDeletionIncomplete(
            reason="delete_incomplete",
            message=f"Left sega_101.bin where it is: {self._not_current(machine, elsewhere)}",
            deleted_count=0,
        )
        assert older.exists()
        assert machine.store_path("saturn", "sega_101.bin").exists()

    async def test_the_platforms_delete_names_a_failed_removal_and_the_file_it_left(self, machine, monkeypatch):
        elsewhere = await self._recorded_elsewhere(machine)
        machine.romm.add(2, "saturn", "kronos_extra.bin", b"kronos only")
        await machine.service.download_platform_firmware_file("saturn", "saturn", "kronos_extra.bin")
        extra = elsewhere / "bios" / "saturn" / "kronos_extra.bin"
        remove_file = machine.store._files.remove_file

        def refuse_the_extra(path: str) -> None:
            if path == str(extra):
                raise PermissionError(13, "Permission denied")
            remove_file(path)

        monkeypatch.setattr(machine.store._files, "remove_file", refuse_the_extra)

        result = await machine.service.delete_platform_bios("saturn", "saturn")

        assert result == FirmwareDeletionIncomplete(
            reason="delete_incomplete",
            message=(
                f"Deleted 0 file(s), 1 error(s). Left sega_101.bin where it is: {self._not_current(machine, elsewhere)}"
            ),
            deleted_count=0,
        )
        assert extra.exists()
        assert machine.store_path("saturn", "sega_101.bin").exists()

    @pytest.mark.parametrize("drive", ["there", "gone"])
    async def test_no_row_offers_its_delete_and_the_platforms_delete_does_not_count_it(self, machine, drive):
        await self._recorded_elsewhere(machine)
        machine.romm.add(2, "saturn", "kronos_extra.bin", b"kronos only")
        await machine.service.download_platform_firmware_file("saturn", "saturn", "kronos_extra.bin")
        if drive == "gone":
            machine.tender.rename(machine.tender.parent / "unmounted")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        held = [row for row in _rows(entry) if row["store_file"] == "sega_101.bin"]
        assert {row["declared_by"] for row in held} == {_YABA, _KRONOS}
        assert {(row["delete_name"], row["deletable_count"]) for row in held} == {(None, 0)}
        (extra,) = [row for row in entry["files"] if row["file_name"] == "kronos_extra.bin"]
        assert (extra["delete_name"], extra["deletable_count"]) == ("kronos_extra.bin", 1)
        assert entry["deletable_count"] == 1

    @pytest.mark.parametrize("drive", ["there", "gone"])
    async def test_a_games_answer_offers_no_delete_of_it_and_does_not_count_it(self, machine, drive):
        await self._recorded_elsewhere(machine)
        if drive == "gone":
            machine.tender.rename(machine.tender.parent / "unmounted")

        answer = await machine.service.check_platform_bios("saturn", "saturn")

        held = [row for row in _rows(answer) if row["store_file"] == "sega_101.bin"]
        assert held
        assert {(row["delete_name"], row["deletable_count"]) for row in held} == {(None, 0)}
        assert answer["deletable_count"] == 0

    async def test_a_row_beside_an_older_download_of_it_offers_the_delete_of_that_download_alone(self, machine):
        await self._recorded_elsewhere(machine)
        self._older_download(machine, machine.bios / "sega_101.bin")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        held = [row for row in _rows(entry) if row["store_file"] == "sega_101.bin"]
        assert {(row["delete_name"], row["deletable_count"]) for row in held} == {("sega_101.bin", 1)}
        assert entry["deletable_count"] == 1

    async def test_a_download_of_the_file_is_refused_with_the_reason_and_writes_nothing(self, machine):
        elsewhere = await self._recorded_elsewhere(machine)
        prepared = machine.folder.prepared

        with pytest.raises(Refused) as refused:
            await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")

        assert refused.value.reason == "folder_unreachable"
        assert refused.value.message == self._not_current(machine, elsewhere)
        assert refused.value.details == {"folder": str(machine.tender), "state": FOLDER_NOT_CURRENT}
        assert machine.folder.prepared == prepared
        assert machine.romm.downloads == [1]
        assert not (elsewhere / "bios").exists()
        assert [s.folder for s in machine.uow.firmware_store.iter_all()] == [str(machine.tender)]

    async def test_download_all_passes_over_it_with_the_reason_and_fetches_and_links_the_rest(self, machine):
        _saturn(machine)
        machine.resolver.declare(
            "kronos_extra.bin",
            required_by=[_KRONOS],
            place=str(machine.bios / "kronos" / "kronos_extra.bin"),
            identity_md5=_md5(b"kronos only"),
            identity_kind=IDENTITY_FILE,
        )
        machine.romm.add(1, "saturn", "a_first.bin", b"first")
        machine.romm.add(2, "saturn", "sega_101.bin", _SATURN)
        machine.romm.add(3, "saturn", "kronos_extra.bin", b"kronos only")
        await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")
        elsewhere = machine.tender.parent / "SD" / "Tender"
        elsewhere.mkdir(parents=True)
        machine.folder.named = elsewhere

        result = await machine.service.download_all_firmware("saturn", "saturn")

        assert result["downloaded"] == 2
        assert result["failed"] == ["sega_101.bin"]
        assert result["message"] == (
            "Downloaded 2 firmware files (1 failed: sega_101.bin). "
            f"Left sega_101.bin where it is: {self._not_current(machine, elsewhere)}"
        )
        assert machine.romm.downloads == [2, 1, 3]
        assert (elsewhere / "bios" / "saturn" / "a_first.bin").read_bytes() == b"first"
        assert os.readlink(machine.bios / "kronos" / "kronos_extra.bin") == str(
            elsewhere / "bios" / "saturn" / "kronos_extra.bin"
        )
        assert not (elsewhere / "bios" / "saturn" / "sega_101.bin").exists()
        assert os.readlink(machine.bios / "saturn_bios.bin") == str(machine.store_path("saturn", "sega_101.bin"))
        assert machine.uow.firmware_store.get("saturn", "sega_101.bin").folder == str(machine.tender)

    async def test_a_replace_with_the_file_is_refused_and_leaves_the_file_in_the_way(self, machine):
        place = TestReplacingAWrongFile()._wrong(machine)
        await machine.service.download_platform_firmware_file("saturn", "saturn", "sega_101.bin")
        elsewhere = machine.tender.parent / "SD" / "Tender"
        elsewhere.mkdir(parents=True)
        machine.folder.named = elsewhere

        with pytest.raises(Refused) as refused:
            await machine.service.replace_bios_file("saturn", "saturn", str(place))

        assert refused.value.message == self._not_current(machine, elsewhere)
        assert place.read_bytes() == b"a wrong image"
        assert not (machine.data / "backups").exists()
        assert not (elsewhere / "bios").exists()

    async def test_bringing_the_links_up_to_date_keeps_its_links_while_its_drive_is_gone(self, machine):
        await self._recorded_elsewhere(machine)
        links = machine.links()
        assert set(links) == {str(machine.bios / "saturn_bios.bin"), str(machine.bios / "kronos" / "saturn_bios.bin")}
        machine.tender.rename(machine.tender.parent / "unmounted")

        await machine.service.update_bios_links("saturn", "saturn")

        assert machine.links() == links
        for place, link in links.items():
            assert os.readlink(place) == link.target

    async def test_bringing_the_links_up_to_date_places_no_new_link_to_it_while_its_drive_is_there(self, machine):
        await self._recorded_elsewhere(machine)
        kronos = str(machine.bios / "kronos" / "saturn_bios.bin")
        os.remove(kronos)
        machine.uow.firmware_links.delete(kronos)

        await machine.service.update_bios_links("saturn", "saturn")

        assert not os.path.lexists(kronos)
        assert list(machine.links()) == [str(machine.bios / "saturn_bios.bin")]

    async def test_a_row_whose_place_gets_no_link_to_it_names_the_folder_it_is_recorded_under(self, machine):
        await self._recorded_elsewhere(machine)
        kronos = str(machine.bios / "kronos" / "saturn_bios.bin")
        os.remove(kronos)
        machine.uow.firmware_links.delete(kronos)

        await machine.service.update_bios_links("saturn", "saturn")
        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        rows = _rows(entry)
        by_emulator = {row["declared_by"]: row for row in rows}
        assert by_emulator[_KRONOS]["place_refusal"] == {
            "reason": "folder_not_current",
            "folder": str(machine.tender),
            "source": "retrodeck",
        }
        assert by_emulator[_KRONOS]["replace_offered"] is False
        assert not os.path.lexists(kronos)
        assert (by_emulator[_YABA]["place_refusal"], by_emulator[_YABA]["link"]) == (None, "linked")

    async def test_while_its_drive_is_gone_every_row_wanting_it_names_the_folder_and_holds_its_copy(self, machine):
        await self._recorded_elsewhere(machine)
        kronos = str(machine.bios / "kronos" / "saturn_bios.bin")
        os.remove(kronos)
        machine.uow.firmware_links.delete(kronos)
        machine.tender.rename(machine.tender.parent / "unmounted")

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        rows = _rows(entry)
        by_emulator = {row["declared_by"]: row for row in rows}
        for emulator in (_YABA, _KRONOS):
            # The store copy on the row is what keeps the panel from offering its Download (`isFetchable`).
            assert (by_emulator[emulator]["store_file"], by_emulator[emulator]["link"]) == (
                "sega_101.bin",
                "not_linked",
            )
            assert by_emulator[emulator]["place_refusal"] == {
                "reason": "folder_not_current",
                "folder": str(machine.tender),
                "source": "retrodeck",
            }

    async def test_while_its_drive_is_gone_download_required_leaves_it_out(self, machine):
        await self._recorded_elsewhere(machine)
        kronos = str(machine.bios / "kronos" / "saturn_bios.bin")
        os.remove(kronos)
        machine.uow.firmware_links.delete(kronos)
        machine.tender.rename(machine.tender.parent / "unmounted")

        result = await machine.service.download_required_firmware("saturn", "saturn", emulator=_KRONOS)

        assert (result["downloaded"], result["failed"]) == (0, [])
        assert machine.romm.downloads == [1]
        assert not os.path.lexists(kronos)

    @pytest.mark.parametrize("on_server", [True, False])
    async def test_while_its_drive_is_gone_a_copy_that_fills_no_requirement_keeps_its_row(self, machine, on_server):
        machine.romm.add(2, "saturn", "extra.bin", b"x")
        await self._recorded_elsewhere(machine)
        machine.tender.rename(machine.tender.parent / "unmounted")
        if not on_server:
            del machine.romm.files[2]

        entry = (await machine.service.get_platform_firmware_status("saturn", "saturn"))["platform"]

        (row,) = [f for f in entry["files"] if f["file_name"] == "extra.bin"]
        assert (row["store_file"], row["on_server"]) == ("extra.bin", on_server)

    @pytest.mark.parametrize("drive", ["there", "gone"])
    async def test_a_folder_rows_free_place_names_the_folder_it_is_recorded_under(self, machine, drive):
        folder = machine.bios / "pcsx2" / "bios"
        folder.mkdir(parents=True)
        machine.core_info.options = [libretro_option("pcsx2_libretro", "LRPS2")]
        machine.resolver.declare(
            "bios",
            required_by=["pcsx2_libretro.so"],
            place=str(folder),
            relative_path="pcsx2/bios",
            declares_directory=True,
            folder_md5s=frozenset({_md5(b"usa")}),
        )
        machine.romm.add(1, "ps2", "SCPH-39001.bin", b"usa")
        await machine.service.download_all_firmware("ps2", "ps2")
        place = str(folder / "SCPH-39001.bin")
        os.remove(place)
        machine.uow.firmware_links.delete(place)
        elsewhere = machine.tender.parent / "SD" / "Tender"
        elsewhere.mkdir(parents=True)
        machine.folder.named = elsewhere
        if drive == "gone":
            machine.tender.rename(machine.tender.parent / "unmounted")

        await machine.service.update_bios_links("ps2", "ps2")
        entry = (await machine.service.get_platform_firmware_status("ps2", "ps2"))["platform"]

        (row,) = [f for f in entry["files"] if f["in_folder"] == "pcsx2/bios"]
        assert row["place_refusal"] == {
            "reason": "folder_not_current",
            "folder": str(machine.tender),
            "source": "retrodeck",
        }
        assert row["store_file"] == "SCPH-39001.bin"
        assert not os.path.lexists(place)
        assert machine.links() == {}

    async def test_the_named_folder_that_cannot_be_reached_holds_back_nothing_the_folder_rule_refuses_first(
        self, machine
    ):
        _saturn(machine)
        machine.romm.add(1, "saturn", "sega_101.bin", _SATURN)
        await machine.service.download_all_firmware("saturn", "saturn")
        machine.folder.unreachable = Refused("folder_unreachable", "Tender's folder cannot be reached.")

        outcome = machine.store.do_remove("saturn", None)

        assert (outcome.deleted, outcome.held_back) == (1, [])


class TestIdentifying:
    async def test_answers_every_name_the_resolver_knows(self, machine):
        assert await machine.service.identify_library_firmware("1" * 32) == {
            "success": True,
            "known_as": ["gb_bios.bin"],
        }

    async def test_refuses_anything_but_a_checksum(self, machine):
        with pytest.raises(Refused):
            await machine.service.identify_library_firmware("../etc")


class TestFolderRule:
    @pytest.mark.parametrize(
        ("call", "args"),
        [
            ("download_all_firmware", ("saturn", "saturn")),
            ("download_required_firmware", ("saturn", "saturn")),
            ("download_platform_firmware_file", ("saturn", "saturn", "sega_101.bin")),
            ("update_bios_links", ("saturn", "saturn")),
            ("replace_bios_file", ("saturn", "saturn", "/x")),
            ("delete_bios_file", ("saturn", "saturn", "sega_101.bin")),
            ("delete_platform_bios", ("saturn", "saturn")),
        ],
    )
    async def test_each_use_case_names_the_folder_rule(self, machine, call, args):
        refusal = Refused("folder_unreachable", "Tender's folder cannot be reached.")
        machine.service._rules = _make_conflict_rules(folder_unreachable=refusal)
        use_case = getattr(machine.service, call)

        with pytest.raises(Refused) as refused:
            await use_case(*args)

        assert refused.value.reason == "folder_unreachable"
