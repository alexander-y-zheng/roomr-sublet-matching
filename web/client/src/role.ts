/** The four windows (web/CLAUDE.md section 4.2): the role comes from `?role=` in the URL. */
export const ROLES = ["subletter", "sublessor", "landlord", "admin"] as const;
export type Role = (typeof ROLES)[number];

export const ROLE_LABELS: Record<Role, string> = {
  subletter: "Subletter",
  sublessor: "Sublessor",
  landlord: "Landlord",
  admin: "Demo Control",
};

export function roleFromSearch(search: string): Role | null {
  const value = new URLSearchParams(search).get("role");
  return (ROLES as readonly string[]).includes(value ?? "") ? (value as Role) : null;
}
