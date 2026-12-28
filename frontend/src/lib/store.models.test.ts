import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { ModelInfo } from '../types';

class MemoryStorage {
  private store = new Map<string, string>();

  getItem(key: string): string | null {
    return this.store.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.store.set(key, String(value));
  }
}

const model = (id: string): ModelInfo => ({
  id,
  object: 'model',
  created: 0,
  owned_by: 'openjarvis',
});

beforeEach(() => {
  vi.resetModules();
  (globalThis as unknown as { localStorage: MemoryStorage }).localStorage =
    new MemoryStorage();
});

afterEach(() => {
  (globalThis as unknown as { localStorage?: MemoryStorage }).localStorage =
    undefined;
});

describe('setModels', () => {
  it('does not select an embedding-only model', async () => {
    const { useAppStore } = await import('./store');

    useAppStore.getState().setModels([model('nomic-embed-text')]);

    expect(useAppStore.getState().selectedModel).toBe('');
  });

  it('clears a missing selection when no chat fallback exists', async () => {
    const { useAppStore } = await import('./store');
    useAppStore.getState().setSelectedModel('deleted-chat-model');

    useAppStore.getState().setModels([model('nomic-embed-text')]);

    expect(useAppStore.getState().selectedModel).toBe('');
  });

  it('replaces an embedding selection with an available chat model', async () => {
    const { useAppStore } = await import('./store');
    useAppStore.getState().setSelectedModel('all-minilm:latest');

    useAppStore.getState().setModels([
      model('all-minilm:latest'),
      model('qwen3.5:4b'),
    ]);

    expect(useAppStore.getState().selectedModel).toBe('qwen3.5:4b');
  });

  it('keeps a direct cloud model selected though /v1/models omits it', async () => {
    const { useAppStore } = await import('./store');
    useAppStore.getState().setSelectedModel('gemini-3.5-flash');

    useAppStore.getState().setModels([model('bigcode/starcoder2-15b')]);

    expect(useAppStore.getState().selectedModel).toBe('gemini-3.5-flash');
  });

  it('adopts the server default cloud model when nothing is selected', async () => {
    const { useAppStore } = await import('./store');

    useAppStore.getState().setModels([]);
    useAppStore.getState().setModelsLoading(false);
    useAppStore
      .getState()
      .setServerInfo({ model: 'gemini-3.5-flash', engine: 'cloud', agent: null });

    expect(useAppStore.getState().selectedModel).toBe('gemini-3.5-flash');
  });

  it('keeps a chosen model when server info arrives', async () => {
    const { useAppStore } = await import('./store');
    useAppStore.getState().setSelectedModel('qwen3.5:4b');

    useAppStore
      .getState()
      .setServerInfo({ model: 'gemini-3.5-flash', engine: 'cloud', agent: null });

    expect(useAppStore.getState().selectedModel).toBe('qwen3.5:4b');
  });

  it('falls back to the server cloud default when a stale selection is cleared', async () => {
    const { useAppStore } = await import('./store');
    useAppStore.getState().setSelectedModel('bigcode/starcoder2-15b');
    useAppStore
      .getState()
      .setServerInfo({ model: 'gemini-3.1-flash-lite', engine: 'multi', agent: null });

    useAppStore.getState().setModels([]);

    expect(useAppStore.getState().selectedModel).toBe('gemini-3.1-flash-lite');
  });

  it('prefers a local model when server info arrives before the model list', async () => {
    const { useAppStore } = await import('./store');
    useAppStore
      .getState()
      .setServerInfo({ model: 'gemini-3.5-flash', engine: 'multi', agent: null });

    useAppStore.getState().setModels([model('qwen3.5:4b')]);
    useAppStore.getState().setModelsLoading(false);

    expect(useAppStore.getState().selectedModel).toBe('qwen3.5:4b');
  });

  it('adopts the server cloud default when the model list fails to load', async () => {
    const { useAppStore } = await import('./store');
    useAppStore
      .getState()
      .setServerInfo({ model: 'gemini-3.5-flash', engine: 'cloud', agent: null });

    useAppStore.getState().setModelsLoading(false);

    expect(useAppStore.getState().selectedModel).toBe('gemini-3.5-flash');
  });
});
