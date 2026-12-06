import { useQuery } from "@tanstack/react-query";
import { api, keys } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { formatDateRange, formatMoney } from "../../format";
import { Segmented } from "../fields";
import "../shared.css";
import { useAction } from "./useAction";

/** The ranking-mode label without "Ranked by: " ("rules (model unavailable)"). */
export function modeName(label: string): string {
  return label.replace(/^Ranked by: /, "");
}

/**
 * Switches (root 14.5): the ranking mode (hybrid / content / rules, R-ML-01, F11) and forcing the
 * student check to fail. Both read the database's value, so a scenario load or another admin window
 * moves them too. A mode switch re-ranks every open deck within about 2 s.
 */
export function Switches({ actor, modeLabel }: { actor: number | null; modeLabel: string }) {
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const current = useQuery({ queryKey: keys.switches, queryFn: api.switches });
  const mode = useAction((m: string) => api.setModelMode(m, actor));
  const force = useAction((on: boolean) => api.setForceFail(on, actor));
  const modes = options.data?.model_modes ?? [];
  const s = current.data;
  const requested = mode.busy && mode.vars ? mode.vars : s?.requested_mode;
  const requestedLabel = modes.find((m) => m.value === s?.requested_mode)?.label;
  const forced = force.busy && force.vars !== undefined ? force.vars : (s?.force_fail ?? false);
  const refusal = mode.refusal ?? force.refusal;

  return (
    <Card className="admin__card" aria-labelledby="switches-title">
      <h2 id="switches-title" className="admin__heading">
        Switches
      </h2>
      {s && modes.length > 0 && (
        <Segmented
          label="Ranking mode"
          name="admin-model-mode"
          choices={modes.map((m) => ({ value: m.value, label: modeName(m.label) }))}
          value={requested ?? ""}
          onChange={(value) => value !== requested && mode.run(value)}
          disabled={mode.busy}
        />
      )}
      {s && requestedLabel && modeLabel && requestedLabel !== modeLabel && (
        <p className="clock__why">Models unavailable for this mode: {modeName(modeLabel)}.</p>
      )}
      <label className="toggle">
        <input
          type="checkbox"
          role="switch"
          checked={forced}
          disabled={!s || force.busy}
          onChange={(e) => force.run(e.target.checked)}
        />
        <span className="toggle__track" aria-hidden="true" />
        <span>Force the student check to fail</span>
      </label>
      {refusal && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => (mode.refusal ? mode.dismiss() : force.dismiss())} />}
    </Card>
  );
}

/** **Add listing** (F10, root 14.5): Elena lists her room through the services and Harbor Gate
 * approves it, so it goes live and alerts every waitlisted subletter it fits; once per load. */
export function AddListing({ actor }: { actor: number | null }) {
  const status = useQuery({ queryKey: keys.addListing, queryFn: api.addListingStatus });
  const add = useAction(() => api.addListing(actor));
  const s = status.data;
  if (!s) return null;
  return (
    <Card className="admin__card" aria-labelledby="add-title">
      <h2 id="add-title" className="admin__heading">
        Add listing
      </h2>
      <p className="admin__line">
        {s.sublessor_name}'s {s.neighborhood} room · {formatMoney(s.rent)} · {formatDateRange(s.start_date, s.end_date)}
      </p>
      <Button variant="secondary" disabled={s.added} busy={add.busy} onClick={() => add.run(undefined)} aria-describedby="add-room">
        Add listing
      </Button>
      <p className="admin__caption" id="add-room">
        {s.added
          ? `${s.sublessor_name}'s room is already listed. Load a scenario to start over.`
          : `${s.sublessor_name} signs up and lists the room, and ${s.landlord_company} approves it, so it goes live and every waitlisted subletter it fits gets an alert (F10).`}
      </p>
      {add.refusal && <Refusal message={add.refusal.message} nextStep={add.refusal.next_step} onDismiss={add.dismiss} />}
    </Card>
  );
}
