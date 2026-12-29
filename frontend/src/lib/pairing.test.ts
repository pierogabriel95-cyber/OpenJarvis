import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { applyPairing, pairingKey } from './pairing';

const KEY = 'oj_sk_abcdefghijklmnop';

describe('pairing link', () => {
  // The tests run without a DOM: a location, a history and a storage are enough.
  beforeEach(() => {
    const location = new URL('http://localhost/');
    const kept = new Map<string, string>();
    vi.stubGlobal('window', {
      location,
      history: {
        replaceState: (_state: unknown, _title: string, url: string) => {
          location.href = new URL(url, location.origin).href;
        },
      },
    });
    vi.stubGlobal('localStorage', {
      getItem: (name: string) => kept.get(name) ?? null,
      setItem: (name: string, value: string) => void kept.set(name, value),
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('keeps the key, the other settings, and cleans the address', () => {
    localStorage.setItem('openjarvis-settings', JSON.stringify({ theme: 'dark' }));
    window.history.replaceState(null, '', `/chat?x=1#pair=${KEY}`);
    expect(applyPairing()).toBe(true);
    expect(JSON.parse(localStorage.getItem('openjarvis-settings')!)).toEqual({ theme: 'dark', apiKey: KEY });
    expect(window.location.href).toMatch(/\/chat\?x=1$/);
  });

  it('ignores other addresses and unusable keys', () => {
    window.history.replaceState(null, '', '/#section');
    expect(applyPairing()).toBe(false);
    expect(window.location.hash).toBe('#section');
    window.history.replaceState(null, '', '/#pair=short');
    expect(applyPairing()).toBe(false);
    expect(window.location.hash).toBe('');
    expect(localStorage.getItem('openjarvis-settings')).toBeNull();
    expect(pairingKey(`#pair=${KEY}%0A`)).toBeNull();
  });
});
