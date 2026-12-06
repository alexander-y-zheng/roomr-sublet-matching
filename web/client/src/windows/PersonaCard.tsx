import { useQuery } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import type { ReactNode } from "react";
import { api, ApiError, keys } from "../api/client";
import { Avatar } from "../design/Avatar";
import { Badge, NotVerifiedBadge, SimulatedBadge, StatusBadge, SyntheticBadge, VerifiedBadge } from "../design/Badge";
import { Card } from "../design/Card";
import { Refusal } from "../design/Refusal";
import { useSession } from "../session/SessionProvider";
import "./PersonaCard.css";

/** The menu label's facts after the first name ("Mission Hill", "Northline Properties"), without
 * the menu's grouping tags. */
function subtitle(label: string | null, name: string): string {
  const parts = (label ?? "").split(" · ");
  const rest = parts[0] === name ? parts.slice(1) : parts;
  return rest.join(" · ").replace(/\s*\((background|audience profile)\)$/, "").replace(/^audience profile$/, "Audience profile");
}

/** Who this window acts as: the acting persona's own card (initials art, first name, school, the
 * synthetic and verification badges). A sign-up option names the form it opens. The role windows
 * (S5–S8) build their controls under it; `compact` keeps it short above a deck (S5: the card's match
 * % stays above the fold in a narrow window). */
export function PersonaCard({ children, compact = false }: { children?: ReactNode; compact?: boolean }) {
  const session = useSession();
  const userId = session?.userId ?? null;
  const user = useQuery({ queryKey: keys.user(userId ?? 0), queryFn: () => api.user(userId ?? 0), enabled: userId !== null });

  if (session?.failed && session.persona === null) {
    return <Refusal message="Couldn't load who this window can act as." nextStep="Check that the Roomr server is running, then reload the window." />;
  }
  if (!session || session.loading) return <Card aria-busy="true">Loading…</Card>;
  if (session.persona === null) {
    return <Card>No one to act as yet in this window. Load a scenario in the Demo Control window.</Card>;
  }
  if (userId === null) {
    return (
      <Card className="persona">
        <div className="persona__head">
          <span className="persona__new" aria-hidden="true">
            <UserPlus />
          </span>
          <div>
            <h1 className="persona__name">{session.label?.replace(/^＋\s*/, "")}</h1>
            <p className="persona__line">This option opens a form.</p>
          </div>
        </div>
        {children}
      </Card>
    );
  }
  if (user.isError) {
    const gone = user.error instanceof ApiError && user.error.status === 404;
    return (
      <Refusal
        message={gone ? "That profile no longer exists." : "Couldn't load this profile."}
        nextStep={gone ? "Pick another one under Acting as." : "Reload the window."}
      />
    );
  }
  const u = user.data;
  if (!u) return <Card aria-busy="true">Loading…</Card>;
  const student = u.role === "subletter" || u.role === "sublessor";
  return (
    <Card className={compact ? "persona persona--compact" : "persona"}>
      <div className="persona__head">
        <Avatar name={u.name} size={compact ? "md" : "lg"} />
        <div className="persona__who">
          <h1 className="persona__name">{u.name}</h1>
          <p className="persona__line">{u.school ?? subtitle(session.label, u.name)}</p>
          <div className="persona__badges">
            <SyntheticBadge />
            {u.is_audience && <Badge tone="sky">Audience profile</Badge>}
            {student &&
              (u.verified ? (
                <VerifiedBadge>School email verified</VerifiedBadge>
              ) : u.locked ? (
                <NotVerifiedBadge />
              ) : (
                <StatusBadge status="unverified" label="Not verified" />
              ))}
            {student && !u.verified && <SimulatedBadge />}
          </div>
        </div>
      </div>
      {children}
    </Card>
  );
}
