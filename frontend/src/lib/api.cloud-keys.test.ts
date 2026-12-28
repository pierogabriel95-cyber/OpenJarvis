import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// In a browser (no Tauri), cloud keys live in the server's environment. The
// Cloud Models tab must learn which ones exist from the server, or it never
// shows cloud models even though the server can serve them.

const fetchMock = vi.fn<typeof fetch>();

class MemoryStorage {
  private store = new Map<string, string>();
  getItem(k: string): string | null {
    return this.store.has(k) ? (this.store.get(k) as string) : null;
  }
  setItem(k: string, v: string): void {
    this.store.set(k, String(v));
  }
  removeItem(k: string): void {
    this.store.delete(k);
  }
  clear(): void {
    this.store.clear();
  }
}

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv('VITE_SUPABASE_ANON_KEY', 'test-anon-key');
  fetchMock.mockReset();
  globalThis.fetch = fetchMock;
  (globalThis as unknown as { localStorage: MemoryStorage }).localStorage =
    new MemoryStorage();
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  (globalThis as unknown as { localStorage?: MemoryStorage }).localStorage =
    undefined;
});

describe('getCloudKeyStatus in the browser', () => {
  it('reads the key status from the server', async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify([
          { key: 'GEMINI_API_KEY', set: true },
          { key: 'OPENAI_API_KEY', set: false },
        ]),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    const { getCloudKeyStatus } = await import('./api');

    const status = await getCloudKeyStatus();

    expect(status).toEqual({ GEMINI_API_KEY: true, OPENAI_API_KEY: false });
    expect(String(fetchMock.mock.calls[0][0])).toContain('/v1/cloud/key-status');
  });

  it('falls back to no keys when the server lacks the endpoint', async () => {
    fetchMock.mockResolvedValue(new Response('Not Found', { status: 404 }));
    const { getCloudKeyStatus } = await import('./api');

    expect(await getCloudKeyStatus()).toEqual({});
  });

  it('falls back to no keys when the request fails', async () => {
    fetchMock.mockRejectedValue(new Error('offline'));
    const { getCloudKeyStatus } = await import('./api');

    expect(await getCloudKeyStatus()).toEqual({});
  });
});
