import { ROLE_LABELS, type Role } from "../role";
import { AdminWindow } from "./Admin/AdminWindow";
import { PersonaCard } from "./PersonaCard";
import { SublessorWindow } from "./Sublessor/SublessorWindow";
import { SubletterWindow } from "./Subletter/SubletterWindow";

/** The body of one window (web/CLAUDE.md section 6). S4 builds the shell around it; S5 the
 * subletter window, S6 the sublessor window; the others' own controls arrive in S7 (landlord) and S8
 * (Demo Control). */
export function RoleWindow({ role, scenarioReady }: { role: Role; scenarioReady: boolean }) {
  if (role === "admin") return <AdminWindow scenarioReady={scenarioReady} />;
  if (!scenarioReady) return null;
  if (role === "subletter") return <SubletterWindow />;
  if (role === "sublessor") return <SublessorWindow />;
  return (
    <PersonaCard>
      <p className="persona__next">The {ROLE_LABELS[role].toLowerCase()} window&apos;s controls are being rebuilt in React.</p>
    </PersonaCard>
  );
}
