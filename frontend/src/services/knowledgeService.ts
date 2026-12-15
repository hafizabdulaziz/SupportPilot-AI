import type {
  KnowledgeBaseCreateRequest,
  KnowledgeBaseListResponse,
  KnowledgeBaseOut,
  KnowledgeBaseUpdateRequest,
  KnowledgeDocumentListResponse,
  KnowledgeDocumentOut,
  KnowledgeSearchRequest,
  KnowledgeSearchResponse,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class KnowledgeServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'KnowledgeServiceError';
  }
}

/** Analysts have tenant read access; owner/admin/agent can manage knowledge. */
export function canReadKnowledge(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin' || role === 'agent' || role === 'analyst';
}

export function canManageKnowledge(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin' || role === 'agent';
}

function toServiceError(error: unknown, fallback: string): KnowledgeServiceError {
  if (error instanceof KnowledgeServiceError) return error;
  if (error instanceof Error && error.message) return new KnowledgeServiceError(error.message);
  return new KnowledgeServiceError(fallback);
}

/** Lists knowledge bases scoped to the authenticated company on the server. */
export async function listKnowledgeBases(
  request: AuthorizedRequest,
  options: { includeArchived?: boolean } = {},
): Promise<KnowledgeBaseOut[]> {
  try {
    const query = options.includeArchived ? '?include_archived=true' : '';
    const data = await request<KnowledgeBaseListResponse>(`/api/knowledge/bases${query}`, {
      method: 'GET',
    });
    return Array.isArray(data.knowledge_bases) ? data.knowledge_bases : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load knowledge bases.');
  }
}

export async function createKnowledgeBase(
  payload: KnowledgeBaseCreateRequest,
  request: AuthorizedRequest,
): Promise<KnowledgeBaseOut> {
  const name = payload.name.trim();
  if (!name) throw new KnowledgeServiceError('Knowledge base name is required.');
  const body: KnowledgeBaseCreateRequest = { name };
  if (payload.description !== undefined && payload.description.trim()) {
    body.description = payload.description.trim();
  }
  try {
    return await request<KnowledgeBaseOut>('/api/knowledge/bases', {
      method: 'POST',
      body: JSON.stringify(body),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not create the knowledge base.');
  }
}

export async function updateKnowledgeBase(
  knowledgeBaseId: number,
  payload: KnowledgeBaseUpdateRequest,
  request: AuthorizedRequest,
): Promise<KnowledgeBaseOut> {
  const body: KnowledgeBaseUpdateRequest = {};
  if (payload.name !== undefined) {
    const name = payload.name.trim();
    if (!name) throw new KnowledgeServiceError('Knowledge base name cannot be blank.');
    body.name = name;
  }
  if (payload.description !== undefined) {
    body.description = payload.description ? payload.description.trim() : '';
  }
  if (payload.is_enabled !== undefined) body.is_enabled = payload.is_enabled;
  try {
    return await request<KnowledgeBaseOut>(
      `/api/knowledge/bases/${encodeURIComponent(String(knowledgeBaseId))}`,
      {
        method: 'PUT',
        body: JSON.stringify(body),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update the knowledge base.');
  }
}

export async function archiveKnowledgeBase(
  knowledgeBaseId: number,
  request: AuthorizedRequest,
): Promise<KnowledgeBaseOut> {
  try {
    return await request<KnowledgeBaseOut>(
      `/api/knowledge/bases/${encodeURIComponent(String(knowledgeBaseId))}`,
      { method: 'DELETE' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not archive the knowledge base.');
  }
}

export async function listKnowledgeDocuments(
  knowledgeBaseId: number,
  request: AuthorizedRequest,
): Promise<KnowledgeDocumentOut[]> {
  try {
    const data = await request<KnowledgeDocumentListResponse>(
      `/api/knowledge/bases/${encodeURIComponent(String(knowledgeBaseId))}/documents`,
      { method: 'GET' },
    );
    return Array.isArray(data.documents) ? data.documents : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load knowledge documents.');
  }
}

/**
 * Uploads one document as multipart form data. The authenticated session
 * supplies tenant context; the browser never sends a company id.
 */
export async function uploadKnowledgeDocument(
  knowledgeBaseId: number,
  file: File,
  request: AuthorizedRequest,
): Promise<KnowledgeDocumentOut> {
  if (!file) throw new KnowledgeServiceError('Select a document to upload.');
  const form = new FormData();
  form.append('file', file, file.name);
  try {
    return await request<KnowledgeDocumentOut>(
      `/api/knowledge/bases/${encodeURIComponent(String(knowledgeBaseId))}/documents`,
      {
        method: 'POST',
        body: form,
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not upload the document.');
  }
}

export async function reprocessKnowledgeDocument(
  documentId: number,
  request: AuthorizedRequest,
): Promise<KnowledgeDocumentOut> {
  try {
    return await request<KnowledgeDocumentOut>(
      `/api/knowledge/documents/${encodeURIComponent(String(documentId))}/reprocess`,
      { method: 'POST' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not reprocess the document.');
  }
}

export async function deleteKnowledgeDocument(
  documentId: number,
  request: AuthorizedRequest,
): Promise<void> {
  try {
    await request<{ success: boolean }>(
      `/api/knowledge/documents/${encodeURIComponent(String(documentId))}`,
      { method: 'DELETE' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not delete the document.');
  }
}

/** Runs tenant-scoped retrieval testing; company id is never accepted or sent. */
export async function searchKnowledge(
  payload: KnowledgeSearchRequest,
  request: AuthorizedRequest,
): Promise<KnowledgeSearchResponse> {
  const query = payload.query.trim();
  if (!query) throw new KnowledgeServiceError('Enter a search query.');
  const body: KnowledgeSearchRequest = { query };
  if (payload.knowledge_base_ids && payload.knowledge_base_ids.length > 0) {
    body.knowledge_base_ids = payload.knowledge_base_ids.slice(0, 10);
  }
  if (payload.top_k !== undefined) body.top_k = payload.top_k;
  if (payload.min_score !== undefined) body.min_score = payload.min_score;
  try {
    const data = await request<KnowledgeSearchResponse>('/api/knowledge/search', {
      method: 'POST',
      body: JSON.stringify(body),
    });
    return {
      ...data,
      query: data.query || query,
      status: data.status || 'no_results',
      knowledge_used: Boolean(data.knowledge_used),
      results: Array.isArray(data.results) ? data.results : [],
      total: Number(data.total || 0),
    };
  } catch (error: unknown) {
    throw toServiceError(error, 'Knowledge search failed.');
  }
}
