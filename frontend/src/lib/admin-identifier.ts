function normalize(value: string) {
  return value.trim().toLowerCase();
}

/**
 * The admin gate accepts either the configured username or the configured
 * email in the single identifier field. An unconfigured email is ignored so a
 * missing ADMIN_EMAIL never blocks the username.
 */
export function identifierMatches(input: string, username: string, email: string) {
  const given = normalize(input);
  if (!given) return false;
  if (username && given === normalize(username)) return true;
  if (email && given === normalize(email)) return true;
  return false;
}

export function adminCredentialsConfigured(username: string, email: string, password: string) {
  return Boolean(password && (username.trim() || email.trim()));
}
