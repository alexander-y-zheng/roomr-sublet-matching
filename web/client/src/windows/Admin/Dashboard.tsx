import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, keys, type Dashboard as DashboardData, type DashboardRow, type MarketCoverage } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { formatDate, plural } from "../../format";
import { CHART, useChartScale } from "./charts";

function RowsTable({ rows, caption }: { rows: DashboardRow[]; caption: string }) {
  return (
    <div className="admin__table-wrap">
      <table className="admin__table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Step</th>
            <th scope="col">Counted in</th>
            <th scope="col" className="num">
              Preset setup
            </th>
            <th scope="col" className="num">
              This run
            </th>
            <th scope="col" className="num">
              Total
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <th scope="row">{r.label}</th>
              <td>{r.unit}</td>
              <td className="num">{r.setup}</td>
              <td className="num">{r.run}</td>
              <td className="num">
                <strong>{r.total}</strong>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The funnel as horizontal bars: the preset's setup and this run stacked, one bar per step. */
function FunnelChart({ rows }: { rows: DashboardRow[] }) {
  const scale = useChartScale();
  const data = rows.map((r) => ({ label: r.label, "Preset setup": r.setup, "This run": r.run }));
  return (
    <figure className="chart chart--funnel" aria-label="Funnel chart">
      <ResponsiveContainer width="100%" height={rows.length * scale.px(34) + scale.px(56)}>
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 4 }} barCategoryGap={6}>
          <CartesianGrid horizontal={false} stroke={CHART.grid} />
          <XAxis type="number" allowDecimals={false} tick={{ fill: CHART.axis, fontSize: scale.font }} stroke={CHART.grid} />
          <YAxis type="category" dataKey="label" width={scale.px(190)} tick={{ fill: CHART.axis, fontSize: scale.font }} stroke={CHART.grid} />
          <Tooltip cursor={{ fill: "rgba(43,35,32,0.05)" }} />
          <Legend wrapperStyle={{ fontSize: scale.font }} />
          <Bar dataKey="Preset setup" stackId="n" fill={CHART.setup} stroke="#fff" strokeWidth={2} isAnimationActive={false} />
          <Bar dataKey="This run" stackId="n" fill={CHART.run} stroke="#fff" strokeWidth={2} radius={[0, 4, 4, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </figure>
  );
}

function Metric({ label, value, help }: { label: string; value: string; help: string }) {
  return (
    <div className="metric">
      <span className="metric__label">{label}</span>
      <span className="metric__value">{value}</span>
      <span className="admin__caption">{help}</span>
    </div>
  );
}

const ORIGIN_LABELS: Record<string, string> = { craigslist: "Craigslist", portals: "University portals", internet_archive: "Internet Archive" };

/** The Market coverage card (web/CLAUDE.md 3.3, R-AGG-01): what the scrapers found on 2026-12-01 and
 * how Roomr merges and checks it. Nothing is scraped at runtime; planned sources never list rooms. */
export function MarketCoverageCard({ coverage, invites }: { coverage: MarketCoverage; invites: DashboardRow | undefined }) {
  const c = coverage;
  const origins = Object.entries(c.rows_by_origin)
    .map(([k, n]) => `${ORIGIN_LABELS[k] ?? k} ${n.toLocaleString("en-US")}`)
    .join(" · ");
  return (
    <Card className="admin__card" aria-labelledby="market-title">
      <h2 id="market-title" className="admin__heading">
        Market coverage
      </h2>
      <p className="admin__caption">Frozen snapshot of {formatDate(c.snapshot_date)}. Nothing is scraped while the demo runs.</p>
      <div className="metrics">
        <Metric label="Listings scraped" value={c.total_rows.toLocaleString("en-US")} help={origins} />
        <Metric
          label="Cross-posts merged"
          value={c.duplicates_merged.toLocaleString("en-US")}
          help={`${plural(c.portal_cross_posts, "portal cross-post")} and ${plural(c.reposts_merged, "Craigslist repost")}`}
        />
        <Metric label="Scams caught by the price check" value={c.price_flagged.toLocaleString("en-US")} help="Priced under 60% of the area median (R-FLAG-01), flagged in Around Boston." />
        <Metric
          label="Active rooms"
          value={c.active_entries.toLocaleString("en-US")}
          help={`${c.on_roomr} on Roomr (the pool's scraped rooms, reposts merged) · ${c.around_boston} in Around Boston (unverified)`}
        />
        <Metric
          label="Invites sent to posters"
          value={(invites?.total ?? 0).toLocaleString("en-US")}
          help={invites ? `${invites.run} this run · ${invites.setup} in the preset's setup` : "Ask them to join Roomr, from Around Boston."}
        />
      </div>
      <p className="admin__caption">
        {c.active_rows} active rows, {c.active_usable_rows} in the Boston area with a usable price, {c.active_priced_rows} priced
        for what they offer.
      </p>
      <div className="admin__table-wrap">
        <table className="admin__table">
          <caption className="sr-only">Sources</caption>
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Status</th>
              <th scope="col" className="num">
                Rows
              </th>
              <th scope="col" className="num">
                Active
              </th>
              <th scope="col">Last crawl</th>
            </tr>
          </thead>
          <tbody>
            {c.sources.map((s) => (
              <tr key={s.key}>
                <th scope="row">
                  {s.name}
                  <span className="admin__note">{s.note}</span>
                </th>
                <td>{s.status === "live" ? <Badge tone="sage">Live</Badge> : <Badge tone="neutral">Planned</Badge>}</td>
                <td className="num">{s.rows ?? "—"}</td>
                <td className="num">{s.active_rows ?? "—"}</td>
                <td className="nowrap">{s.last_crawl ? formatDate(s.last_crawl) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="admin__caption">{c.planned_note}</p>
    </Card>
  );
}

function DashboardBody({ d }: { d: DashboardData }) {
  return (
    <Card className="admin__card" aria-labelledby="dash-title">
      <h2 id="dash-title" className="admin__heading">
        Dashboard
      </h2>
      <p className="admin__caption">
        Computed only from events (R-LOG-01). It counts everything since the background population loaded: the preset's own setup (
        {plural(d.setup_events, "event")}) and this run ({plural(d.run_events, "event")} since the scenario loaded). Updates within
        about 2 seconds of each event.
      </p>
      <div className="metrics">
        <Metric
          label="Listings filled before move-out"
          value={`${d.filled_before_move_out} of ${d.live_listings}`}
          help="Live listings whose agreement was signed on or before the listing's start date."
        />
        <Metric
          label="Median days from listing to signed agreement"
          value={d.median_days_to_signed === null ? "none signed yet" : d.median_days_to_signed.toFixed(1)}
          help={
            d.median_days_to_signed === null
              ? "From the listing's creation (pool rooms: from the load), on the demo clock."
              : `${plural(d.signed_listings, "listing")} with a signed agreement. Days are on the demo clock: a run with no clock jumps reads 0.0.`
          }
        />
      </div>
      <h3 className="admin__subheading">Funnel</h3>
      <FunnelChart rows={d.funnel} />
      <RowsTable rows={d.funnel} caption="Funnel" />
      <p className="admin__caption">Each step counts its own unit: students, listings, people who swiped, or deals.</p>
      <h3 className="admin__subheading">Drop-off reasons</h3>
      <RowsTable rows={d.dropoffs} caption="Drop-off reasons" />
    </Card>
  );
}

/** The Dashboard tab (root 14.5; web 6.5): the metrics, the funnel and drop-offs with the preset's
 * setup and this run in their own columns, and the Market coverage card. */
export function DashboardTab() {
  const dash = useQuery({ queryKey: keys.dashboard, queryFn: api.dashboard });
  const coverage = useQuery({ queryKey: keys.marketCoverage, queryFn: api.marketCoverage });
  return (
    <div className="admin">
      {dash.data ? (
        <DashboardBody d={dash.data} />
      ) : dash.isError ? (
        <Refusal message="Couldn't load the dashboard." nextStep="Reload the window." />
      ) : (
        <Card aria-busy="true">Loading…</Card>
      )}
      {coverage.data ? (
        <MarketCoverageCard coverage={coverage.data} invites={dash.data?.market[0]} />
      ) : coverage.isError ? (
        <Refusal message={coverage.error.message} nextStep={"nextStep" in coverage.error ? String(coverage.error.nextStep) : "Reload the window."} />
      ) : null}
    </div>
  );
}
