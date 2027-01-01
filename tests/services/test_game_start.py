"""Tests for GameStartService — one start of a game: the resolver's command, handed to the launcher (#2221 D7, D15).

The command reader and the hand-over are stand-ins that record what they are
asked; the entry in effect and the path come through the same fake seams the
other launch tests use, and the conflict rules are the real ones.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pytest
from _factories import (
    _make_conflict_rules,
    _make_prune_conflicts,
    _record_operations_at_lease,
    _refused_by_conflict_rule,
)
from fakes.fake_active_core_resolver import FakeActiveCoreResolver
from fakes.fake_core_info_provider import FakeCoreInfoProvider, libretro_option, standalone_option
from fakes.fake_disc_resolver import FakeDiscResolver
from fakes.fake_platform_systems import FakePlatformSystems
from fakes.fake_retrodeck_folders import FakeRetroDeckFolders
from fakes.fake_save_file_store import FakeSaveFileStore
from fakes.fake_save_location_reader import FakeSaveLocationReader
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory
from fakes.running_loop import running_loop

from domain.disc_selection import Disc
from domain.emulator_choice import EmulatorChoice, ResolvedEmulator
from domain.emulator_commands import NOT_INSTALLED, PROGRAM, EmulatorOption
from domain.launchability import NOT_ESTABLISHED, STARTS, Launchability
from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from domain.start_command import ENVIRONMENT_UNREAD, SOURCE_STARTS_NO_GAMES, PreparedStart, StartCommand, StartRefused
from domain.tender_folder import TenderPlace
from lib.errors import Refused
from services.game_start import START_FOLDER, GameStartService, GameStartServiceConfig
from services.saves.rom_info import RomInfoService, RomInfoServiceConfig

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.platform_system import SystemArgument
    from domain.start_command import StartAnswer
    from domain.tender_folder import TenderPlace as Place
    from lib.prune_conflicts import PruneConflicts

_APP_ID = 2981234567
_ROMS = "/run/media/deck/Emulation/retrodeck/roms"
_GAME = f"{_ROMS}/n64/Game.z64"
_COMMAND = ("flatpak", "run", "--nosocket=wayland", "--command=/app/ra.sh", "net.retrodeck.retrodeck", _GAME)


class _Commands:
    """The resolver's command for every question, recorded."""

    def __init__(self, answer: StartAnswer | None = None) -> None:
        self.answer = answer if answer is not None else StartCommand(argv=_COMMAND, folder=None)
        self.asked: list[dict[str, Any]] = []

    def start_command(self, system: SystemArgument, launch: Launchability, **asked: Any) -> StartAnswer:
        self.asked.append({"system": system, "content_path": launch.start_path, "label": launch.entry, **asked})
        return self.answer


class _Handover:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.handed: list[tuple[int, str, tuple[str, ...], bool]] = []

    def hand_over(self, app_id: int, folder: str, argv: Sequence[str], *, create_folder: bool) -> None:
        if self.error is not None:
            raise self.error
        self.handed.append((app_id, folder, tuple(argv), create_folder))


class _TenderFolder:
    def place(self) -> Place:
        return TenderPlace(place="/home/deck", mount_point=None, default=True)


def _seed(
    uow: FakeUnitOfWork,
    *,
    app_id: int | None = _APP_ID,
    installed: bool = True,
    file_path: str = _GAME,
    rom_dir: str | None = None,
    selected_disc: str | None = None,
    system: str = "n64",
) -> None:
    with uow:
        uow.roms.save(
            Rom(
                rom_id=1,
                platform_slug="n64",
                name="Game",
                fs_name="Game.z64",
                shortcut_app_id=app_id,
                last_synced_at="2025-01-01T00:00:00",
            )
        )
        if installed:
            uow.rom_installs.save(
                RomInstall.mark_installed(
                    rom_id=1,
                    file_path=file_path,
                    rom_dir=rom_dir,
                    platform_slug=system,
                    system=system,
                    installed_at="2025-01-01T00:00:00",
                    origin=InstallOrigin.DOWNLOADED,
                )
            )
        if selected_disc is not None:
            uow.roms.set_selected_disc(1, selected_disc)


def _service(
    uow: FakeUnitOfWork,
    *,
    commands: _Commands | None = None,
    handover: _Handover | None = None,
    no_handover: bool = False,
    active_core: FakeActiveCoreResolver | None = None,
    disc_resolver: FakeDiscResolver | None = None,
    core_info: FakeCoreInfoProvider | None = None,
    prune_conflicts: PruneConflicts | None = None,
) -> GameStartService:
    return GameStartService(
        config=GameStartServiceConfig(
            uow_factory=FakeUnitOfWorkFactory(uow=uow),
            active_core=active_core
            if active_core is not None
            else FakeActiveCoreResolver(
                default_emulator=libretro_option("mupen64plus_next_libretro", "Mupen64Plus-Next")
            ),
            disc_resolver=disc_resolver if disc_resolver is not None else FakeDiscResolver(),
            core_info=core_info if core_info is not None else FakeCoreInfoProvider(),
            start_commands=commands if commands is not None else _Commands(),
            handover=None if no_handover else (handover if handover is not None else _Handover()),
            tender_folder=_TenderFolder(),
            start_folder=f"/data/{START_FOLDER}",
            loop=running_loop(),
            conflict_rules=_make_conflict_rules(prune_conflicts=prune_conflicts),
            log_debug=lambda msg: None,
        )
    )


async def _refusal(service: GameStartService) -> Refused:
    with pytest.raises(Refused) as refused:
        await service.prepare_game_start(1)
    return refused.value


class TestAStartThatComesAbout:
    async def test_the_resolvers_command_is_handed_over_and_the_launch_options_are_the_app_id(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()

        answer = await _service(uow, handover=handover).prepare_game_start(1)

        assert answer["success"] is True
        assert (answer["app_id"], answer["launch_options"]) == (_APP_ID, str(_APP_ID))
        assert answer["prune_lease_token"]
        assert [(app_id, argv) for app_id, _folder, argv, _create in handover.handed] == [(_APP_ID, _COMMAND)]

    async def test_it_is_asked_with_the_entry_in_effect_the_installs_system_and_the_games_own_path(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        commands = _Commands()

        await _service(uow, commands=commands).prepare_game_start(1)

        assert [(a["system"], a["content_path"], a["label"]) for a in commands.asked] == [
            ("n64", _GAME, "Mupen64Plus-Next")
        ]

    async def test_a_picked_disc_is_the_path_it_is_asked_with(self):
        uow = FakeUnitOfWork()
        folder = f"{_ROMS}/psx/Game"
        _seed(uow, file_path=f"{folder}/Game.m3u", rom_dir=folder, selected_disc="Game (Disc 2).chd")
        discs = FakeDiscResolver()
        discs.set_discs(
            folder,
            [
                Disc(filename="Game (Disc 1).chd", path=f"{folder}/Game (Disc 1).chd", label="Disc 1", index=1),
                Disc(filename="Game (Disc 2).chd", path=f"{folder}/Game (Disc 2).chd", label="Disc 2", index=2),
            ],
        )
        commands = _Commands()

        await _service(uow, commands=commands, disc_resolver=discs).prepare_game_start(1)

        assert commands.asked[0]["content_path"] == f"{folder}/Game (Disc 2).chd"

    async def test_the_launch_verdict_is_asked_with_the_entry_in_effect_and_the_games_own_path(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        core_info = FakeCoreInfoProvider()

        await _service(uow, core_info=core_info).prepare_game_start(1)

        assert core_info.launchability_calls == [("n64", _GAME, "Mupen64Plus-Next")]

    async def test_the_command_is_asked_in_the_reading_its_launch_verdict_was_asked_in(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        core_info = FakeCoreInfoProvider()
        commands = _Commands()

        await _service(uow, core_info=core_info, commands=commands).prepare_game_start(1)

        (reading,) = core_info.launchability_readings
        assert reading is not None
        assert commands.asked[0]["reading"] is reading

    async def test_the_games_folder_is_granted_writable_and_tenders_firmware_store_read_only(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        commands = _Commands()

        await _service(uow, commands=commands).prepare_game_start(1)

        assert commands.asked[0]["writable"] == (f"{_ROMS}/n64",)
        assert commands.asked[0]["read_only"] == ("/home/deck/Tender/bios",)

    async def test_a_game_with_a_folder_of_its_own_has_that_folder_granted(self):
        uow = FakeUnitOfWork()
        folder = f"{_ROMS}/psx/Game"
        _seed(uow, file_path=f"{folder}/Game (USA)/Game.cue", rom_dir=folder)
        commands = _Commands()

        await _service(uow, commands=commands).prepare_game_start(1)

        assert commands.asked[0]["writable"] == (folder,)

    async def test_the_folder_the_command_names_is_where_it_starts(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()
        commands = _Commands(StartCommand(argv=_COMMAND, folder="/home/deck/emu", create_folder=False))

        await _service(uow, commands=commands, handover=handover).prepare_game_start(1)

        assert [(folder, create) for _app, folder, _argv, create in handover.handed] == [("/home/deck/emu", False)]

    async def test_a_folder_the_command_names_and_the_frontend_creates_is_created(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()
        commands = _Commands(StartCommand(argv=_COMMAND, folder="/home/deck/emu", create_folder=True))

        await _service(uow, commands=commands, handover=handover).prepare_game_start(1)

        assert [(folder, create) for _app, folder, _argv, create in handover.handed] == [("/home/deck/emu", True)]

    async def test_a_command_that_names_no_folder_starts_in_tenders_own_which_is_created(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()

        await _service(uow, handover=handover).prepare_game_start(1)

        assert [(folder, create) for _app, folder, _argv, create in handover.handed] == [
            (f"/data/{START_FOLDER}", True)
        ]

    async def test_the_lease_is_taken_under_the_endpoints_operation(self, monkeypatch):
        uow = FakeUnitOfWork()
        _seed(uow)
        prune_conflicts = _make_prune_conflicts()
        seen = _record_operations_at_lease(prune_conflicts, monkeypatch)

        await _service(uow, prune_conflicts=prune_conflicts).prepare_game_start(1)

        assert seen == [["prepare_game_start"]]


class TestAGameKeptAsAFolder:
    """#2221 D3, D22: asked about its recorded file, the emulator gets the folder the resolver names it mounting."""

    _FOLDER = f"{_ROMS}/ps3/Game.ps3"
    _EBOOT = f"{_FOLDER}/PS3_GAME/USRDIR/EBOOT.BIN"
    _DIRECTORY = standalone_option("RPCS3 Directory (Standalone)")

    def _answering(self, mounted_disc: str | None, *, state: str = STARTS) -> tuple[FakeCoreInfoProvider, _Commands]:
        core_info = FakeCoreInfoProvider()
        core_info.launch_verdicts[self._DIRECTORY.label] = Launchability(
            state=state,
            entry=self._DIRECTORY.label,
            system="ps3",
            extension=".BIN",
            content_path=self._EBOOT,
            mounted_disc=mounted_disc,
        )
        return core_info, _Commands()

    async def _start(self, core_info: FakeCoreInfoProvider, commands: _Commands) -> None:
        uow = FakeUnitOfWork()
        _seed(uow, file_path=self._EBOOT, rom_dir=self._FOLDER, system="ps3")
        active_core = FakeActiveCoreResolver(default_emulator=self._DIRECTORY)
        await _service(uow, commands=commands, core_info=core_info, active_core=active_core).prepare_game_start(1)

    async def test_the_launch_verdict_is_asked_about_its_recorded_file_with_the_entry_in_effect(self):
        core_info, commands = self._answering(self._FOLDER)

        await self._start(core_info, commands)

        assert core_info.launchability_calls == [("ps3", self._EBOOT, self._DIRECTORY.label)]

    async def test_the_command_is_asked_with_the_folder_the_resolver_names_the_emulator_mounting(self):
        core_info, commands = self._answering(self._FOLDER)

        await self._start(core_info, commands)

        assert [(a["content_path"], a["label"], a["writable"]) for a in commands.asked] == [
            (self._FOLDER, self._DIRECTORY.label, (self._FOLDER,))
        ]

    async def test_a_mounted_disc_beside_a_verdict_not_established_is_still_what_the_emulator_gets(self):
        core_info, commands = self._answering(self._FOLDER, state=NOT_ESTABLISHED)

        await self._start(core_info, commands)

        assert commands.asked[0]["content_path"] == self._FOLDER

    async def test_where_the_resolver_names_no_mounted_disc_the_command_is_asked_with_the_recorded_file(self):
        """Never the folder Tender's own table of the boot folder would find (D22)."""
        core_info, commands = self._answering(None)

        await self._start(core_info, commands)

        assert commands.asked[0]["content_path"] == self._EBOOT


class TestTheSaveOfAGameWithNoDiscPickIsAskedAboutItsLaunchVerdictsPath:
    """#2221 Done when, for a game with no disc pick: its save lands where the resolver named it for that path.

    The save place is the resolver's answer for the system, path and entry it
    is asked about, so it is where the game saves when the start's launch
    verdict is asked about the same three (D3).
    """

    _FOLDER = f"{_ROMS}/ps3/Game.ps3"
    _EBOOT = f"{_FOLDER}/PS3_GAME/USRDIR/EBOOT.BIN"

    @staticmethod
    def _saves_asked(uow: FakeUnitOfWork, active_core: FakeActiveCoreResolver) -> list[tuple[Any, str, str | None]]:
        saves = FakeSaveLocationReader()
        RomInfoService(
            config=RomInfoServiceConfig(
                uow_factory=FakeUnitOfWorkFactory(uow=uow),
                save_file_store=FakeSaveFileStore(),
                retrodeck_folders=FakeRetroDeckFolders(),
                active_core=active_core,
                save_locations=saves,
                platform_systems=FakePlatformSystems(),
                logger=logging.getLogger(__name__),
            )
        ).save_answer(1)
        return saves.calls

    async def test_the_save_is_asked_with_the_system_path_and_entry_the_command_is_asked_with(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        active_core = FakeActiveCoreResolver(
            default_emulator=libretro_option("mupen64plus_next_libretro", "Mupen64Plus-Next")
        )
        commands = _Commands()

        await _service(uow, commands=commands, active_core=active_core).prepare_game_start(1)

        assert self._saves_asked(uow, active_core) == [
            (a["system"], a["content_path"], a["label"]) for a in commands.asked
        ]

    async def test_a_ps3_game_kept_as_a_folder_has_its_save_asked_about_what_its_launch_verdict_is(self):
        """D3: the resolver is asked about the recorded launch file; only the emulator gets the folder."""
        uow = FakeUnitOfWork()
        _seed(uow, file_path=self._EBOOT, rom_dir=self._FOLDER, system="ps3")
        active_core = FakeActiveCoreResolver(default_emulator=standalone_option("RPCS3 Directory (Standalone)"))
        core_info = FakeCoreInfoProvider()

        await _service(uow, core_info=core_info, active_core=active_core).prepare_game_start(1)

        assert self._saves_asked(uow, active_core) == core_info.launchability_calls


class TestAStartThatDoesNotComeAbout:
    async def test_a_game_tender_does_not_track_is_not_found(self):
        refused = await _refusal(_service(FakeUnitOfWork()))

        assert refused.reason == "not_found"

    async def test_a_game_with_no_shortcut_is_not_found(self):
        uow = FakeUnitOfWork()
        _seed(uow, app_id=None)

        assert (await _refusal(_service(uow))).reason == "not_found"

    async def test_a_game_that_is_not_downloaded_is_refused_and_nothing_is_asked(self):
        uow = FakeUnitOfWork()
        _seed(uow, installed=False)
        commands = _Commands()

        refused = await _refusal(_service(uow, commands=commands))

        assert refused.reason == "not_installed"
        assert commands.asked == []

    async def test_a_game_no_emulator_starts_is_refused_with_its_start(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()

        refused = await _refusal(_service(uow, handover=handover, active_core=FakeActiveCoreResolver()))

        assert refused.reason == "cannot_start"
        assert refused.details == {"start": {"state": "no_entry", "reason": None, "entry": None}}
        assert handover.handed == []

    async def test_a_game_with_no_system_to_ask_is_refused_as_one_no_emulator_starts(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        active_core = FakeActiveCoreResolver()
        active_core.resolved[1] = None

        refused = await _refusal(_service(uow, active_core=active_core))

        assert refused.reason == "cannot_start"
        assert refused.details == {"start": {"state": "no_entry", "reason": None, "entry": None}}

    async def test_an_entry_in_effect_that_is_not_installed_is_refused_with_its_start(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        option = EmulatorOption(label="PCSX2", kind=PROGRAM, core_so=None, emulator="PCSX2", not_installed=True)
        active_core = FakeActiveCoreResolver()
        active_core.resolved[1] = ResolvedEmulator(
            choice=EmulatorChoice(option=option, layer="game", vanished=None), options=[option]
        )
        commands = _Commands()

        refused = await _refusal(_service(uow, commands=commands, active_core=active_core))

        assert refused.reason == "cannot_start"
        assert refused.details == {"start": {"state": "cannot_start", "reason": NOT_INSTALLED, "entry": "PCSX2"}}
        assert commands.asked == []

    async def test_a_game_the_answering_source_starts_no_game_through_is_refused_and_nothing_is_asked(self):
        """EmuDeck answers where RetroDECK is absent, and Tender starts no game through it yet (#2221 D21)."""
        uow = FakeUnitOfWork()
        _seed(uow)
        option = libretro_option("mupen64plus_next_libretro", "Mupen64Plus-Next")
        active_core = FakeActiveCoreResolver()
        active_core.resolved[1] = ResolvedEmulator(
            choice=EmulatorChoice(option=option, layer="default", vanished=None),
            options=[option],
            source={"kind": "emudeck", "starts_games": False},
        )
        commands = _Commands()
        handover = _Handover()

        refused = await _refusal(_service(uow, commands=commands, handover=handover, active_core=active_core))

        assert refused.reason == "cannot_start"
        assert refused.details == {
            "start": {
                "state": "cannot_start",
                "reason": SOURCE_STARTS_NO_GAMES,
                "entry": "Mupen64Plus-Next",
                "source": "emudeck",
            }
        }
        assert commands.asked == []
        assert handover.handed == []

    async def test_a_game_retrodeck_answers_is_started(self):
        """The control: the source games start through hands its command over."""
        uow = FakeUnitOfWork()
        _seed(uow)
        option = libretro_option("mupen64plus_next_libretro", "Mupen64Plus-Next")
        active_core = FakeActiveCoreResolver()
        active_core.resolved[1] = ResolvedEmulator(
            choice=EmulatorChoice(option=option, layer="default", vanished=None),
            options=[option],
            source={"kind": "retrodeck", "starts_games": True},
        )
        handover = _Handover()

        await _service(uow, handover=handover, active_core=active_core).prepare_game_start(1)

        assert [handed[0] for handed in handover.handed] == [_APP_ID]

    async def test_no_complete_command_is_refused_with_the_resolvers_reason_and_nothing_is_handed_over(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()

        refused = await _refusal(_service(uow, commands=_Commands(StartRefused(ENVIRONMENT_UNREAD)), handover=handover))

        assert refused.reason == "cannot_start"
        assert refused.details == {
            "start": {"state": "cannot_start", "reason": ENVIRONMENT_UNREAD, "entry": "Mupen64Plus-Next"}
        }
        assert handover.handed == []

    async def test_without_a_runtime_directory_nothing_is_handed_over(self):
        uow = FakeUnitOfWork()
        _seed(uow)

        refused = await _refusal(_service(uow, no_handover=True))

        assert refused.reason == "start_unavailable"

    @pytest.mark.parametrize("error", [OSError("read-only file system"), ValueError("NUL in an argument")])
    async def test_a_hand_over_that_fails_is_refused_with_its_error(self, error):
        uow = FakeUnitOfWork()
        _seed(uow)

        refused = await _refusal(_service(uow, handover=_Handover(error)))

        assert refused.reason == "start_unavailable"
        assert str(error) in refused.message

    async def test_a_refused_start_takes_no_lease(self, monkeypatch):
        uow = FakeUnitOfWork()
        _seed(uow, installed=False)
        prune_conflicts = _make_prune_conflicts()
        seen = _record_operations_at_lease(prune_conflicts, monkeypatch)

        await _refusal(_service(uow, prune_conflicts=prune_conflicts))

        assert seen == []

    async def test_a_running_cleanup_refuses_the_start_and_nothing_is_handed_over(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()
        prune_conflicts = _make_prune_conflicts()
        prune_conflicts.register_run("held-run")

        with _refused_by_conflict_rule("prune_active"):
            await _service(uow, handover=handover, prune_conflicts=prune_conflicts).prepare_game_start(1)

        assert handover.handed == []
        assert prune_conflicts.conflicting_operations == 0


class TestAStartNoPanelPrepares:
    """The same start by its shortcut, for the launcher that asks itself (#2936)."""

    async def _handed(self, service: GameStartService, app_id: int = _APP_ID) -> list[PreparedStart]:
        handed: list[PreparedStart] = []

        async def hand_over(start: PreparedStart) -> None:
            handed.append(start)

        await service.prepare_shortcut_start(app_id, hand_over)
        return handed

    async def test_it_gets_the_command_the_panels_start_gets(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        handover = _Handover()
        service = _service(uow, handover=handover)
        await service.prepare_game_start(1)

        (start,) = await self._handed(service)

        assert handover.handed == [(start.app_id, start.folder, start.argv, start.create_folder)]

    async def test_a_cleanup_cannot_start_while_it_is_handed_over(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        conflicts = _make_prune_conflicts()
        during: list[int] = []

        async def hand_over(_start: PreparedStart) -> None:
            during.append(conflicts.conflicting_operations)

        await _service(uow, prune_conflicts=conflicts).prepare_shortcut_start(_APP_ID, hand_over)

        assert during == [1]

    async def test_it_knows_the_shortcuts_of_tenders_games(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        service = _service(uow)

        assert (await service.knows_shortcut(_APP_ID), await service.knows_shortcut(5)) == (True, False)

    async def test_it_takes_no_lease(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        conflicts = _make_prune_conflicts()

        await self._handed(_service(uow, prune_conflicts=conflicts))

        assert conflicts.conflicting_operations == 0

    async def test_a_shortcut_tender_has_no_game_for_is_not_found(self):
        service = _service(FakeUnitOfWork())

        with pytest.raises(Refused) as refused:
            await self._handed(service, 5)

        assert refused.value.reason == "not_found"

    async def test_a_game_that_is_not_downloaded_is_not_installed(self):
        uow = FakeUnitOfWork()
        _seed(uow, installed=False)
        service = _service(uow)

        with pytest.raises(Refused) as refused:
            await self._handed(service)

        assert refused.value.reason == "not_installed"

    async def test_during_a_cleanup_it_is_refused(self):
        uow = FakeUnitOfWork()
        _seed(uow)
        conflicts = _make_prune_conflicts()
        conflicts.register_run("a-cleanup")

        with _refused_by_conflict_rule("prune_active"):
            await self._handed(_service(uow, prune_conflicts=conflicts))
