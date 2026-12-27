/**
 * The panel's word to the backend that it holds Steam's starts of Tender's
 * shortcuts (#2936 D1). Until the backend has it, a start goes through without
 * the panel, with no save sync and no playtime.
 */

import { logError, panelHoldsStarts } from "../api/backend";
import { isConnectionLost, onHostConnected } from "../api/host";
import { detach } from "./detach";

let given = false;

/**
 * Give the word now, and again on every later connection, which is what the
 * backend keeps it for. Call it only once the launch interceptor watches Steam's
 * starts and every appId of Tender's shortcuts is registered: from the word on,
 * a start the interceptor lets pass unseen is refused.
 */
export function sayPanelHoldsStarts(): void {
  if (given) return;
  given = true;
  onHostConnected(say);
  say();
}

function say(): void {
  detach(
    panelHoldsStarts().catch((error: unknown) => {
      // The next connection says it again.
      if (isConnectionLost(error)) return;
      logError(`Telling the backend that the panel holds starts failed: ${String(error)}`);
    }),
  );
}
