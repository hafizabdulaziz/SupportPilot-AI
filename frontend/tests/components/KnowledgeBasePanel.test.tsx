import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { KnowledgeBasePanel } from '../../src/components/KnowledgeBasePanel.tsx';
import type { AuthorizedRequest } from '../../src/services/n8nService.ts';
import type { KnowledgeBaseOut, KnowledgeDocumentOut } from '../../src/types.ts';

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

function requestFrom(handler: (path: string) => unknown): AuthorizedRequest {
  return (async (path: string) => handler(path)) as AuthorizedRequest;
}

describe('KnowledgeBasePanel', () => {
  it('hides management actions from read-only roles', async () => {
    const request = requestFrom(() => ({ knowledge_bases: [] }));
    render(
      <KnowledgeBasePanel open canManage={false} request={request} onClose={() => {}} />,
    );

    expect(await screen.findByText('No knowledge bases yet.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /New knowledge base/ })).toBeNull();
  });

  it('shows the management action for authorized roles', async () => {
    const request = requestFrom(() => ({ knowledge_bases: [] }));
    render(<KnowledgeBasePanel open canManage request={request} onClose={() => {}} />);

    expect(await screen.findByRole('button', { name: /New knowledge base/ })).toBeTruthy();
  });

  it('renders documents with their processing status', async () => {
    const request = requestFrom((path) =>
      path.includes('documents')
        ? { documents: [DOCUMENT] }
        : { knowledge_bases: [BASE] },
    );
    render(
      <KnowledgeBasePanel open canManage={false} request={request} onClose={() => {}} />,
    );

    expect(await screen.findByText('policy.txt')).toBeTruthy();
    expect(screen.getAllByText('completed').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Policies').length).toBeGreaterThan(0);
  });

  it('surfaces load failures safely', async () => {
    const request = requestFrom(() => {
      throw new Error('backend down');
    });
    render(
      <KnowledgeBasePanel open canManage={false} request={request} onClose={() => {}} />,
    );

    expect(await screen.findByText(/backend down/)).toBeTruthy();
  });
});
