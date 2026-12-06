import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import { useSession } from "../../session/SessionProvider";
import "./AdminWindow.css";

/** **Load scenario** → **Yes, erase and load** (web/CLAUDE.md 6.5, root 14.5). S4 builds the loader
 * because its end-to-end test loads a preset from this window; the rest of Demo Control is S8. */
export function ScenarioLoader() {
  const session = useSession();
  const { push } = useToast();
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  const current = health.data?.top?.scenario ?? null;
  const [picked, setPicked] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const scenarios = options.data?.scenarios ?? [];
  const name = picked ?? current ?? scenarios[0]?.name ?? "";
  const description = scenarios.find((s) => s.name === name)?.description;

  const load = useMutation({
    mutationFn: () => api.loadScenario(name, session?.userId ?? null),
    onSuccess: (result) => {
      setConfirming(false);
      if (result.ok) {
        setRefusal(null);
        push({ title: result.message, tone: "sage", kind: "result" });
      } else {
        setRefusal(result);
      }
    },
    onError: (error: Error) =>
      setRefusal({
        ok: false,
        message: error.message,
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      }),
  });

  return (
    <Card className="loader" aria-labelledby="loader-title">
      <h2 id="loader-title">Scenario loader</h2>
      <label className="loader__field">
        <span>Scenario</span>
        <select
          value={name}
          disabled={load.isPending || scenarios.length === 0}
          onChange={(event) => {
            setPicked(event.target.value);
            setConfirming(false);
          }}
        >
          {scenarios.map((s) => (
            <option key={s.name} value={s.name}>
              {s.name}
            </option>
          ))}
        </select>
      </label>
      {description && <p className="loader__description">{description}</p>}
      {confirming ? (
        <div className="loader__confirm" role="group" aria-label="Confirm the load">
          <p>
            This erases the database and builds <strong>{name}</strong>. Open windows follow within about 2 seconds.
          </p>
          <div className="loader__actions">
            <Button variant="danger" busy={load.isPending} onClick={() => load.mutate()}>
              Yes, erase and load
            </Button>
            <Button variant="ghost" disabled={load.isPending} onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <Button disabled={!name} onClick={() => setConfirming(true)}>
          Load scenario
        </Button>
      )}
      {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
    </Card>
  );
}

export function AdminWindow({ scenarioReady }: { scenarioReady: boolean }) {
  return (
    <div className="admin">
      <ScenarioLoader />
      {scenarioReady && (
        <Card>
          <h2>More controls</h2>
          <p>Live controls, the demo clock, switches, staff review, the dashboard and the model card are being rebuilt in React.</p>
        </Card>
      )}
    </div>
  );
}
