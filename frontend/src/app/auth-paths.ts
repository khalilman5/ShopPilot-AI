/** Where to go after login: only an address inside the application (never another site). */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/app") && !next.startsWith("//") ? next : "/app";
}

/** Login address that brings the user back to `from` once connected. */
export function loginPath(from: string): string {
  return `/connexion?next=${encodeURIComponent(from)}`;
}
