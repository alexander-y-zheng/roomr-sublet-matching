import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { Tabs } from "../../design/Tabs";
import { useToast } from "../../design/Toast";
import { useSession } from "../../session/SessionProvider";
import { DashboardTab } from "./Dashboard";
import { DemoClock } from "./DemoClock";
import { LiveControls } from "./LiveControls";
import { ModelCardTab } from "./ModelCard";
import { StaffReview } from "./StaffReview";
import { AddListing, Switches } from "./Switches";
import "./AdminWindow.css";
import "./DemoControl.css";

/** **Load scenario** → **Yes, erase and load** (web/CLAUDE.md 6.5, root 14.5): a select with each
 * preset's description, then a confirm step, because a load erases the database. */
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
        push({ title: result.message, tone: "sage", kind: "result", group: "scenario-load", keepOnLoad: true });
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
    <Card className="loader admin__card" aria-labelledby="loader-title">
      <h2 id="loader-title" className="admin__heading">
        Scenario loader
      </h2>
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

function DemoControl({ actor, ready }: { actor: number | null; ready: boolean }) {
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  const top = health.data?.top;
  return (
    <div className="admin admin--control">
      <div className="admin__column">
        <ScenarioLoader />
        {ready && top && <LiveControls key={`live:${top.generation}`} actor={actor} contrast={top.contrast ?? null} />}
      </div>
      {ready && top && (
        <div className="admin__column">
          <DemoClock key={`clock:${top.generation}`} actor={actor} now={top.now} />
          <Switches key={`switches:${top.generation}`} actor={actor} modeLabel={top.mode_label} />
          <AddListing key={`add:${top.generation}`} actor={actor} />
        </div>
      )}
    </div>
  );
}

function StaffTab({ actor }: { actor: number | null }) {
  const queue = useQuery({ queryKey: keys.staffQueue, queryFn: api.staffQueue });
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  const generation = health.data?.top?.generation ?? ""; // a load reuses item ids: drop old refusals
  if (queue.isError) return <Refusal message="Couldn't load the staff review queue." nextStep="Reload the window." />;
  if (!queue.data) return <Card aria-busy="true">Loading…</Card>;
  return <StaffReview key={generation} items={queue.data} actor={actor} />;
}

const TABS = [
  { key: "control", label: "Demo Control" },
  { key: "review", label: "Staff review" },
  { key: "dashboard", label: "Dashboard" },
  { key: "model", label: "Model card" },
];

/**
 * The admin window, Demo Control (web/CLAUDE.md 6.5, root 14.5): the scenario loader, live controls
 * (contrast pair, ranking before/after), the demo clock, the switches and Add listing; the staff
 * review queue; the dashboard (events only, R-LOG-01) with Market coverage; and the model card. Every
 * control is one service call acting as the staff persona; what it changes reaches the other
 * windows through the live stream within about 2 s, and this window follows theirs the same way.
 */
export function AdminWindow({ scenarioReady }: { scenarioReady: boolean }) {
  const session = useSession();
  const actor = session?.userId ?? null;
  const queue = useQuery({ queryKey: keys.staffQueue, queryFn: api.staffQueue, enabled: scenarioReady });
  // The loader keeps its place in the tree whether or not a scenario is recorded, so a load that
  // finishes (or a first health read) never remounts it mid-confirm.
  const open = queue.data?.filter((i) => i.open).length ?? 0;
  const tabs = TABS.map((t) => (t.key === "review" ? { ...t, count: open } : t));
  return (
    <Tabs tabs={tabs} label="Admin">
      {(active) =>
        active === "review" ? (
          <StaffTab actor={actor} />
        ) : active === "dashboard" ? (
          <DashboardTab />
        ) : active === "model" ? (
          <ModelCardTab />
        ) : (
          <DemoControl actor={actor} ready={scenarioReady} />
        )
      }
    </Tabs>
  );
}
