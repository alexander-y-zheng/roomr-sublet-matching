import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { subscribeLive, type Change } from "./live";

function signature(change: Change): string {
  return `${change.generation ?? ""}|${change.scenario ?? ""}|${change.event_id ?? ""}`;
}

/** Refetch every cached read whenever another window changes anything (web/CLAUDE.md section 4.1:
 * other windows follow within about 1 s). The first signature is the baseline; after that, any
 * different signature (a change, a reset, or a reconnect that missed changes) invalidates the cache.
 * S4 adds the toasts for notifications addressed to this window's persona. */
export function useLiveSync(): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    let last: string | null = null;
    return subscribeLive((change) => {
      const next = signature(change);
      if (next === last) return;
      const baseline = last === null;
      last = next;
      if (!baseline) void queryClient.invalidateQueries();
    });
  }, [queryClient]);
}
