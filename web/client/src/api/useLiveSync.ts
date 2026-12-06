import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { subscribeLive, type Change } from "./live";

function signature(change: Change): string {
  return `${change.generation ?? ""}|${change.scenario ?? ""}|${change.event_id ?? ""}`;
}

/** Refetch every cached read whenever another window changes anything (web/CLAUDE.md section 4.1:
 * other windows follow within about 1 s). Any new signature (a change, a reset, or a reconnect that
 * missed changes) invalidates the cache. The first one does too: a change can land between this
 * window's first reads and its first signature (a reload during a scenario load), and one extra
 * refetch per page load is cheap. S4 adds the toasts for notifications addressed to this persona. */
export function useLiveSync(): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    let last: string | null = null;
    return subscribeLive((change) => {
      const next = signature(change);
      if (next === last) return;
      last = next;
      void queryClient.invalidateQueries();
    });
  }, [queryClient]);
}
