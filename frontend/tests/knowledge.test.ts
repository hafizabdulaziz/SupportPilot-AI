import test from 'node:test';
import assert from 'node:assert/strict';
import {
  archiveKnowledgeBase,
  canManageKnowledge,
  canReadKnowledge,
  createKnowledgeBase,
  deleteKnowledgeDocument,
  KnowledgeServiceError,
  listKnowledgeBases,
  listKnowledgeDocuments,
  reprocessKnowledgeDocument,
  searchKnowledge,
  updateKnowledgeBase,
  uploadKnowledgeDocument,
} from '../src/services/knowledgeService.ts';
import { createAuthApi } from '../src/auth/api.ts';
import type { AuthorizedRequest } from '../src/services/n8nService.ts';
import type {
  KnowledgeBaseListResponse,
  KnowledgeBaseOut,
  KnowledgeDocumentListResponse,
  KnowledgeDocumentOut,
  KnowledgeSearchResponse,
} from '../src/types.ts';

function makeRequest<T>(
  responder: (path: string, init?: RequestInit) => Promise<T>,
): { request: AuthorizedRequest; calls: { path: string; init?: RequestInit }[] } {
  const calls: { path: string; init?: RequestInit }[] = [];
  const request = (async (path: string, init?: RequestInit) => {
    calls.push({ path, init });
    return await responder(path, init);
  }) as AuthorizedRequest;
  return { request, calls };
}

const BASE: KnowledgeBaseOut = {
  id: 7,
  name: 'Policies',
  description: 'Company policies',
  is_enabled: true,
  is_archived: false,
  document_count: 1,
  ready_document_count: 1,
};

const DOCUMENT: KnowledgeDocumentOut = {
  id: 21,
  knowledge_base_id: 7,
  filename: 'policy.txt',
  content_type: 'text/plain',
  file_size: 120,
  status: 'completed',
  error_code: null,
  error_message: null,
  page_count: 1,
  chunk_count: 1,
  embedding_provider: 'hashing',
  embedding_model: 'supportpilot-hash-v1',
  embedding_dimension: 384,
};

const SEARCH_RESPONSE: KnowledgeSearchResponse = {
  query: 'refund',
  status: 'ok',
  knowledge_used: true,
  total: 1,
  results: [
    {
      chunk_id: 5,
      document_id: 21,
      knowledge_base_id: 7,
      knowledge_base_name: 'Policies',
      filename: 'policy.txt',
      page_number: 1,
      chunk_index: 0,
      section: 'Returns',
      score: 0.82,
      content: 'Refunds are processed within 30 days.',
    },
  ],
};

test('knowledge role capabilities match backend authorization boundaries', () => {
  assert.equal(canReadKnowledge('owner'), true);
  assert.equal(canReadKnowledge('admin'), true);
  assert.equal(canReadKnowledge('agent'), true);
  assert.equal(canReadKnowledge('analyst'), true);
  assert.equal(canReadKnowledge(undefined), false);

  assert.equal(canManageKnowledge('owner'), true);
  assert.equal(canManageKnowledge('admin'), true);
  assert.equal(canManageKnowledge('agent'), true);
  assert.equal(canManageKnowledge('analyst'), false);
  assert.equal(canManageKnowledge(undefined), false);
});

test('knowledge base CRUD uses tenant-scoped endpoints and safe payloads', async () => {
  const { request, calls } = makeRequest<KnowledgeBaseListResponse | KnowledgeBaseOut>(
    async (path) => {
      if (path.startsWith('/api/knowledge/bases?')) return { knowledge_bases: [BASE] };
      if (path === '/api/knowledge/bases' && calls.length === 1) return { knowledge_bases: [BASE] };
      if (path === '/api/knowledge/bases' && calls.length === 2) return BASE;
      if (path === '/api/knowledge/bases/7' && calls.length === 6) return BASE;
      return { ...BASE, name: 'Renamed', is_enabled: false, is_archived: true };
    },
  );

  const active = await listKnowledgeBases(request);
  const all = await listKnowledgeBases(request, { includeArchived: true });
  const created = await createKnowledgeBase(
    { name: '  Policies  ', description: '  Company policies  ' },
    request,
  );
  const updated = await updateKnowledgeBase(
    7,
    { name: ' Renamed ', description: '', is_enabled: false },
    request,
  );
  const archived = await archiveKnowledgeBase(7, request);

  assert.equal(active.length, 1);
  assert.equal(all.length, 1);
  assert.equal(created.id, 7);
  assert.equal(updated.name, 'Renamed');
  assert.equal(archived.is_archived, true);

  assert.equal(calls[0].path, '/api/knowledge/bases');
  assert.equal(calls[0].init?.method, 'GET');
  assert.equal(calls[1].path, '/api/knowledge/bases?include_archived=true');
  assert.equal(calls[2].path, '/api/knowledge/bases');
  assert.equal(calls[2].init?.method, 'POST');
  const createBody = JSON.parse(String(calls[2].init?.body));
  assert.deepEqual(createBody, { name: 'Policies', description: 'Company policies' });
  assert.equal('company_id' in createBody, false);

  assert.equal(calls[3].path, '/api/knowledge/bases/7');
  assert.equal(calls[3].init?.method, 'PUT');
  const updateBody = JSON.parse(String(calls[3].init?.body));
  assert.deepEqual(updateBody, { name: 'Renamed', description: '', is_enabled: false });
  assert.equal('company_id' in updateBody, false);

  assert.equal(calls[4].path, '/api/knowledge/bases/7');
  assert.equal(calls[4].init?.method, 'DELETE');
});

test('document inventory, upload, reprocess and delete call real APIs', async () => {
  const { request, calls } = makeRequest<
    KnowledgeDocumentListResponse | KnowledgeDocumentOut | { success: boolean }
  >(async (path, init) => {
    if (path.endsWith('/documents') && init?.method === 'GET') {
      return { documents: [DOCUMENT] };
    }
    if (path.endsWith('/documents') && init?.method === 'POST') return DOCUMENT;
    if (path.endsWith('/reprocess')) {
      return { ...DOCUMENT, status: 'failed', error_code: 'embedding_failed' };
    }
    return { success: true };
  });

  const docs = await listKnowledgeDocuments(7, request);
  const file = new File(['Refund policy guidance'], 'policy.txt', { type: 'text/plain' });
  const uploaded = await uploadKnowledgeDocument(7, file, request);
  const reprocessed = await reprocessKnowledgeDocument(21, request);
  await deleteKnowledgeDocument(21, request);

  assert.equal(docs.length, 1);
  assert.equal(uploaded.id, 21);
  assert.equal(reprocessed.status, 'failed');

  assert.equal(calls[0].path, '/api/knowledge/bases/7/documents');
  assert.equal(calls[0].init?.method, 'GET');

  assert.equal(calls[1].path, '/api/knowledge/bases/7/documents');
  assert.equal(calls[1].init?.method, 'POST');
  const form = calls[1].init?.body;
  assert.equal(form instanceof FormData, true);
  assert.equal((form as FormData).has('company_id'), false);
  const uploadedFile = (form as FormData).get('file');
  assert.equal(uploadedFile instanceof File, true);
  assert.equal((uploadedFile as File).name, 'policy.txt');

  assert.equal(calls[2].path, '/api/knowledge/documents/21/reprocess');
  assert.equal(calls[2].init?.method, 'POST');

  assert.equal(calls[3].path, '/api/knowledge/documents/21');
  assert.equal(calls[3].init?.method, 'DELETE');
});

test('knowledge search sends safe query payloads and never a company id', async () => {
  const { request, calls } = makeRequest<KnowledgeSearchResponse>(async () => ({
    ...SEARCH_RESPONSE,
  }));

  const payload = {
    query: '  refund  ',
    knowledge_base_ids: [7],
    top_k: 3,
    min_score: 0.3,
    company_id: 999,
  } as Parameters<typeof searchKnowledge>[0];
  const result = await searchKnowledge(payload, request);

  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, '/api/knowledge/search');
  assert.equal(calls[0].init?.method, 'POST');
  const body = JSON.parse(String(calls[0].init?.body));
  assert.deepEqual(body, {
    query: 'refund',
    knowledge_base_ids: [7],
    top_k: 3,
    min_score: 0.3,
  });
  assert.equal('company_id' in body, false);
  assert.equal(result.knowledge_used, true);
  assert.equal(result.results.length, 1);
  assert.equal(result.results[0].filename, 'policy.txt');
  assert.equal(result.results[0].knowledge_base_name, 'Policies');
  assert.equal(result.results[0].section, 'Returns');
});

test('api client does not force JSON content type on multipart uploads', async () => {
  let capturedHeaders: Headers | null = null;
  let capturedInit: RequestInit | undefined;
  const api = createAuthApi({
    baseUrl: 'http://localhost:8000',
    fetchImpl: async (_input, init) => {
      capturedInit = init;
      capturedHeaders = new Headers(init?.headers);
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });
  const form = new FormData();
  form.append('file', new File(['hello'], 'note.txt', { type: 'text/plain' }));
  await api.rawRequest('/api/knowledge/bases/1/documents', 'access-token', {
    method: 'POST',
    body: form,
  });

  assert.equal(capturedInit?.method, 'POST');
  assert.equal(capturedHeaders?.get('Authorization'), 'Bearer access-token');
  assert.equal(capturedHeaders?.has('Content-Type'), false);
  // JSON requests still receive the default JSON content type.
  await api.rawRequest('/api/knowledge/bases', 'access-token', {
    method: 'POST',
    body: JSON.stringify({ name: 'Policies' }),
  });
  const jsonHeaders = new Headers(capturedInit?.headers);
  assert.equal(jsonHeaders.get('Content-Type'), 'application/json');
});

test('knowledge service rejects blank input and wraps backend errors safely', async () => {
  const { request, calls } = makeRequest<never>(async () => {
    throw new Error('Request failed (403).');
  });

  await assert.rejects(
    () => searchKnowledge({ query: '   ' }, request),
    (error: unknown) =>
      error instanceof KnowledgeServiceError && error.message === 'Enter a search query.',
  );
  assert.equal(calls.length, 0);

  await assert.rejects(
    () => createKnowledgeBase({ name: '   ' }, request),
    (error: unknown) => error instanceof KnowledgeServiceError,
  );
  await assert.rejects(
    () => listKnowledgeBases(request),
    (error: unknown) =>
      error instanceof KnowledgeServiceError && error.message === 'Request failed (403).',
  );
  await assert.rejects(
    () => updateKnowledgeBase(7, { name: ' ' }, request),
    (error: unknown) => error instanceof KnowledgeServiceError,
  );
});
