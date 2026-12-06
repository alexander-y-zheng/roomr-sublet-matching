import { AdminWindow } from "./Admin/AdminWindow";
import { LandlordWindow } from "./Landlord/LandlordWindow";
import { SublessorWindow } from "./Sublessor/SublessorWindow";
import { SubletterWindow } from "./Subletter/SubletterWindow";
import type { Role } from "../role";

/** The body of one window (web/CLAUDE.md section 6). S4 builds the shell around it; S5 the
 * subletter window, S6 the sublessor window, S7 the landlord window; Demo Control's own controls
 * arrive in S8. */
export function RoleWindow({ role, scenarioReady }: { role: Role; scenarioReady: boolean }) {
  if (role === "admin") return <AdminWindow scenarioReady={scenarioReady} />;
  if (!scenarioReady) return null;
  if (role === "subletter") return <SubletterWindow />;
  if (role === "sublessor") return <SublessorWindow />;
  return <LandlordWindow />;
}
