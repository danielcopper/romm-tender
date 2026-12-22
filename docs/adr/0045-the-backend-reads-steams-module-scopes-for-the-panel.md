---
status: accepted
decided: 2026-12-21
updated: 2026-12-22
amends: [0037]
---

# The backend reads the scopes of Steam's modules for the panel

Recorded for [#2931](https://github.com/danielcopper/romm-tender/issues/2931), whose `## Decisions` D1, D3 and D4 this
ADR carries.

## Context

Valve moved Steam's interface from a webpack bundle to ES modules. In the old client a page could walk one registry that
held every module's code and exports, and `@decky/ui` 4 did. The new client has no registry. Its modules are files the
browser links, their export names are minified, and most of the components Tender builds its panel with, and the game
page it adds a section to, are not exported at all: they are variables of the module that declares them. No JavaScript
in the page can read those. V8 shows them to a debugger, as the scope of any function the module declares.

`@decky/ui` 5 searches such scopes, and leaves how they are read to its caller: `initModules` takes a function that
answers a module's scope. Decky Loader 4 passes one of its own.

**Tender is a program of its own and needs no Decky Loader.** A machine without one is the normal case, so whatever
reads the scopes has to be Tender's.

## Decision

**1. Tender's backend reads the scopes, over the debugger connection it already loads the panel with (D4).** While the
one expression that loads the panel runs, the page parks a function of each module on a desk on its window, and the
backend asks for what is parked, reads the module's scope off that function and has the page take it. The scope never
leaves the page, the desk is gone once the globals are installed, and a scope that cannot be read costs that scope and
not the load. Only beside a running Decky Loader does the panel use the modules that Decky has resolved, because a
second copy of `@decky/ui` may not go in there (ADR-0037).

**2. Only a Steam client that ships ES modules is supported (D1).** There is no second way for the webpack client.

**3. Beside a Decky Loader that ships `@decky/ui` 4, Tender loads nothing and says so (D3).** That copy cannot search
the current client, and Tender may not bring its own beside it. A card asks the user to update Decky Loader or to remove
it. A Decky whose age cannot be read is waited for and not refused.

### What this changes in ADR-0037

- Its decision 1 has a third outcome beside the two bundles: load nothing.
- In its decision 1, the stamp that says which bundle this is has a second reader: `takeSteamModules.ts` decides with it
  whether a panel that is handed no modules is a failed load.
- In its decision 2, `globals.js` imports `@decky/ui/dist/module-system`, not `dist/webpack`, and hands the modules it
  walked on to `index.js`, which used to walk them again.
- Its decision 3 rested on Decky skipping its globals block where ours had run. Decky Loader 4 writes the globals
  whenever it starts. They still have to match, now because Tender's panel goes on rendering through Decky's.
- In its decision 4, no walk runs when the package is imported any more; the bundle check guards that the panel takes
  the modules before it searches them.

## Alternatives considered

- **Search the exports only.** It needs no debugger while the panel loads. It misses what Steam declares and does not
  export — the component it draws a notification with, for one — and what is exported can change with any build of
  Steam.
- **Borrow the scopes a Decky Loader has resolved.** That works only where one runs, and would make Tender depend on it.
  It stays the way beside a running Decky, where the panel shares Decky's copy anyway.
- **Have the page call out for each module through a debugger binding.** A binding's calls arrive only with
  `Runtime.enable`, which turns on every other Runtime event for that connection during the busiest moment of the load.
  A binding also carries text alone, so the function would have to be parked in the page all the same. The backend's
  question, which waits in the page until something is parked, needs neither.

## Consequences

- The panel's load depends on a second conversation with the page, with limits of its own: five seconds for a scope,
  twenty for all of them.
- A load can read some modules and miss others. What went unread is logged and told to the panel, whose start-up check
  then asks for a restart of Steam instead of saying that Steam has changed.
- A scope holds the module's exports, and otherwise only variables that some function in the module uses, as they were
  when it was read.
- On an older Steam client no panel appears.

Current truth: [loading the panel](../architecture/loading-the-panel.md#reading-the-scopes-of-steams-modules) and
[frontend bundles](../architecture/frontend-bundles.md#steams-modules-and-their-scopes).

## Related

- [ADR-0037](0037-the-panel-ships-as-two-bundles.md) — the two bundles this goes on from.
- [ADR-0036](0036-the-backend-hosts-itself.md) — the backend as a process of its own.
