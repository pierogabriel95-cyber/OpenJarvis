const EMBEDDING_MODEL_PREFIXES = [
  'all-minilm',
  'bge-',
  'bge_',
  'e5-',
  'e5_',
  'gte-',
  'gte_',
  'jina-embeddings',
  'nomic-bert',
  'sentence-transformers',
];

export function isEmbedOnlyModel(modelId: string): boolean {
  const name = (modelId || '').trim().toLowerCase();
  const leaf = name.slice(name.lastIndexOf('/') + 1).split(':')[0];
  return (
    leaf.includes('embed') ||
    leaf.includes('minilm') ||
    EMBEDDING_MODEL_PREFIXES.some((prefix) => leaf.startsWith(prefix))
  );
}

// Direct cloud models (keys held by the server or the desktop app) live in the
// Cloud Models tab, not in /v1/models. Mirrors the bare-name prefixes of
// openjarvis.server.cloud_router.get_provider; GPT-OSS tags are local.
const DIRECT_CLOUD_PREFIXES = [
  'gpt-',
  'o1-',
  'o3-',
  'o4-',
  'chatgpt-',
  'claude-',
  'gemini-',
  'minimax-',
  'openrouter/',
  'atlascloud/',
];

export function isDirectCloudModel(modelId: string): boolean {
  const name = (modelId || '').trim().toLowerCase();
  if (name.startsWith('gpt-oss')) return false;
  return DIRECT_CLOUD_PREFIXES.some((prefix) => name.startsWith(prefix));
}
