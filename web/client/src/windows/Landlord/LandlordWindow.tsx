import { useQuery } from "@tanstack/react-query";
import { api, ApiError, keys } from "../../api/client";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { useSession } from "../../session/SessionProvider";
import { PersonaCard } from "../PersonaCard";
import { AccountPanel } from "./AccountPanel";
import { Queue } from "./Queue";
import { Units } from "./Units";
import "../shared.css";
import "./Landlord.css";

/** A landlord's account panel, approval queue and units. Everything shown comes from `core/` through
 * the API; every decision is one service call. */
function Home({ userId, personaKey }: { userId: number; personaKey: string | null }) {
  const account = useQuery({ queryKey: keys.landlordAccount(userId), queryFn: () => api.landlordAccount(userId) });
  const queue = useQuery({ queryKey: keys.landlordQueue(userId), queryFn: () => api.landlordQueue(userId) });
  const units = useQuery({ queryKey: keys.landlordUnits(userId), queryFn: () => api.landlordUnits(userId) });
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });

  if (account.isError || queue.isError || units.isError) {
    const gone = [account.error, queue.error, units.error].some((e) => e instanceof ApiError && e.status === 404);
    return (
      <Refusal
        message={gone ? "That landlord account no longer exists." : "Couldn't load this landlord's account."}
        nextStep={gone ? "Pick another one under Acting as." : "Reload the window."}
      />
    );
  }
  if (!account.data || !queue.data || !units.data) return <Card aria-busy="true">Loading…</Card>;
  const noReasons = options.isError ? (
    <Refusal message="Couldn't load the reasons to reject." nextStep="Reload the window before rejecting a request." />
  ) : null;
  return (
    <>
      <Card className="landlord__card">
        <AccountPanel account={account.data} userId={userId} personaKey={personaKey} />
      </Card>
      {noReasons}
      <Queue items={queue.data} landlordUserId={userId} reasons={options.data?.landlord_reject_reasons ?? []} verified={account.data.verified} />
      <Card className="landlord__card">
        <Units units={units.data} />
      </Card>
    </>
  );
}

/**
 * The landlord window (web/CLAUDE.md 6.4, root 14.4): the account panel with its ownership evidence
 * or the **Verify ownership** form (R-TRUST-04; L1b, F6, F12), the approval queue with its two kinds
 * of item (L1, L12, F2, F3, F8), and the units with their deals. It follows the other windows through
 * the live stream: a new listing or subletter to approve appears within about 2 s.
 */
export function LandlordWindow() {
  const session = useSession();
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  const userId = session?.userId ?? null;
  const user = useQuery({ queryKey: keys.user(userId ?? 0), queryFn: () => api.user(userId ?? 0), enabled: userId !== null });
  const generation = health.data?.top?.generation ?? "";
  if (!session) return null;
  const u = user.data;
  const ready = userId !== null && u && u.id === userId && u.role === "landlord";
  return (
    <div className="landlord">
      <PersonaCard compact />
      {ready ? (
        <Home key={`${generation}:${u.id}`} userId={u.id} personaKey={u.persona_key} />
      ) : userId !== null && !user.isError ? (
        <Card aria-busy="true">Loading…</Card>
      ) : null}
    </div>
  );
}
