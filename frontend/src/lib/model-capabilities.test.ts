import { describe, expect, it } from 'vitest';

import { isDirectCloudModel, isEmbedOnlyModel } from './model-capabilities';

describe('isEmbedOnlyModel', () => {
  it.each([
    'nomic-embed-text',
    'mxbai-embed-large',
    'text-embedding-3-small',
    'all-minilm:latest',
    'hf.co/BAAI/bge-m3:latest',
  ])('classifies %s as embedding-only', (modelId) => {
    expect(isEmbedOnlyModel(modelId)).toBe(true);
  });

  it.each(['qwen3.5:4b', 'codegemma:7b'])('keeps %s available for chat', (modelId) => {
    expect(isEmbedOnlyModel(modelId)).toBe(false);
  });
});

describe('isDirectCloudModel', () => {
  it.each(['gemini-3.5-flash', 'claude-sonnet-4-20250514', 'gpt-4o', 'openrouter/auto'])(
    'classifies %s as a direct cloud model',
    (modelId) => {
      expect(isDirectCloudModel(modelId)).toBe(true);
    },
  );

  it.each(['gpt-oss:20b', 'qwen3.5:4b', 'bigcode/starcoder2-15b'])(
    'keeps %s out of the cloud list',
    (modelId) => {
      expect(isDirectCloudModel(modelId)).toBe(false);
    },
  );
});
