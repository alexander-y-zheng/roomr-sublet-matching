import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, keys, type ApiResult } from "../../api/client";
import { useToast } from "../../design/Toast";

export interface Shown {
  message: string;
  next_step: string;
}

/**
 * One Demo Control action: a single service call through the API. A success toasts the server's own
 * message (with its next step, if any); a refusal stays on screen as a `Refusal` next to the control
 * until dismissed or the next try (R-UX-01). A malformed request or a server error shows the same way.
 * `success` replaces the toast's text for actions whose result needs saying differently here.
 */
export function useAction<V>(run: (vars: V) => Promise<ApiResult>, success?: (result: ApiResult) => string) {
  const { push } = useToast();
  const queryClient = useQueryClient();
  const [refusal, setRefusal] = useState<Shown | null>(null);
  const mutation = useMutation({
    mutationFn: run,
    onMutate: () => setRefusal(null),
    onSuccess: (result) => {
      if (result.ok) {
        push({ title: success ? success(result) : result.message, body: result.next_step || undefined, tone: "sage", kind: "result" });
      } else {
        setRefusal({ message: result.message, next_step: result.next_step });
      }
      // Hold the control busy until Demo Control's own reads (and the top bar's clock) show the
      // change, so a switch never flicks back to its old value before the live stream's refetch.
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: ["admin"] }),
        queryClient.invalidateQueries({ queryKey: keys.health }),
      ]);
    },
    onError: (error: Error) =>
      setRefusal({
        message: error.message,
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      }),
  });
  return { run: mutation.mutate, busy: mutation.isPending, vars: mutation.variables, refusal, dismiss: () => setRefusal(null) };
}
