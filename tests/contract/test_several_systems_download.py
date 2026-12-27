"""Contract tests for the system a download lands in where several of RetroDECK's systems remain (#2225 D8).

The platform is asked of the real resolver over a seeded systems file, so which
systems remain is its answer and not the test's. The systems and their platform
tags are RetroDECK 0.10.10b's, and for ``c64``, ``dos`` and ``z-machine`` those
of the component manifests on its 0.11.0 branch; ``smspower`` is made up.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._harness import drain_background_tasks
from ._seed import seed_es_systems, seed_rom

_ROM_ID = 41
_FILE = "Game (USA).bin"
_CONTENT = b"game"

_MASTER_SYSTEM = {"mark3": "mastersystem", "mastersystem": "mastersystem"}
_MEGA_DRIVE = {"genesis": "genesis", "megadrive": "megadrive", "megadrivejp": "megadrive"}
# What a folder name the resolver does not know leaves: RomM's slug alone.
_UNKNOWN_FOLDER = "my-own-folder"


def _system(name: str, tags: str, core: str) -> str:
    return (
        "  <system>\n"
        f"    <name>{name}</name>\n"
        f"    <path>%ROMPATH%/{name}</path>\n"
        "    <extension>.bin</extension>\n"
        f'    <command label="{core}">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/{core}_libretro.so %ROM%</command>\n'
        f"    <platform>{tags}</platform>\n"
        "  </system>\n"
    )


def _seed(harness, slug: str, folder: str, systems: dict[str, str]) -> None:
    """RetroDECK declaring *systems* (name to platform tags), each with an emulator of its own, and one game on RomM."""
    entries = "".join(_system(name, tags, f"core{i}") for i, (name, tags) in enumerate(systems.items()))
    seed_es_systems(harness, f"<systemList>\n{entries}</systemList>\n")
    harness.platform_systems.real = harness.real_platform_systems
    harness.romm.platforms = [{"id": 1, "slug": slug, "fs_slug": folder, "name": "The Platform", "rom_count": 1}]
    harness.romm.roms[_ROM_ID] = {
        "id": _ROM_ID,
        "name": "Game",
        "fs_name": _FILE,
        "fs_size_bytes": len(_CONTENT),
        "platform_slug": slug,
        "platform_fs_slug": folder,
        "platform_name": "The Platform",
    }
    harness.romm.download_payloads[f"rom:{_ROM_ID}:{_FILE}"] = _CONTENT
    seed_rom(harness, _ROM_ID, platform_slug=slug, platform_folder=folder)


def _install(harness):
    with harness.uow_factory() as uow:
        return uow.rom_installs.get(_ROM_ID)


def _files(harness) -> list[str]:
    root = Path(harness.roms_root)
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


@pytest.mark.parametrize(
    ("slug", "folder", "systems", "used"),
    [
        ("amiga", "amiga", {"amiga": "amiga", "amiga1200": "amiga", "amiga600": "amiga"}, "amiga"),
        ("amiga-cd32", "amiga-cd32", {"amigacd32": "amigacd32", "cdtv": "cdtv"}, "amigacd32"),
        ("atari8bit", "atari8bit", {"atari800": "atari800", "atarixe": "atarixe"}, "atari800"),
        ("msx", "msx", {"msx": "msx", "msx1": "msx"}, "msx"),
        ("segacd", "segacd", {"megacd": "segacd", "megacdjp": "segacd", "segacd": "segacd"}, "segacd"),
        ("sms", "sms", _MASTER_SYSTEM, "mastersystem"),
        ("tg16", "tg16", {"pcengine": "pcengine", "tg16": "pcengine"}, "tg16"),
        ("turbografx-cd", "turbografx-cd", {"pcenginecd": "pcenginecd", "tg-cd": "pcenginecd"}, "tg-cd"),
        ("wii", "wii", {"primehack": "wii", "wii": "wii"}, "wii"),
        ("daphne", "daphne", {"daphne": "daphne, arcade", "laserdisc": "daphne, arcade"}, "daphne"),
        ("primehack", "primehack", {"primehack": "wii", "wii": "wii"}, "primehack"),
        ("pc", "pc", {"dos": "dos", "pc": "pc"}, "dos"),
        ("arcade", _UNKNOWN_FOLDER, {"arcade": "arcade", "fbneo": "arcade", "mame": "arcade"}, "arcade"),
        ("gbc", _UNKNOWN_FOLDER, {"gbc": "gbc", "sgb": "sgb"}, "gbc"),
        ("genesis", _UNKNOWN_FOLDER, _MEGA_DRIVE, "genesis"),
        ("genesis", "megadrive", _MEGA_DRIVE, "genesis"),
        ("c64", "c64", {"c64": "c64", "if": "zmachine, if, pc, pcwindows, dos, c64"}, "c64"),
        ("dos", "dos", {"dos": "dos", "portmaster": "pc, pcwindows, dos"}, "dos"),
    ],
    ids=lambda value: value if isinstance(value, str) else "of",
)
async def test_a_download_lands_in_the_system_0_33_1_used(harness, slug, folder, systems, used):
    _seed(harness, slug, folder, systems)

    page = await harness.endpoints.get_system_core_info(slug, folder)
    started = await harness.endpoints.start_download(_ROM_ID)
    await drain_background_tasks()

    assert page["platform_system"]["state"] == "several"
    assert sorted(page["platform_system"]["systems"]) == sorted(systems)
    assert page["platform_system"]["landing_system"] == used
    assert started["success"] is True
    assert _files(harness) == [f"{used}/{_FILE}"]
    assert _install(harness).system == used


@pytest.mark.parametrize(
    ("slug", "systems"),
    [
        ("sms", {"mark3": "mastersystem", "smspower": "mastersystem"}),
        (
            "z-machine",
            {
                "if": "zmachine, if, pc, pcwindows, dos, c64",
                "muds": "pc, pcwindows, dos, zmachine, c64, amiga",
                "zmachine": "zmachine",
            },
        ),
    ],
    ids=["its 0.33.1 system is not among them", "0.33.1 used a name no system has"],
)
async def test_a_platform_without_a_0_33_1_system_among_them_stays_refused_with_the_reason(harness, slug, systems):
    _seed(harness, slug, slug, systems)

    page = await harness.endpoints.get_system_core_info(slug, slug)
    started = await harness.endpoints.start_download(_ROM_ID)
    await drain_background_tasks()

    assert page["platform_system"]["state"] == "several"
    assert page["platform_system"]["landing_system"] is None
    assert started["success"] is False
    assert started["reason"] == "platform_systems_several"
    assert sorted(started["systems"]) == sorted(systems)
    assert _files(harness) == []
    assert _install(harness) is None


async def test_the_emulator_list_is_asked_with_the_pairs_and_not_with_the_download_s_system(harness):
    """The two systems list different emulators, so the pairs give no list where the one system would give its own."""
    _seed(harness, "sms", "sms", _MASTER_SYSTEM)

    page = await harness.endpoints.get_system_core_info("sms", "sms")
    game = await harness.endpoints.get_platform_core_info(_ROM_ID)

    for answer in (page, game):
        assert answer["emulator_data_available"] is False
        assert answer["emulator_data_reason"] == "platform_systems_several"
        assert answer["start"] == {"state": "no_entry", "reason": None, "entry": None}
        assert answer["emulators"] == []


async def test_a_copy_where_the_download_lands_is_found_by_the_page_and_the_press_and_adopted_there(harness):
    _seed(harness, "sms", "sms", _MASTER_SYSTEM)
    folder = Path(harness.roms_root) / "mastersystem"
    folder.mkdir(parents=True)
    # The row's own fs_name is the page's; the server's is the press's.
    copy = folder / "rom-41 (Europe).bin"
    copy.write_bytes(_CONTENT)
    harness.romm.roms[_ROM_ID]["fs_name"] = "rom-41 (USA).bin"

    page = await harness.endpoints.get_cached_game_detail(_ROM_ID)
    pressed = await harness.endpoints.start_download(_ROM_ID)
    adopted = await harness.endpoints.adopt_existing_rom(_ROM_ID, str(copy), None)

    assert page["adoption_candidate_present"] is True
    assert pressed["reason"] == "adoption_candidates"
    assert [candidate["path"] for candidate in pressed["candidates"]] == [str(copy)]
    assert adopted["success"] is True
    assert _install(harness).system == "mastersystem"


async def test_the_page_sees_what_occupies_the_download_s_own_path(harness):
    _seed(harness, "sms", "sms", _MASTER_SYSTEM)
    folder = Path(harness.roms_root) / "mastersystem"
    folder.mkdir(parents=True)
    (folder / f"rom-{_ROM_ID}").write_bytes(_CONTENT)

    page = await harness.endpoints.get_cached_game_detail(_ROM_ID)

    assert page["target_path_occupied"] is True
