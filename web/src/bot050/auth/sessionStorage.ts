const TOKEN = "bot050:access_token";
const BASE = "bot050:api_base_url";
const USER = "bot050:username";

export interface PersistedSession {
  apiBaseUrl: string;
  accessToken: string;
  username: string;
}

export function readPersistedSession(): PersistedSession | null {
  try {
    const accessToken = sessionStorage.getItem(TOKEN);
    const apiBaseUrl = sessionStorage.getItem(BASE);
    const username = sessionStorage.getItem(USER);
    if (!accessToken || !apiBaseUrl) return null;
    return {
      accessToken,
      apiBaseUrl,
      username: username ?? "",
    };
  } catch {
    return null;
  }
}

export function writePersistedSession(s: PersistedSession): void {
  sessionStorage.setItem(TOKEN, s.accessToken);
  sessionStorage.setItem(BASE, s.apiBaseUrl.replace(/\/+$/, ""));
  sessionStorage.setItem(USER, s.username);
}

export function clearPersistedSession(): void {
  sessionStorage.removeItem(TOKEN);
  sessionStorage.removeItem(BASE);
  sessionStorage.removeItem(USER);
}

export function hasPersistedSession(): boolean {
  return readPersistedSession() !== null;
}
