import { Handshake } from "lucide-react";
import { useState } from "react";
import type { Unit } from "../../api/client";
import { Badge, StatusBadge } from "../../design/Badge";
import { formatMoney, plural } from "../../format";

/**
 * The landlord's units and their current deals (web/CLAUDE.md 6.4, root 14.4): units with a deal or a
 * request first. Harbor Gate's generated background rooms (no deal, no request) sit in a collapsed
 * section, drawn only when it is opened, since there are about two hundred of them.
 */
export function Units({ units }: { units: Unit[] }) {
  const main = units.filter((u) => !u.background);
  const rest = units.filter((u) => u.background);
  const [open, setOpen] = useState(false);
  return (
    <section className="units" aria-labelledby="ll-units">
      <div className="units__head">
        <h2 id="ll-units" className="landlord__heading">
          Your units ({units.length})
        </h2>
        {units.length > 0 && <Badge tone="neutral">All synthetic</Badge>}
      </div>
      {units.length === 0 && <p className="landlord__muted">No units under this account yet.</p>}
      {main.length > 0 && (
        <ul className="units__list" aria-label="Units with a deal or a request">
          {main.map((u) => (
            <li key={u.listing_id} className="units__row">
              <div className="units__what">
                <p className="units__place">
                  {u.neighborhood} <span>· {formatMoney(u.rent)}/month</span>
                </p>
                <p className="landlord__muted">{u.sublessor_name}&apos;s room</p>
              </div>
              <StatusBadge status={u.status} label={u.status_text} />
              <p className="units__deal">
                <Handshake aria-hidden="true" />
                {u.deal ? `Deal: ${u.deal}` : "No deal yet"}
              </p>
            </li>
          ))}
        </ul>
      )}
      {rest.length > 0 && (
        <details className="units__background" onToggle={(event) => setOpen(event.currentTarget.open)}>
          <summary>
            Background units ({plural(rest.length, "room")}): generated rooms with no deal or request
          </summary>
          {open && (
            <div className="units__table-wrap">
              <table className="units__table">
                <thead>
                  <tr>
                    <th scope="col">Neighborhood</th>
                    <th scope="col">Rent</th>
                    <th scope="col">Sublessor</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rest.map((u) => (
                    <tr key={u.listing_id}>
                      <td>{u.neighborhood}</td>
                      <td>{formatMoney(u.rent)}</td>
                      <td>{u.sublessor_name}</td>
                      <td>{u.status_text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </details>
      )}
    </section>
  );
}
