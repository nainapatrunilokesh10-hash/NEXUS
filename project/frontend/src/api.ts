import type {
  BatchUploadResponse,
  CrossPaperComparisonResponse,
  DNACompareResponse,
  EvidenceAskResponse,
  EvidenceListResponse,
  GraphNeighborhoodResponse,
  HealthResponse,
  KnowledgeGraphResponse,
  OpportunityDiscoveryResponse,
  PaperAnalysisResponse,
  PaperDetail,
  PaperSummary,
  SemanticSearchResponse,
  SuggestionListResponse,
  TokenResponse,
  UserResponse,
} from './types';

const TOKEN_KEY = 'nexus_access_token';
const API_BASE = '/api/v1';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = 'api_error') {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  auth = true,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (auth) {
    const token = getStoredToken();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!res.ok) {
    const errPayload = (data as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(
      errPayload?.message || `Request failed with status ${res.status}.`,
      res.status,
      errPayload?.code || `http_${res.status}`,
    );
  }

  return data as T;
}

export const api = {
  health: () => request<HealthResponse>('/health', {}, false),

  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    institution?: string;
  }) =>
    request<TokenResponse>(
      '/auth/register',
      { method: 'POST', body: JSON.stringify(payload) },
      false,
    ),

  login: (email: string, password: string) =>
    request<TokenResponse>(
      '/auth/login',
      { method: 'POST', body: JSON.stringify({ email, password }) },
      false,
    ),

  me: () => request<UserResponse>('/auth/me'),

  listPapers: (search = '', status = '') => {
    const qs = new URLSearchParams();
    if (search.trim()) qs.set('search', search.trim());
    if (status.trim()) qs.set('status', status.trim());
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<{ total: number; items: PaperSummary[] }>(`/papers${suffix}`);
  },

  loadDemoPapers: () =>
    request<{
      created_count: number;
      skipped_count: number;
      paper_ids: number[];
      message: string;
    }>('/papers/load-demo', { method: 'POST' }),

  exportReport: async (format: 'json' | 'markdown') => {
    const token = getStoredToken();
    const headers = new Headers();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const res = await fetch(`${API_BASE}/export/report?format=${format}`, { headers });
    if (!res.ok) throw new ApiError(`Export failed with status ${res.status}.`, res.status);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = format === 'json' ? 'nexus-report.json' : 'nexus-report.md';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },

  uploadPapers: (files: FileList | File[]) => {
    const form = new FormData();
    Array.from(files).forEach((file) => form.append('files', file));
    return request<BatchUploadResponse>('/papers/upload', { method: 'POST', body: form });
  },

  getPaper: (paperId: number) => request<PaperDetail>(`/papers/${paperId}`),

  reprocessPaper: (paperId: number) =>
    request<PaperDetail>(`/papers/${paperId}/reprocess`, { method: 'POST' }),

  deletePaper: (paperId: number) =>
    request<{ deleted_paper_id: number; filename: string; file_removed: boolean }>(
      `/papers/${paperId}`,
      { method: 'DELETE' },
    ),

  analyzePaper: (paperId: number) =>
    request<PaperAnalysisResponse>(`/papers/${paperId}/analyze`, { method: 'POST' }),

  analyzeAllPapers: () =>
    request<{
      processed_count: number;
      llm_count: number;
      heuristic_count: number;
      skipped_count: number;
      paper_ids: number[];
    }>('/papers/analyze-all', { method: 'POST' }),

  getPaperAnalysis: (paperId: number) =>
    request<PaperAnalysisResponse>(`/papers/${paperId}/analysis`),

  compareDna: (paperIds: number[]) =>
    request<DNACompareResponse>('/dna/compare', {
      method: 'POST',
      body: JSON.stringify({ paper_ids: paperIds }),
    }),

  runEmbeddings: () =>
    request<{
      backend: string;
      papers_embedded: number;
      relationships_created: number;
      vector_dimension: number;
      paper_ids: number[];
    }>('/analysis/embeddings', { method: 'POST' }),

  compareCorpus: (paperIds?: number[]) => {
    const qs = paperIds && paperIds.length > 0 ? `?paper_ids=${paperIds.join(',')}` : '';
    return request<CrossPaperComparisonResponse>(`/analysis/compare${qs}`);
  },

  search: (query: string, topK = 10) =>
    request<SemanticSearchResponse>(
      `/search?q=${encodeURIComponent(query)}&top_k=${topK}`,
    ),

  listEvidence: (params: {
    paperId?: number;
    fieldName?: string;
    epistemicType?: string;
    search?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params.paperId) qs.set('paper_id', String(params.paperId));
    if (params.fieldName) qs.set('field_name', params.fieldName);
    if (params.epistemicType) qs.set('epistemic_type', params.epistemicType);
    if (params.search?.trim()) qs.set('search', params.search.trim());
    qs.set('limit', '100');
    return request<EvidenceListResponse>(`/evidence?${qs.toString()}`);
  },

  askEvidence: (question: string, topK = 5) =>
    request<EvidenceAskResponse>('/evidence/ask', {
      method: 'POST',
      body: JSON.stringify({ question, top_k: topK }),
    }),

  discoverOpportunities: () =>
    request<OpportunityDiscoveryResponse>('/opportunities/discover', { method: 'POST' }),

  listOpportunities: () => request<OpportunityDiscoveryResponse>('/opportunities'),

  getGraph: (includeEntities = true, relationshipTypes = '') => {
    const qs = new URLSearchParams({ include_entities: String(includeEntities) });
    if (relationshipTypes.trim()) qs.set('relationship_types', relationshipTypes.trim());
    return request<KnowledgeGraphResponse>(`/graph?${qs.toString()}`);
  },

  rebuildGraph: () => request<KnowledgeGraphResponse>('/graph/rebuild', { method: 'POST' }),

  getNodeNeighborhood: (nodeId: string) =>
    request<GraphNeighborhoodResponse>(`/graph/nodes/${encodeURIComponent(nodeId)}`),

  generateSuggestions: () =>
    request<SuggestionListResponse>('/suggestions/generate', { method: 'POST' }),

  listSuggestions: () => request<SuggestionListResponse>('/suggestions'),
};
