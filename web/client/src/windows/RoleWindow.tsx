import { ROLE_LABELS, type Role } from "../role";
import { AdminWindow } from "./Admin/AdminWindow";
import { PersonaCard } from "./PersonaCard";

/** The body of one window (web/CLAUDE.md section 6). S4 builds the shell around it; the windows'
 * own controls arrive in S5 (subletter), S6 (sublessor), S7 (landlord) and S8 (Demo Control). */
export function RoleWindow({ role, scenarioReady }: { role: Role; scenarioReady: boolean }) {
  if (role === "admin") return <AdminWindow scenarioReady={scenarioReady} />;
  if (!scenarioReady) return null;
  return (
    <PersonaCard>
      <p className="persona__next">The {ROLE_LABELS[role].toLowerCase()} window&apos;s controls are being rebuilt in React.</p>
    </PersonaCard>
  );
}
