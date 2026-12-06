import { CircleAlert, Clock3, ShieldAlert, ShieldCheck } from "lucide-react";
import type { LandlordAccount, OwnershipDocument } from "../../api/client";
import { Badge, SimulatedBadge, SyntheticBadge } from "../../design/Badge";
import { TrustChain } from "../../design/TrustChain";
import { formatDemoClock, plural } from "../../format";
import { OwnershipForm } from "./OwnershipForm";

/** The latest document's check result as its owner reads it: green pass, red fail, amber waiting for
 * staff review; with the reason and the next step (R-UX-01). */
function CheckResult({ doc }: { doc: OwnershipDocument }) {
  const tone = doc.status === "pass" ? "sage" : doc.status === "fail" ? "brick" : "amber";
  const title = doc.status === "pass" ? "Simulated check passed" : doc.status === "fail" ? "Simulated check failed" : "Waiting for staff review";
  return (
    <div className={`own-check own-check--${tone}`} role="status" aria-label="Ownership check result">
      <p className="own-check__title">
        {doc.status === "pass" ? <ShieldCheck aria-hidden="true" /> : doc.status === "fail" ? <CircleAlert aria-hidden="true" /> : <Clock3 aria-hidden="true" />}
        <span>{title}</span>
      </p>
      <p className="own-check__reason">{doc.reason}</p>
      {doc.next_step && <p className="own-check__next">Next: {doc.next_step}</p>}
    </div>
  );
}

/** The evidence behind an account: the document on file and the record it matched (web/CLAUDE.md
 * 6.4). Only the file's name: the file itself is never served back (3.1). */
function Evidence({ doc, verifiedAt }: { doc: OwnershipDocument; verifiedAt: string | null }) {
  return (
    <dl className="evidence">
      <div>
        <dt>Document on file</dt>
        <dd>
          {doc.kind_label}
          {doc.file_name ? ` · ${doc.file_name}` : " · no file attached"}
        </dd>
      </div>
      <div>
        <dt>Name on the document</dt>
        <dd>{doc.owner_name}</dd>
      </div>
      <div>
        <dt>Parcel</dt>
        <dd>{doc.parcel_id}</dd>
      </div>
      <div>
        <dt>Record owner (city records)</dt>
        <dd>{doc.record_owner ?? "Not in city records"}</dd>
      </div>
      <div>
        <dt>{verifiedAt ? "Verified" : "Submitted"}</dt>
        <dd>{formatDemoClock(verifiedAt ?? doc.uploaded_at)}</dd>
      </div>
    </dl>
  );
}

interface Props {
  account: LandlordAccount;
  userId: number;
  personaKey: string | null;
}

/**
 * The landlord's account panel (web/CLAUDE.md 3.1 and 6.4, R-TRUST-04): the ownership badge, the
 * owner step of the chain of trust, and the "Simulated check" caption. Verified: "Ownership verified
 * · deed + city record (simulated)" with its evidence under **How this account was verified** (L1b).
 * Not verified: why (F6: the deed names another owner than the records), what to do next, the
 * listings waiting for it, and the **Verify ownership** form (F12). A document waiting for staff
 * review hides the form, since a second one is refused until staff decide.
 */
export function AccountPanel({ account: a, userId, personaKey }: Props) {
  const doc = a.document ?? null;
  const pending = !a.verified && doc?.status === "pending";
  // Red only once a check has failed; not started yet (no document) or waiting is amber (S7 review).
  const tone = a.verified ? "sage" : doc?.status === "fail" ? "brick" : "amber";
  return (
    <section className={`account account--${a.verified ? "verified" : pending ? "pending" : "unverified"}`} aria-labelledby="ll-account">
      <div className="account__head">
        <h2 id="ll-account" className="landlord__heading">
          {a.company}
        </h2>
        <div className="account__badges">
          <Badge tone={tone} icon={a.verified ? <ShieldCheck /> : <ShieldAlert />}>
            {a.badge}
          </Badge>
          <SimulatedBadge />
          <SyntheticBadge />
        </div>
      </div>
      {/* The check result below already says why a step failed. */}
      <TrustChain chain={a.trust} reasons={a.verified} />
      {a.verified ? (
        <details className="account__details">
          <summary>How this account was verified</summary>
          {doc && <Evidence doc={doc} verifiedAt={a.verified_at ?? null} />}
          <p className="landlord__muted">{doc?.reason ?? a.reason}</p>
          <p className="account__caption">{a.caption}</p>
        </details>
      ) : (
        <>
          {doc ? (
            <CheckResult doc={doc} />
          ) : (
            <div className="own-check own-check--amber" role="status" aria-label="Ownership check result">
              <p className="own-check__title">
                <CircleAlert aria-hidden="true" />
                <span>{a.reason}</span>
              </p>
              {a.next_step && <p className="own-check__next">Next: {a.next_step}</p>}
            </div>
          )}
          {a.blocked_listings > 0 && (
            <p className="account__blocked">
              {plural(a.blocked_listings, "listing")} {a.blocked_listings === 1 ? "is" : "are"} blocked until you verify. They come to your
              approval queue as soon as you pass.
            </p>
          )}
          {doc && <Evidence doc={doc} verifiedAt={null} />}
          {!pending && <OwnershipForm key={userId} userId={userId} personaKey={personaKey} latest={doc} />}
          <p className="account__caption">{a.caption}</p>
        </>
      )}
    </section>
  );
}
