/** A small, stable string hash (FNV-1a, 32 bit) for picking decorative colors: the same name
 * always gets the same gradient or avatar color, in every window and after every reload. Never
 * used for anything that matters (the server assigns photos with SHA-256, R-IMG-01). */
export function stableHash(text: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

export function pick<T>(list: readonly T[], key: string): T {
  const item = list[stableHash(key) % list.length];
  if (item === undefined) throw new Error("pick() needs a non-empty list");
  return item;
}
