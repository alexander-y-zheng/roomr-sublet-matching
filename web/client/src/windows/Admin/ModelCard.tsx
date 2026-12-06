import { useQuery } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, keys, type DataNotes, type ModelCard as ModelCardData } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { CHART, CURVE_SERIES } from "./charts";

const n = (v: unknown) => (typeof v === "number" ? v.toLocaleString("en-US") : String(v ?? "?"));
const f3 = (v: number) => v.toFixed(3);

/** The learning curve as chart rows: one row per k, one column per method. */
export function curveRows(card: ModelCardData): Record<string, number>[] {
  const ks = [...new Set(card.curve.map((p) => p.k))].sort((a, b) => a - b);
  return ks.map((k) => {
    const row: Record<string, number> = { k };
    for (const p of card.curve) if (p.k === k) row[p.method] = p.mean;
    return row;
  });
}

function CurveChart({ card }: { card: ModelCardData }) {
  const rows = curveRows(card);
  const methods = new Set(card.curve.map((p) => p.method));
  return (
    <figure className="chart" aria-label="Learning curve chart: precision@5 after k swipes of history">
      <ResponsiveContainer width="100%" height={300}>
        <LineChart data={rows} margin={{ top: 8, right: 20, bottom: 20, left: 0 }}>
          <CartesianGrid vertical={false} stroke={CHART.grid} />
          <XAxis
            dataKey="k"
            type="number"
            domain={["dataMin", "dataMax"]}
            ticks={rows.map((r) => r.k as number)}
            tick={{ fill: CHART.axis, fontSize: 13 }}
            stroke={CHART.grid}
            label={{ value: "Swipes of history (k)", position: "insideBottom", offset: -12, fill: CHART.axis, fontSize: 13 }}
          />
          <YAxis domain={[0, "auto"]} tickFormatter={(v: number) => v.toFixed(2)} tick={{ fill: CHART.axis, fontSize: 13 }} stroke={CHART.grid} width={44} />
          <Tooltip formatter={(v) => (typeof v === "number" ? f3(v) : String(v))} labelFormatter={(k) => `k = ${String(k)}`} />
          <Legend verticalAlign="top" wrapperStyle={{ fontSize: 13, paddingBottom: 6 }} />
          {CURVE_SERIES.filter((s) => methods.has(s.method)).map((s) => (
            <Line
              key={s.method}
              dataKey={s.method}
              stroke={s.color}
              strokeWidth={2}
              strokeDasharray={s.dashed ? "6 4" : undefined}
              dot={{ r: 4, strokeWidth: 2, stroke: "#fff", fill: s.color }}
              activeDot={{ r: 6 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}

function FactorsChart({ title, factors }: { title: string; factors: { label: string; importance: number }[] }) {
  return (
    <figure className="chart" aria-label={`Top factors: ${title}`}>
      <figcaption className="chart__title">{title}</figcaption>
      <ResponsiveContainer width="100%" height={factors.length * 34 + 30}>
        <BarChart data={factors} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 4 }} barCategoryGap={6}>
          <CartesianGrid horizontal={false} stroke={CHART.grid} />
          <XAxis type="number" tickFormatter={(v: number) => v.toFixed(2)} tick={{ fill: CHART.axis, fontSize: 12 }} stroke={CHART.grid} />
          <YAxis type="category" dataKey="label" width={150} tick={{ fill: CHART.axis, fontSize: 13 }} stroke={CHART.grid} />
          <Tooltip formatter={(v) => (typeof v === "number" ? f3(v) : String(v))} cursor={{ fill: "rgba(43,35,32,0.05)" }} />
          <Bar dataKey="importance" name="Importance" fill={CHART.content} radius={[0, 4, 4, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
      <ol className="sr-only">
        {factors.map((x) => (
          <li key={x.label}>
            {x.label}: {f3(x.importance)}
          </li>
        ))}
      </ol>
    </figure>
  );
}

function Notes({ notes, sha }: { notes: DataNotes; sha: string }) {
  const redated = Object.entries(notes.dates_set);
  const total = redated.reduce((s, [, k]) => s + k, 0);
  return (
    <>
      <h3 className="admin__subheading">Notes from the data card</h3>
      <ul className="admin__notes">
        <li>
          The demo pool has <strong>{notes.pool_rooms} rooms</strong>: {notes.real_rooms} real scraped rooms and{" "}
          <strong>{notes.synthetic_rooms} synthetic rooms</strong>, added so every live-form answer has rooms to show.
        </li>
        <li>
          Dates set for the demo, not the poster's own: {total} real rooms ({redated.map(([p, k]) => `${k} in ${p}`).join(", ")}).
          Almost no scraped room has real dates in fall 2027.
        </li>
        <li>
          Real room facts come from the frozen snapshot (SHA-256 <code>{sha.slice(0, 12)}…</code>); sublessors, households and
          swipes are generated.
        </li>
      </ul>
    </>
  );
}

function ModelCardBody({ card, notes }: { card: ModelCardData; notes: DataNotes | undefined }) {
  const r = card.rows;
  const e = card.evaluation;
  const ks = [...new Set(card.curve.map((p) => p.k))].sort((a, b) => a - b);
  const methods = CURVE_SERIES.map((s) => s.method).filter((m) => card.curve.some((p) => p.method === m));
  return (
    <Card className="admin__card" aria-labelledby="card-title">
      <h2 id="card-title" className="admin__heading">
        Model card
      </h2>
      <p>
        <Badge tone="sky">Data source: {card.data_source}</Badge>
      </p>
      <p className="admin__caption">{card.data_note}</p>
      <p>
        Training data: <strong>{n(r.subletters)}</strong> synthetic subletters, <strong>{n(r.listings)}</strong> rooms,{" "}
        <strong>{n(r.subletter_swipes)}</strong> subletter swipes and <strong>{n(r.household_swipes)}</strong> household swipes (
        {n(r.mutual_likes)} mutual likes). Held-out test: {n(e.users)} subletters, {n(e.cards)} cards.
      </p>

      <h3 className="admin__subheading">How each method ranks held-out subletters' cards</h3>
      <div className="admin__table-wrap">
        <table className="admin__table" aria-label="Comparison table">
          <thead>
            <tr>
              <th scope="col">Method</th>
              <th scope="col" className="num">
                ROC AUC
              </th>
              <th scope="col" className="num">
                Precision@5
              </th>
            </tr>
          </thead>
          <tbody>
            {card.comparison.map((row) => (
              <tr key={row.label}>
                <th scope="row">{row.label}</th>
                <td className="num">{row.roc_auc === null ? "" : f3(row.roc_auc)}</td>
                <td className="num">
                  {f3(row.precision)} ± {f3(row.precision_se)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 className="admin__subheading">Learning curve: precision@5 after k swipes of history</h3>
      <CurveChart card={card} />
      <p className="curve-line" role="note" data-testid="curve-line">
        <Info aria-hidden="true" />
        <span>{card.curve_line}</span>
      </p>
      <details className="admin__details">
        <summary>Curve numbers (mean ± se over held-out subletters)</summary>
        <div className="admin__table-wrap">
          <table className="admin__table" aria-label="Curve numbers">
            <thead>
              <tr>
                <th scope="col">Method</th>
                {ks.map((k) => (
                  <th key={k} scope="col" className="num">
                    k = {k}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {methods.map((m) => (
                <tr key={m}>
                  <th scope="row">{m}</th>
                  {ks.map((k) => {
                    const p = card.curve.find((c) => c.method === m && c.k === k);
                    return (
                      <td key={k} className="num">
                        {p ? `${f3(p.mean)} ± ${f3(p.se)}` : ""}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      <h3 className="admin__subheading">Top factors (LightGBM feature importance)</h3>
      <div className="factors">
        {Object.entries(card.top_factors).map(([title, factors]) => (
          <FactorsChart key={title} title={title} factors={factors} />
        ))}
      </div>

      {notes && <Notes notes={notes} sha={card.snapshot_sha256} />}
      {card.limitations.map((l) => (
        <p key={l} className="admin__caption">
          {l}
        </p>
      ))}
    </Card>
  );
}

/** The Model card tab (root 12.5 and 14.5; web 6.5), from the shipped `models/model_card.json`. The
 * one-line curve summary is `queries.curve_line`, word for word: it never claims the hybrid ranks
 * better. */
export function ModelCardTab() {
  const card = useQuery({ queryKey: keys.modelCard, queryFn: api.modelCard });
  const notes = useQuery({ queryKey: keys.dataNotes, queryFn: api.dataNotes });
  if (card.isError) {
    const error = card.error as Error & { nextStep?: string };
    return <Refusal message={error.message} nextStep={error.nextStep || "Reload the window."} />;
  }
  if (!card.data) return <Card aria-busy="true">Loading…</Card>;
  return <ModelCardBody card={card.data} notes={notes.data} />;
}
