# Invariants: The host and loading the panel

Which bundles are loaded beside Decky Loader, the globals installer, the crash watchdog and the reload limit, whether a
listed app runs, and the focus watcher in Desktop Mode. How an entry reads and binds, and the other areas:
[the register's index](index.md).

- **Neither `dist/globals.js` nor the standalone panel is ever evaluated into Steam where Decky Loader is serving, and
  what decides that is read from the MACHINE rather than from the window** — test + prompt-only —
  `tests/host/inject/test_bundles.py` pins the choices, and `tests/host/inject/test_injector.py::TestBesideDeckyLoader`
  pins it end to end over a real socket with something answering on the loader's port. Both files carry a second copy of
  `@decky/ui` or of its module system. On Steam's webpack client, importing one under a Decky that was already rendering
  took the Big Picture window down; what it does on the ES module client has not been measured, and the rule does not
  wait for that. **The rule spans three modules and nothing joins them.** `host/inject/machine.py` asks whether Decky
  Loader's server answers, `host/inject/bundles.py` turns that into a file list, and `host/inject/injector.py` evaluates
  it. Prompt-only: the file list comes only from `host/inject/bundles.py` over `host/inject/machine.py`'s answer, never
  from another caller or a window probe. A fourth caller building its own file list, or one reading the window instead,
  goes green: at the moment the question has to be answered every Decky marker on the window — `DFL`,
  `DeckyPluginLoader`, `DeckyBackend`, `deckyAuthToken`, `deckyHasLoaded` — is still `undefined`, so a window probe
  answers "no Decky" on a machine that has one. Prompt-only too: the gap between "the loader's server answers" and
  "Decky is rendering" is deliberately left on the safe side. Detail: `docs/architecture/loading-the-panel.md`
- **Beside a Decky Loader that ships `@decky/ui` 4 nothing is loaded and the load-failure card says so; a Decky whose
  age is not known is waited for, never called too old** — test — `tests/host/inject/test_machine.py` pins the reading
  (`TestAskingHowOldDeckyIs`: too old only with the old build's mark and without the new one's, unknown with its reason
  for an answer that is slow, broken off or a redirect),
  `tests/host/inject/test_injector.py::TestBesideADeckyLoaderThatIsTooOld` that nothing is imported, that the context is
  told once, that the crash watchdog counts nothing, and that a newer Decky that is only slow and one of unknown age are
  waited for. A refusal leaves nothing but its card, so a later backend loads over it without a reload
  (`::TestAPanelAnEarlierBackendLeftBehind`). The marks were read off the published builds, and nothing here notices a
  later Decky that spells neither: it reads as unknown, and the wait for `DFL.moduleScopes` is what keeps the panel off
  a package it cannot use
- **While the page reads Steam's modules, a scope the backend cannot read costs that scope alone, every module the page
  asked for and got no scope of is logged and told to the panel, one that could not be imported is logged alone, and
  nothing of the reading outlives the injection** — test — `tests/host/inject/test_module_scopes.py`, against a node
  process with its inspector open for what V8 answers, and against the fake debugger for the refusals: a refused,
  unanswered or absent scope is answered as none, at most ten functions are tried for a module, the page gives up on its
  own after its budget where the backend falls silent, what it no longer waited for counts as unread, the desk is taken
  off the window and the object group released. Unseen: what Steam's own modules answer, a module that exports no
  function, which is never asked for, and a scope read from a function another module declared — an exported name that
  is an import puts the other module's variables under this one's file
- **Where the globals bundle is loaded, its installer is CALLED between the import that defines it and the panel import,
  and the panel is not imported unless the report says every global it names is installed** — test + prompt-only —
  `tests/host/inject/test_bootstrap.py::TestItRunsUnderNode` runs the bootstrap under node against a stub page, with the
  bundles as `data:` modules that record having run and that leave the installer on the window where the real one does,
  and pins the order, the refusal and each refusal's sentence; `test_bundles.py` pins that the globals bundle comes
  first; `TestTheInstallersName` holds the property's spelling in Python to `frontend/src/boot/steamGlobals.ts`. The
  rule spans three modules in two languages: `host/inject/bundles.py` says WHICH file installs (`globals_at`),
  `host/inject/bootstrap.py` turns that into import, call, import and into the gate, and `steamGlobals.ts` leaves the
  installer under the shared name and decides the report's keys. **What nothing checks is the seam the node tier
  stubs**: the stub report is written from the TypeScript interface rather than derived from it, so a `GlobalsReport`
  that renamed the `installed` field passes every test named here and fails on a device the same silent way — the
  bootstrap reads no keys, refuses, and leaves no panel, a card, and a green suite. Renaming the keys INSIDE `installed`
  costs nothing, because the gate is generic over whatever the report names. Prompt-only: the stub report's keys
  (`installed`, `notImported`) agree with `GlobalsReport` in `frontend/src/boot/steamGlobals.ts`
- **A load whose answer was lost is said, and its outcome is asked for once on the next attachment** — test —
  `tests/host/inject/test_injector.py::TestALoadNothingWasHeardBackFrom` pins the warning for a lost connection and for
  the time limit, the report by the next attachment of the same backend, the one question an outcome that never comes
  gets, that a card's button is heard on the new connection, one that comes late included, and that the load's crash
  record is closed; `test_bootstrap.py` pins under node that the marker holds the outcome. Without it a load that failed
  while the connection was gone left a card nobody listened to and a log that ended in the middle
- **An injection that could not be observed is never counted as a crash, and this process answers for its own record
  before it reads one** — test + prompt-only — `tests/host/inject/test_watchdog.py` pins the state machine in every
  direction and which of the three answers settles an armed record;
  `tests/host/inject/test_injector.py::TestDidTheInterfaceSurviveIt` pins every way a record is answered for over the
  real loop — the survival, the collapse that leaves it open, and each way an attempt is closed without being counted.
  Count those by their call: a test in that class that ends with the record `open: false` and `failures: 0` is one of
  them. One more way lives in its own class, `::TestWhatThisBackendDoesToSteamIsNeverACrash`, because it is reached only
  through replacing a panel an earlier backend left behind. That test drives the reload; the fallback's SIGTERM to
  `steamwebhelper` bumps the same counter and has no test of its own, because every path to it passes the reload's bump
  first. The crash cannot be counted inside a session — it leaves `SharedJSContext` alive with our marker on it, so the
  injector sees "already injected" and never tries again — so what is counted is a record left open at the NEXT attempt,
  and two in a row stop the injection. **Three things have to hold together and nothing checks that they do.** `judge`
  writes its resolution back before it answers, or one open record counts once per attempt for ever. **The ORDER is the
  second**: an injection answers for the record this process already holds before `judge` reads one, because a
  JS-context rebuild inside the alive window starts the next injection while the last record is still open and
  unanswered — ordinary during start-up settle, and what a Steam restart produces — and read the other way round it is a
  crash that never happened, twice over on a machine where nothing was wrong. A real crash is unaffected: the check that
  saw it marks its reading taken (`stays_open`) and the record stays open for the next `judge` to find. The third is
  that the alive check closes the record without counting whenever nothing was established — the debugger stopped
  answering, the backend is shutting down, nothing but the renderer was open when the panel was loaded, a second
  injection began before the check that answers for the first could run, or this process took the interface down itself
  after the panel was loaded (the reload that replaces a stranded panel, or its fallback's SIGTERM to `steamwebhelper`,
  each counted in `PanelInjector` before it happens and compared by the check against the count at arming) — because the
  signature is specific (every other page target goes at once while the debugger keeps answering), and a run in which
  that could not be observed says nothing. A close that counted any of those would stop the panel loading over a user
  closing Steam, and the failure is silent in both directions: too lenient and a crash loop is never stopped, too strict
  and the panel disappears with only a log line to say why. The way back is not inside Steam (the interface is what is
  gone): the fingerprint — Tender's version, the bundle bytes, Steam's client build — drops the count on its own, and
  `TENDER_INJECT=force` is the switch the refusal line names
- **This machine takes Steam's interface down to replace a stranded panel at most twice in ten minutes, across backend
  starts; a reload Steam does not refuse and the fallback's SIGTERM both count** — test + prompt-only —
  `tests/host/inject/test_reload_limit.py` pins the record (under the limit, at it, the window passing, a clock set
  back, a record it cannot read or write, an entry no float can hold), and
  `tests/host/inject/test_injector.py::TestAcrossBackendStarts` pins it over the real loop from a record written before
  the backend starts: a reload under the limit, nothing at it and nothing recorded for the refusal, the fallback refused
  because the reload before it counted, a reload Steam refused left uncounted and one that got no answer counted, and
  takedowns the window has passed forgotten. Why the record outlives the process, why two, and why one it cannot read or
  write blocks nothing:
  [a panel an earlier backend left behind](../loading-the-panel.md#a-panel-an-earlier-backend-left-behind). **The join
  is prompt-only**: `recovery.py` goes through `_may_take_the_interface_down` in front of both takedowns it performs and
  calls `ReloadLimit.record` once each is under way — the SIGTERM before it is sent, the reload once Steam has not
  refused it — and nothing checks that a third takedown does the same; it would pass every test above and reload in a
  loop again
- **Whether a listed app runs is read only through `frontend/src/utils/runningApps.ts` (panel) or
  `RUNNING_APPS_EXPRESSION` (`backend/host/inject/recovery.py`), by display status** — test + prompt-only

  Running alone makes a game run, Launching or Running one that runs or is starting, Launching, Running and Terminating
  hold a restart, a wait or a game's saves (the backend's reading, matched to a ROM by each entry's `appid` in
  `services/running_games.py`); an unreadable status counts as running or holding

  Being listed in `SteamUIStore.RunningApps` is not being running: Steam's own Play lists a game it is only starting,
  before the start is reported, and Steam keeps a game listed after its exit while it still knows a window for it — read
  without the status, the first skipped the pre-launch sync and the second held the stranded panel's reload and every
  update until Steam was restarted ([Is the game running](../save-file-sync-architecture.md#is-the-game-running)). The
  panel reads the list three ways: `readRunningApps` for whether a game runs (Running alone, for `readGameRunning`),
  `readRunningOrStartingApps` for whether one runs or is starting (Launching or Running, for the stranded card and
  reload adoption, because a game Steam has reported started can still read Launching), and `isAnyAppHolding` for the
  session-budget banner's restart, which closes a game on its way in or out as well. The backend's expression is the
  third reading, `isAnyAppHolding`'s, and both waits — the reload and an update's install — read it. An unreadable
  status counts as running or holding on both sides, because a field Steam renamed hits every entry at once, and read as
  "not running" it would gate a link on a running game, let a restart close one, and lose every running session at a
  JS-context rebuild. `tests/host/inject/test_recovery.py::TestTheStatusHomesAgree` reads `runningApps.ts` and holds its
  `DISPLAY_STATUSES_THAT_HOLD` equal to the backend's; `TestWhichEntriesHold` runs the expression under node over
  Launching, Running, ReadyToLaunch and Terminating and four unreadable shapes; `frontend/src/utils/runningApps.test.ts`
  pins the three panel readings. **Prompt-only**: no module reads `SteamUIStore.RunningApps` but these two — a third
  reader would pass every test above with its own rule — and the stranded card's sentence follows what the backend waits
  on: it names an app whose status could not be read whatever stop Tender saw for it, because the backend's reload has
  no stop rule; the card's tests pin that, and nothing joins them to the backend's expression. The expression's entries
  also name their `appid`, and `RunningGames.running_rom_ids` (`services/running_games.py`) matches them to the ROMs
  whose shortcut `roms.shortcut_app_id` records, so the save sync counts a game as running as the backend's waits hold:
  Launching, Running or Terminating, or a status that could not be read. Where no reading can be taken it answers
  `None`, never the empty set a reading that lists none of Tender's games answers, and each reader decides what that
  means for it: the save paths read it as nothing running, the removed-game cleanup leaves a group with a shortcut as it
  leaves a running game's, and the library sync's convergence leaves every group with several shortcuts to a later run
  ([#2776](https://github.com/danielcopper/romm-tender/issues/2776) D5). `TestEachEntryNamesItsApp` runs the expression
  under node for the id and pins the reading's parse; `tests/services/test_running_games.py` pins the match, and no
  reading — no debugger, a reader that raised or timed out, a failed read of the ROMs — apart from a reading of none of
  Tender's games; `tests/services/saves/test_running_game.py::TestWithoutAReadingTheSavePathsGoOnAsToday`,
  `tests/services/prune/test_planning.py::TestARunningGameIsLeftOut`,
  `tests/services/prune/test_service.py::test_a_removed_game_is_left_as_it_is_and_offered_again_without_a_reading` and
  `tests/services/library/test_sync_orchestrator.py::TestAGameWithSeveralShortcutsConverges` pin each reader's answer to
  no reading. **Prompt-only**: a new reader of `RunningRomIdsFn` decides what `None` means for it; the type checker only
  makes it handle `None`
- **The focus watcher sends `steam://forceinputappid` only while Steam runs the 64-bit client outside gamescope** —
  test + prompt-only

  And pins only a window Steam cannot attribute itself — one under a `reaper SteamLaunch AppId=<id>` that carries no
  `STEAM_GAME` — with its id, on every focus change onto it, an unchanged one included; focus leaving a standing pin
  gets once the id Steam's own choice would be and right after it `0`, and so does the first answer in a Steam run for a
  window not to pin, once per run; otherwise, with no pin standing, it sends nothing; `0` at stop goes out once, through
  the host's step before it detaches from Steam's debugger, and only where a pin stands and its Steam still runs;
  switched off (`TENDER_FOCUS_WATCHER=off`, or `TENDER_INJECT=off`) it opens nothing and sends nothing; and no module
  but `domain/controller_focus.py` spells the URL

  `tests/domain/test_controller_focus.py` (`TestWhenTheWatcherApplies`, `TestWhichWindowIsPinned`,
  `TestWhatSteamWouldChooseItself`, `TestWhatAFocusChangeSends`, `TestTheSwitch`, `TestOnlyTheRulesSpellTheUrl`),
  `tests/services/test_controller_focus.py` (`TestWhereSteamAttributesWindowsItself`, `TestWatching`,
  `TestSteamRestarts`, `TestReleasingThePin`, `TestSwitchedOff`),
  `tests/host/test_runtime.py::TestTheStepBeforeTheDetach` for the order at stop, `tests/test_build_backend.py`
  (`TestWhetherTheFocusWatcherRuns`, `TestTheFocusWatcher::test_the_step_before_the_detach_releases_its_pin`),
  `tests/adapters/test_running_steam.py` (`TestGamingMode`, `TestTheDisplayItWasStartedFrom`) for what the 64-bit client
  and Gaming Mode are read from, and the X tier, `tests/adapters/test_x11_focus.py::TestAgainstARealServer`, for what a
  focused window is read as. Unseen by them: what Steam does with a URL (device only), a URL built at run time or named
  only in a comment or docstring, and the X tier wherever Xvfb is missing outside CI, where it skips. Prompt-only:
  nothing but the watcher's `release_pin` runs in `BackendBuild.before_detach`. The pin is Steam's own and it outlives
  its game: while one stands, Steam forces its layout onto every window, Big Picture and other games included, until
  another id replaces it, and `0` takes effect only at the next focus change. A pin on a native game's window also kept
  that game's in-game overlay, drawn inside the same window, from taking the controller. So only a window Steam cannot
  attribute is pinned; leaving it sends Steam's own choice, which sets the window focused now at once, and then the `0`,
  which leaves every later change to Steam; and the `0` at stop has to go out while the attachment it travels over still
  exists — the host lets go of Steam's debugger before it shuts the application down, so a `0` from
  `Application.shutdown` would find no connection and leave the pin forcing its layout onto every window. A backend that
  did not stop cleanly leaves its pin, which the next backend cannot know about, so the first answer in a Steam run
  treats one as standing. Under the 32-bit client and in Gaming Mode Steam attributes the window itself, and a pin there
  would override what works. Each URL is built by `force_input_url` from an integer, so nothing but a number reaches
  Steam. The rules are `domain/controller_focus.py`'s, the watcher is `services/controller_focus.py`, the step before
  the detach is `BackendBuild.before_detach` in `backend/host/runtime.py`, and the design is
  [Controller focus in Desktop Mode](../controller-focus.md)
- **While a panel holds Steam's starts, no game starts past its save sync: a start the launcher asks the backend for is
  refused, and the panel's word counts only for the live connection it came on** — test + prompt-only

  The panel gives its word (`panel_holds_starts`) only after its launch interceptor is registered and every appId of the
  map is in the registry, both before the metadata is loaded, and again on every connection; the backend asks for the
  word when a request comes and once more right before it hands the command over

  `tests/host/test_websocket_protocol.py::TestThePanelsWordThatItHoldsStarts` (a reconnected, a displaced and a closing
  connection), `tests/host/test_runtime.py::TestWhetherThePanelHoldsStarts`,
  `tests/services/test_start_requests.py::TestWhatIsRefused`, `tests/contract/test_start_without_panel.py`, and on the
  panel's side `frontend/src/index.test.tsx` ("from when on the panel holds Steam's starts"),
  `frontend/src/utils/startsHeld.test.ts` and `frontend/src/api/hostSocket.test.ts` ("being told of a connection").
  Prompt-only: nothing else in the panel calls `sayPanelHoldsStarts`, and no new way to a start may leave the word
  unasked. `PanelStarts.note_held` raises outside a panel's call
- **A start the launcher asks for is answered once, to the launcher that asked, or to nobody; nothing starts from it
  later, and nothing polls for it** — test + prompt-only

  Each request is a FIFO named for one launcher run, held open for reading by it alone; the backend opens it for writing
  without blocking, which fails where that launcher is gone, and the command goes in beside it only after that. The
  launcher closes its end before it says that nothing starts. A look at the folder that an answer overtakes answers
  nothing a second time (`StartRequestsService._take_waiting`) and removes no command
  (`StartRequestsAdapter._remove_unless_answered`)

  `tests/adapters/test_start_requests.py`, `tests/scripts/test_tender_rom_launcher.py` (`TestWithNoAnswer`) and
  `tests/services/test_start_requests.py::TestAStartWithoutAPanel`
  (`test_nothing_looks_at_the_folder_while_nobody_asks`,
  `test_a_look_begun_before_the_answer_went_out_answers_nothing_twice`). Prompt-only: the folder carries no key to the
  backend, and no HTTP route without the token asks for a start (#2936 D3)
