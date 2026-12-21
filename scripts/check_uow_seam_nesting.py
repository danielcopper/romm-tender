#!/usr/bin/env python3
"""UoW-seam nesting ban — what may not be called while a Unit of Work is open.

A Unit of Work opens a SQLite transaction with ``BEGIN IMMEDIATE`` on its own
connection. That single fact carries two separate rules, and this check
enforces both from one AST walk because the matcher is identical — only the
seam list and the failure message differ.

**Rule 1 — a seam that opens its own UoW deadlocks.** The write lock is not
re-entrant. Calling a seam that opens its OWN UoW while a UoW is already open
on the same path blocks on the nested ``BEGIN IMMEDIATE`` until
``busy_timeout`` (~5s) elapses, then raises ``database is locked``.
``FakeUnitOfWork`` in the unit tests shares no real connection, so the deadlock
is invisible there — it only surfaces on a real device. The hazard has bitten
four sites across three issues (#1047, #1134 twice, and the migration site
fixed via #1155). The seams live in :data:`SEAM_METHODS`.

**Rule 2 — a seam that touches the disk holds the write lock across the I/O.**
``BEGIN IMMEDIATE`` takes the write lock at the top of the block, so **even a
read-only UoW is a writer**. The database runs in WAL, so readers are
unaffected; any other *writer* that arrives waits on the lock for up to
``busy_timeout=5000`` and fails with ``SQLITE_BUSY`` only if it is still held
then. A directory walk or a config parse held inside a UoW therefore stalls
those writers for as long as the I/O takes. GLOSSARY.md's Unit of Work entry and
ADR-0006 state the rule — a transaction wraps database reads and writes, never
file or server I/O — and until #1779 nothing detected a breach: six call sites
had drifted across it, because nothing at a call site reveals that an injected
seam touches the disk. The seams live in
:data:`IO_SEAM_METHODS`. Both the rule and this check come from reading the
code; nothing here rests on a measurement of how long any of those
transactions actually held the lock.

The established fix is the same for both: snapshot the rows a seam needs
*inside* one short UoW, close it, then call the seam *outside* any open UoW
(``services/cores.py``, ``services/disc.py``, ``services/game_start.py`` and
``services/downloads/service.py`` are the reference shape).
Re-read anything the write then depends on: the second transaction runs on its
own connection, so the snapshot may have gone stale.

This check walks ``backend/services/`` and fails when either family's method
is called lexically inside an open ``with <...>uow_factory() as uow:`` block.
The two seam lists and the bare-factory open (:data:`UOW_FACTORY_SUFFIX`, which
catches a nested open under rule 1) live at the top of the file, so registering
a future seam is a one-line addition.

What the matcher cannot see
---------------------------
It is lexical and conservative (a guardrail, not a prover), and these blind
spots apply to **both** families:

* It only sees calls nested inside a ``with`` block in the same function scope
  — a seam reached through a helper called from inside the UoW is not caught,
  and a nested ``def``/``lambda`` resets the scope (a helper *defined* inside a
  UoW but *called* elsewhere is not flagged).
* It matches on surface syntax: aliasing a seam to a local
  (``fn = resolver.active_core_for_rom; fn(rom_id)``) or holding the UoW
  factory under an attribute whose name does not end in ``uow_factory`` slips
  past the name match.
* It classifies a call by its own ``func``, so a seam **passed as a bound
  method** is invisible — ``run_in_executor(None, resolver.enumerate_discs,
  install)`` inside a UoW is an attribute, not a call, and is not flagged. That
  matters more than the shape suggests: ``run_in_executor`` is how
  ``services/disc.py`` and ``services/cores.py`` reach their ``_io`` bodies in
  the first place. ``scripts/check_read_only_module.py`` records the same shape
  for its own gate.
* Both seam lists are hand-maintained. A seam whose implementation *grows* a
  UoW open or a file read later is not detected until someone adds its name.

One blind spot is **shared by both families**. A seam injected as a
call-shaped Protocol (``__call__``, no method name of its own) has no method
name to match: the consumer writes ``self._candidate_probe(...)``, never the
seam's own name. Both families close it the cheap way where they close it:
every consumer in ``services/`` binds the seam to one attribute, and that
attribute name is what the list carries. Rule 1 closes it for one seam,
``InstalledSystemFn``, bound as ``_installed_system``; it leaves it open for
``has_adoption_candidate``, whose entry guards only call sites that name the
method — the owning service's own and any peer holding the object rather than
the bound method — while its one consumer binds it as ``_candidate_probe``,
which the list does not carry. Rule 2 closes it for every call-shaped seam it
lists. A leading underscore marks an attribute a service binds rather than a
method a Protocol names, and the lists carry two kinds of them. Rule 2's
call-shaped seams are eight today: ``_system_extensions``, ``_system_known``,
``_platform_firmware_resolver``, ``_firmware_resolver``, ``_resolve_path``,
``_renderer_above_ceiling``, ``_back_up_save`` and ``_folder_reach_refusal``.
Three of those eight are listed a second time under their implementation's own
method name, for a peer that holds the object rather than the bound method:
``LibraryService.renderer_above_ceiling`` beside ``_renderer_above_ceiling``,
``SaveBackup.back_up_save_file`` beside ``_back_up_save``, and
``TenderFolderService.reach_refusal`` beside ``_folder_reach_refusal``. The
second name is plainly not the attribute minus its underscore, which is the
point: a twin exists when the implementation has a method name a peer could
write, and it has to be read off the implementation rather than derived from
the attribute. The other five seams have no such twin.
That is a convention, not a guarantee — a
consumer binding one under a different attribute slips past, and it only works
while the attribute name means one thing.

The other kind is a service's own private wrapper around a RetroDECK folder
question — ``_rom_folder``, ``_resolve_target``, ``_platform_dir`` and
``_saves_root`` — listed for the reason ``save_answer`` is: it is what the
services call, so without it the rule would hold only where the question itself
is named. Rule 1's list carries three wrappers of that kind: ``_bound`` and
``_bounds`` around ``bounds``, and ``_installed_system`` around
``installed_system``, which is also the attribute ``InstalledSystemFn`` is bound
to. Nothing tells the two kinds apart but these two paragraphs.

Conversely, matching only *attribute* calls is what keeps the ``enumerate_discs``
entry safe: the pure ``domain.disc_selection.enumerate_discs`` does no I/O of
its own, and its one consumer imports it bare. Written dotted it *would* be
flagged — the safety is in the call site's bare import, not in the name.

Seams considered and left out
-----------------------------
One seam was weighed for :data:`IO_SEAM_METHODS` and kept out. This records that
decision; it is not a survey of what touches the disk, and the kept-out one is
not exempt from the rule — a UoW held across that listing is a breach, and the
reason is not that its I/O matters less:

* ``DirectoryFileListerFn`` — a directory listing, and its consumer binds it to
  ``self._list_files``. Its call-shaped siblings are *in* the list, matched by
  the attribute they are bound to, so the mechanism plainly reaches this shape;
  what stops this one is the name. ``_list_files`` says nothing about which seam
  it holds — any class might bind it to something unrelated — so an entry would
  key the gate on a coincidence, where ``_system_extensions`` and
  ``_system_known`` each mean one thing.

The escape hatch is a trailing comment on the seam-call line:

    self._active_core.active_core_for_rom(rom_id)  # pragma: no uow-check

**One pragma covers both families,** because it suppresses the *line*, not a
named rule — so a line naming more than one seam is silenced by the single
comment on it. A rule-named spelling would only ask the writer to restate what
the failure message already told them.

Exit 0 on no findings, exit 1 if any findings (one line per finding).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVICES_DIR = REPO_ROOT / "backend" / "services"

# --- Rule 1: seams that open their own Unit of Work ----------------------
# Method names whose implementation opens its OWN Unit of Work. Calling any
# of these while a UoW is already open on the same SQLite connection
# re-enters the non-reentrant ``BEGIN IMMEDIATE`` and deadlocks. Matched by
# method name regardless of the receiver attribute — the names are distinctive
# to their seam, so this can't be dodged by renaming the holding field. A new
# seam is a one-line addition here. The two marked ``via a …Fn`` reach their
# only cross-service consumer as an injected bound method, which this matcher
# does not see (module docstring); their entries hold for by-name call sites.
SEAM_METHODS: frozenset[str] = frozenset(
    {
        "active_core_for_rom",  # ActiveCoreResolver (services/active_core_resolver.py)
        "active_emulator_for_rom",  # ActiveCoreResolver (services/active_core_resolver.py)
        "has_adoption_candidate",  # RomAdoptionService — via an AdoptionCandidateProbeFn
        # PlatformSystems (services/platform_systems.py), which reads the kept
        # ids in a UoW of its own and then asks the resolver — the disk too.
        "platform_system",
        # InstallBoundReader (services/protocols/cross_service.py), which reads
        # the games' platform folders in a UoW of its own, and asks RetroDECK's
        # folders and whether each Tender folder can be reached — the disk too.
        # RomRemovalService calls it through its own wrappers, ``_bound`` and
        # ``_bounds``, so the rule has to see it there.
        "bounds",
        "_bound",
        "_bounds",
        "rom_system",  # PlatformSystems (services/platform_systems.py), as platform_system
        # PlatformSystems.installed_system, as platform_system for a game in the
        # library; the services that ask it bind it, or wrap it, as
        # ``_installed_system``.
        "installed_system",
        "_installed_system",
        # DiscResolver (services/protocols/cross_service.py), which walks the
        # ROM's install directory, then asks the game's system through
        # installed_system and reads ES-DE's accept-list for it.
        "enumerate_discs",
        "resolve_for_install",
    }
)

# --- Rule 2: seams that touch the filesystem -----------------------------
# Method names whose implementation reads the disk. None of them opens a UoW,
# so nothing deadlocks — the cost is duration: the UoW's BEGIN IMMEDIATE holds
# the write lock across the whole walk, and any other writer that arrives gives
# up at busy_timeout. Each entry names the Protocol it belongs to and the I/O it
# performs. What is deliberately NOT here, and why, is in the module docstring.
IO_SEAM_METHODS: frozenset[str] = frozenset(
    {
        # TenderFolderService.reach_refusal (services/tender_folder.py) — resolves
        # the folder and reads its drive and condition off the disk; GameStart
        # binds it as ``_folder_reach_refusal``.
        "reach_refusal",
        "_folder_reach_refusal",
        # CoreInfoProvider (services/protocols/paths.py) — the two catalogue
        # reads. Each is answered by the vendored emu-atlas resolver, which reads
        # ES-DE's own catalogue off the flatpak install: every call from the
        # panel opens it again, and only a run's one reading of the emulator
        # sources keeps a system's answer for the run, and the answer carries the
        # resolver's lookup of each entry's emulator on the machine.
        # No service calls get_active_core today; it stays listed while the
        # protocol offers it.
        "get_active_core",
        "get_emulator_options",
        # StartCommandReader (services/protocols/paths.py) — the resolver's
        # launch command for one game and one entry: the same catalogue read,
        # plus the files the command reads in and the distribution's own start.
        # StartHandover.hand_over, which writes the start's file, is unlisted:
        # its name is also ArtworkSlotHandover.hand_over, a domain verb called
        # inside a UoW, which this name-only match would flag.
        "start_command",
        # SaveLocationReader (services/protocols/paths.py) — asks the vendored
        # resolver where one ROM's save lives and what it consists of. Reads
        # ES-DE's catalogue for the entry, the emulator's own configuration for
        # the granularity, and the save root for the directory, on EVERY call:
        # this seam caches no answer at all, because a remembered granularity
        # would have Tender carry a shared card as one game's save. Each call is a
        # full read of the machine, and the first ask about a core also runs that
        # core's probe. It is a method on an object-shaped Protocol, so the
        # method name is what a consumer writes and there is no attribute to
        # list beside it.
        "resolve_save_answer",
        # SaveLocationReader's savestate question — the same catalogue entry,
        # asked where it keeps one game's savestates. The same live reading of
        # the machine as the save answer, taken twice per adoption rename.
        "resolve_savestate_location",
        # SaveLocationReader's detection question — whether an emulator source
        # answers that has been set up. Every call runs the resolver's
        # detection again and reads the answering installation's health, and a
        # RetroDECK that has not been set up answers no.
        "installation_detected",
        # RomInfoService.save_answer (services/saves/rom_info.py) — the saves
        # package's own wrapper around that seam, listed because it is what the
        # peers in services/saves/ actually call. Without this entry the rule
        # would be enforced only where the seam itself is named, and green
        # everywhere the wrapper reaches it from.
        "save_answer",
        # SteamConfigStore.read_shortcut_exes and .read_shortcut_launch_options
        # (services/protocols/transport.py) — each parses Steam's whole
        # shortcuts.vdf, to answer which shortcuts of ours still name a launcher
        # other than the bin root's and what a shortcut's launch options are in
        # the file. Object-shaped, so the method name is the whole entry — but
        # each has one consumer, which reaches it through run_in_executor as a
        # BOUND METHOD, the blind spot documented above, so these entries catch
        # nothing today and are here for the call site that writes one plainly.
        # The store's other I/O is unlisted and that is a gap rather than a
        # judgement: grid_dir() is called from services/artwork/ (seven sites),
        # services/steamgrid/ (service.py and _slots.py),
        # services/shortcut_removal.py and services/library/reporter.py,
        # set_steam_input_config() from services/settings.py,
        # services/shortcut_removal.py and services/library/reporter.py,
        # write_shortcut_icon() from services/steamgrid/service.py, and
        # ensure_grid_file() from services/shortcut_artwork.py.
        "read_shortcut_exes",
        "read_shortcut_launch_options",
        # SteamConfigStore.read_shortcut_icons — the same whole-file parse, for
        # every shortcut's icon, which the shortcut artwork job's worklist is
        # derived from. Its one call site names it plainly, so this entry is
        # enforced there.
        "read_shortcut_icons",
        # SteamConfigStore.grid_file_names — lists Steam's grid directory and
        # stats every entry that is a link, to answer which artwork slots a
        # shortcut already has.
        "grid_file_names",
        # SteamConfigStore.read_grid_file — reads one file of Steam's grid
        # directory whole, for the ARTWORK tab to hash a slot's image against
        # Tender's record. Its call site reaches it as a bound method, so the
        # entry is a statement of the rule rather than an enforcement of it.
        "read_grid_file",
        # SteamConfigStore.grid_file_stamps — stats the files filling the
        # ARTWORK tab's slots, so each thumbnail is loaded anew only when its
        # own file changed. Called plainly, so this entry is enforced.
        "grid_file_stamps",
        # FirmwarePlatformResolver (services/protocols/paths.py) — reads what
        # one system's emulators want, with content verification: it opens each
        # candidate in a declared folder and reads it the way the emulator does,
        # 59-173 ms per system on the reference machine at emu-atlas 0.22.
        # Another call-shaped seam, so the list carries the attribute every
        # consumer in services/ binds it to, as it does for the others. Its
        # whole-machine sibling FirmwareResolver is bound to
        # ``_firmware_resolver`` and is listed for the same reason.
        "_platform_firmware_resolver",
        "_firmware_resolver",
        # SystemSupportedExtensionsFn / SystemKnownFn
        # (services/protocols/paths.py) — two more questions to ES-DE's
        # catalogue, answered by the same resolver, and kept the same way, as
        # the CoreInfoProvider reads above. Both Protocols are call-shaped, and
        # there is no method name a service could write beside the attribute:
        # the implementations (AtlasCatalogueAdapter.get_supported_extensions /
        # .is_known_system) are on no Protocol a service holds. So the attribute is all there is,
        # and it is matchable because each of these means one thing in the tree.
        "_system_extensions",
        "_system_known",
        # MigrationFileStore.realpath (services/protocols/files.py) — one lstat
        # per component of a stored home marker, which is a directory that may
        # sit on the SD card the marker is pending a migration away from.
        "realpath",
        # ResolvedPathFn (services/protocols/infra.py) — the same resolution for
        # a service holding no file store. Both sides of a comparison go through
        # it, so a call site's cost scales with the rows it checks, not with the
        # values it checks them against. Call-shaped, so what the list carries is
        # the attribute its consumers bind it to, as for its siblings above.
        "_resolve_path",
        # RetroDeckFolders (services/protocols/paths.py) — every call takes a
        # fresh reading of the emulator sources, asks the resolver, which reads
        # RetroDECK's settings file and ES-DE's, and resolves the answer with
        # realpath.
        "copy_folder",
        "rom_root",
        "bios_folder",
        "saves_root",
        "move_roots",
        "rom_folders",
        # The services' own wrappers around those questions, listed because they
        # are what the services call, as ``save_answer`` is for the save seam:
        # without them the rule would hold only where the question itself is
        # named. RomAdoptionService asks a system's folder (``_rom_folder``),
        # the adoption its target (``_resolve_target``), the candidate search its
        # platform folder (``_platform_dir``), and the cleanup's save step the
        # saves root (``_saves_root``).
        "_rom_folder",
        # InstallBoundReader (services/protocols/cross_service.py) — whether the
        # Tender folder an install lies under can be reached: a realpath of it
        # and of the settings' folder, a mount check, and the folder's existence
        # and write access. ``bounds`` asks that too, and is under rule 1.
        "refusal",
        "_resolve_target",
        "_platform_dir",
        "_saves_root",
        # RecoveryBundleInventoryReader (services/protocols/files.py) — lists the
        # recovery root and measures every bundle under it, one descriptor walk
        # per bundle. Object-shaped, so the method name is the whole entry.
        # **Listing it changes nothing at its only call site**: the service
        # reaches it through run_in_executor as a bound method, the blind spot
        # documented above, so the entry states the rule rather than enforcing
        # it — and is here for the call site that writes it plainly.
        "bundle_inventory",
        # RendererAboveCeilingProvider (services/protocols/cross_service.py) —
        # the shortcut artwork job's reading of Steam's renderer memory before each
        # batch, through the sync's SessionBudgetMonitor: a /proc read, and at or
        # above GC_SKIP_BELOW_KB a garbage collection over Steam's debugger
        # (bounded at about 5 s) and a second read. Call-shaped, so the list carries the attribute the
        # job binds it to, and beside it LibraryService.renderer_above_ceiling,
        # the method a peer holding the library service would write.
        "_renderer_above_ceiling",
        "renderer_above_ceiling",
        # SaveBackup (services/saves/save_backup.py) — moves a save file into the
        # ``.romm-backup`` folder beside it: a creation and a listing of that
        # folder, a rename, and for the ordinary backup the removal of the
        # copies past its retention. Its consumers in services/saves/ hold the
        # object, so the method names are what they write; the adoption renamer
        # holds the ordinary backup as a call-shaped SaveBackupFn bound to
        # ``_back_up_save``, listed beside it. ``prepare_save_backup_folder``
        # makes that folder ready without moving anything: a creation and a
        # listing of that folder.
        "back_up_save_file",
        "back_up_claimed_save_file",
        "_back_up_save",
        "prepare_save_backup_folder",
        # SaveTransfer (services/saves/save_transfer.py) — every step moves a save
        # file between this device and RomM or measures one: a download or an
        # upload with RomM, a server copy fetched into a temporary file, the
        # local file hashed for the baseline, and an adopt's acknowledgement to
        # RomM. Object-shaped, so the method names are the whole entry.
        "fetch_server_copy",
        "hash_server_copy",
        "download_save_file",
        "upload_save_file",
        "acknowledge_server_head",
        "adopt_server_head",
        "record_server_head",
    }
)

# A Unit of Work is opened by *calling* a factory whose final name segment
# ends with this suffix — ``self._uow_factory()``, ``config.uow_factory()``,
# a bare ``uow_factory()``. Used both to recognise the enclosing ``with``
# block AND to catch a nested factory open inside one.
UOW_FACTORY_SUFFIX = "uow_factory"

ESCAPE_HATCH = "pragma: no uow-check"

# The two remedies are one sentence apart, but the hazard behind them is not:
# rule 1 hangs this operation, rule 2 holds every other writer up. A reader who
# hits either message has to be able to tell which rule they broke.
_DEADLOCK_REMEDY = (
    "snapshot inside the UoW, close it, "
    "then resolve outside (the nested BEGIN IMMEDIATE deadlocks → 'database is locked')"
)
_WRITE_LOCK_REMEDY = (
    "snapshot inside the UoW, close it, "
    "then do the I/O outside (BEGIN IMMEDIATE holds the write lock even for a "
    "read-only UoW, so every other writer in the backend waits for as long as the I/O "
    "takes, up to busy_timeout)"
)


def _final_name(func: ast.expr) -> str | None:
    """Return the final identifier of a call target, or None.

    ``self._uow_factory`` -> ``_uow_factory``; ``config.uow_factory`` ->
    ``uow_factory``; ``uow_factory`` -> ``uow_factory``; a subscript/other
    expression -> None.
    """
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_uow_opener(node: ast.expr) -> bool:
    """Return True when *node* is a call that opens a Unit of Work."""
    if not isinstance(node, ast.Call):
        return False
    name = _final_name(node.func)
    return name is not None and name.endswith(UOW_FACTORY_SUFFIX)


def _classify(node: ast.Call) -> tuple[str, str] | None:
    """Return ``(detail, remedy)`` for a hazardous call, or None.

    Only attribute calls are considered for the two seam families. A
    module-level function sharing a seam's name
    (``domain.disc_selection.enumerate_discs``) is therefore missed while its
    call site imports it bare, which is how the one in the tree is written; a
    dotted call to the same function would be flagged.
    """
    func = node.func
    if isinstance(func, ast.Attribute):
        if func.attr in SEAM_METHODS:
            return f"UoW-opening seam '.{func.attr}(...)'", _DEADLOCK_REMEDY
        if func.attr in IO_SEAM_METHODS:
            return f"file-I/O seam '.{func.attr}(...)'", _WRITE_LOCK_REMEDY
    if _is_uow_opener(node):
        return f"nested UoW open '{_final_name(func)}(...)'", _DEADLOCK_REMEDY
    return None


def _finding_for_call(node: ast.Call, source_lines: list[str], rel: str) -> str | None:
    """Classify one call reached while a UoW is open. None = not a hazard."""
    classified = _classify(node)
    if classified is None:
        return None
    detail, remedy = classified

    line_idx = node.lineno - 1
    if 0 <= line_idx < len(source_lines) and ESCAPE_HATCH in source_lines[line_idx]:
        return None

    return f"{rel}:{node.lineno}:{node.col_offset} {detail} called while a UoW is open — {remedy}"


def _scan(node: ast.AST, in_uow: bool, source_lines: list[str], rel: str, findings: list[str]) -> None:
    """Walk *node*, flagging seam calls reached while *in_uow* is True.

    ``in_uow`` tracks whether the current position is lexically inside an open
    ``with <...>uow_factory()`` block within the same function scope. A nested
    ``def``/``lambda`` starts a fresh scope (``in_uow`` resets to False).
    """
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        # A nested def/lambda is a new scope: its body does not execute inside
        # the enclosing UoW even when lexically nested. Reset so a helper
        # *defined* inside a UoW is not mistaken for a call inside it.
        for child in ast.iter_child_nodes(node):
            _scan(child, False, source_lines, rel, findings)
        return

    if isinstance(node, (ast.With, ast.AsyncWith)):
        opens_uow = False
        for item in node.items:
            # The context expression is evaluated in the enclosing scope, so a
            # factory open here that is itself nested inside another UoW counts.
            _scan(item.context_expr, in_uow, source_lines, rel, findings)
            if _is_uow_opener(item.context_expr):
                opens_uow = True
        body_in_uow = in_uow or opens_uow
        for stmt in node.body:
            _scan(stmt, body_in_uow, source_lines, rel, findings)
        return

    if isinstance(node, ast.Call):
        if in_uow:
            finding = _finding_for_call(node, source_lines, rel)
            if finding is not None:
                findings.append(finding)
        for child in ast.iter_child_nodes(node):
            _scan(child, in_uow, source_lines, rel, findings)
        return

    for child in ast.iter_child_nodes(node):
        _scan(child, in_uow, source_lines, rel, findings)


def scan_source(source: str, filename: str = "<source>") -> list[str]:
    """Return every in-UoW seam finding in one module's *source* text."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []
    source_lines = source.splitlines()
    findings: list[str] = []
    for node in tree.body:
        _scan(node, False, source_lines, filename, findings)
    return findings


def find_violations(services_dir: Path = SERVICES_DIR) -> list[str]:
    """Walk *services_dir* and return every in-UoW seam finding."""
    findings: list[str] = []
    if not services_dir.is_dir():
        return findings
    for path in sorted(services_dir.rglob("*.py")):
        try:
            source = path.read_text(encoding="utf-8")
        except OSError:
            continue
        rel = str(path.relative_to(REPO_ROOT))
        findings.extend(scan_source(source, rel))
    return findings


def main(argv: list[str]) -> int:
    if any(a in {"-h", "--help"} for a in argv):
        print(__doc__)
        return 0
    findings = find_violations(SERVICES_DIR)
    if findings:
        for line in findings:
            print(line)
        # Only summarise the rules that actually fired, so the closing advice
        # matches the findings above it.
        if any(_DEADLOCK_REMEDY in line for line in findings):
            print()
            print(
                "ERROR: a UoW-opening seam (ActiveCoreResolver / "
                "PlatformSystems / DiscResolver / uow_factory) must not be called while a UoW is open on the same path "
                "(docs/architecture/invariants/code-structure.md). Snapshot inside the UoW, close it, then "
                "resolve outside."
            )
        if any(_WRITE_LOCK_REMEDY in line for line in findings):
            print()
            print(
                "ERROR: a file-I/O seam (CoreInfoProvider / SaveLocationReader) "
                "must not be called while a UoW is open — a Unit of Work wraps database "
                "reads and writes only, never file or server I/O (docs/architecture/invariants/"
                "code-structure.md, GLOSSARY.md → Unit of Work, ADR-0006). Snapshot inside the UoW, "
                "close it, then do the I/O outside."
            )
        return 1
    print(f"OK: no nested UoW-seam calls in {SERVICES_DIR.relative_to(REPO_ROOT)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
