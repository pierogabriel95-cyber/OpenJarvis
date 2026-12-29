// `jarvis phone pair` shows a QR code with a link that ends in `#pair=<key>`.
// Keep that key in the settings, and take it out of the address and the history.
// The part after `#` is never sent to the server.

const SETTINGS_KEY = 'openjarvis-settings';

export const pairingKey = (hash: string): string | null => {
  const raw = new URLSearchParams(hash.replace(/^#/, '')).get('pair');
  // It goes into an HTTP header: printable ASCII only.
  return raw && /^[\x21-\x7e]{16,512}$/.test(raw) ? raw : null;
};

export const applyPairing = (): boolean => {
  if (!window.location.hash.startsWith('#pair=')) return false;
  const key = pairingKey(window.location.hash);
  window.history.replaceState(null, '', window.location.pathname + window.location.search);
  if (!key) return false;
  let settings: Record<string, unknown> = {};
  try {
    settings = JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}') || {};
  } catch { /* unreadable settings: start again */ }
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify({ ...settings, apiKey: key }));
  } catch {
    return false;
  }
  return true;
};

if (typeof window !== 'undefined') applyPairing();
