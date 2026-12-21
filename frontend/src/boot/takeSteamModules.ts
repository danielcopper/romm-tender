/**
 * Takes Steam's modules when it is imported. It has to be the panel's first
 * import: `@decky/ui`'s components search the maps while their own modules are
 * evaluated, and a search over an empty map finds nothing for good.
 */

import { takeSteamModules } from "./steamModuleHandover";

takeSteamModules();
