import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  BookOpen,
  CheckCircle2,
  Database,
  FileText,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  RotateCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import type {
  KnowledgeBaseOut,
  KnowledgeDocumentOut,
  KnowledgeSearchResponse,
} from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  archiveKnowledgeBase,
  createKnowledgeBase,
  deleteKnowledgeDocument,
  KnowledgeServiceError,
  listKnowledgeBases,
  listKnowledgeDocuments,
  reprocessKnowledgeDocument,
  searchKnowledge,
  updateKnowledgeBase,
  uploadKnowledgeDocument,
} from '../services/knowledgeService';

interface KnowledgeBasePanelProps {
  open: boolean;
  canManage: boolean;
  request: AuthorizedRequest;
  onClose: () => void;
  /** Render as an in-shell module page instead of a modal overlay. */
  inline?: boolean;
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof KnowledgeServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function statusStyles(status: string): string {
  if (status === 'completed') {
    return 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300';
  }
  if (status === 'failed') {
    return 'border-rose-500/25 bg-rose-500/10 text-rose-300';
  }
  return 'border-amber-500/25 bg-amber-500/10 text-amber-300';
}

function searchStatusMessage(status: string): string {
  if (status === 'no_knowledge') {
    return 'No ready documents are available in the selected knowledge scope.';
  }
  if (status === 'model_mismatch') {
    return 'Stored embeddings use a different provider or model than the active configuration. Reprocess the affected documents with the current embedding model before searching.';
  }
  if (status === 'no_results') {
    return 'No matching knowledge was found above the score threshold. Try broader wording or another knowledge base.';
  }
  return 'No matching knowledge was found.';
}

const fieldClass =
  'w-full rounded-lg border border-ink-700 bg-ink-950/70 px-3 py-2 text-xs text-ink-100 outline-none placeholder:text-ink-500 focus:border-brand-400 disabled:opacity-60';

export const KnowledgeBasePanel: React.FC<KnowledgeBasePanelProps> = ({
  open,
  canManage,
  request,
  onClose,
  inline = false,
}) => {
  const [activeTab, setActiveTab] = useState<'bases' | 'search'>('bases');
  const [bases, setBases] = useState<KnowledgeBaseOut[]>([]);
  const [basesLoading, setBasesLoading] = useState(false);
  const [basesError, setBasesError] = useState<string | null>(null);
  const [selectedBaseId, setSelectedBaseId] = useState<number | null>(null);
  const [baseActionMessage, setBaseActionMessage] = useState<string | null>(null);
  const [baseActionError, setBaseActionError] = useState<string | null>(null);
  const [busyBaseId, setBusyBaseId] = useState<number | null>(null);

  const [formMode, setFormMode] = useState<'create' | 'edit' | null>(null);
  const [formName, setFormName] = useState('');
  const [formDescription, setFormDescription] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [isSavingBase, setIsSavingBase] = useState(false);

  const [documents, setDocuments] = useState<KnowledgeDocumentOut[]>([]);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docsError, setDocsError] = useState<string | null>(null);
  const [docsMessage, setDocsMessage] = useState<string | null>(null);
  const [docsMessageKind, setDocsMessageKind] = useState<'success' | 'error'>('success');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [docActionId, setDocActionId] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [searchQuery, setSearchQuery] = useState('');
  const [searchScope, setSearchScope] = useState('');
  const [searchTopK, setSearchTopK] = useState(5);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchResponse, setSearchResponse] = useState<KnowledgeSearchResponse | null>(null);

  const refreshBases = async (selectId?: number | null) => {
    setBasesLoading(true);
    setBasesError(null);
    try {
      const loaded = await listKnowledgeBases(request);
      setBases(loaded);
      setSelectedBaseId((current) => {
        const preferred = selectId !== undefined ? selectId : current;
        if (preferred !== null && preferred !== undefined) {
          const found = loaded.find((item) => item.id === preferred);
          if (found) return found.id;
        }
        return loaded.length > 0 ? loaded[0].id : null;
      });
      setSearchScope((current) => {
        if (current && !loaded.some((item) => String(item.id) === current)) return '';
        return current;
      });
    } catch (error: unknown) {
      setBasesError(errorMessage(error, 'Could not load knowledge bases.'));
    } finally {
      setBasesLoading(false);
    }
  };

  const loadDocuments = async (baseId: number) => {
    setDocsLoading(true);
    setDocsError(null);
    try {
      const loaded = await listKnowledgeDocuments(baseId, request);
      setDocuments(loaded);
    } catch (error: unknown) {
      setDocuments([]);
      setDocsError(errorMessage(error, 'Could not load documents.'));
    } finally {
      setDocsLoading(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    setActiveTab('bases');
    setFormMode(null);
    setBaseActionError(null);
    setBaseActionMessage(null);
    setDocsError(null);
    setDocsMessage(null);
    setSearchError(null);
    setSearchResponse(null);
    void refreshBases();
    // Intentionally reload only when the panel opens; request is session-scoped.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!open || selectedBaseId === null) {
      setDocuments([]);
      return;
    }
    void loadDocuments(selectedBaseId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, selectedBaseId]);

  if (!open) return null;

  const selectedBase = bases.find((item) => item.id === selectedBaseId) || null;

  const openCreateForm = () => {
    setFormMode('create');
    setFormName('');
    setFormDescription('');
    setFormError(null);
    setBaseActionError(null);
    setBaseActionMessage(null);
  };

  const openEditForm = (base: KnowledgeBaseOut) => {
    setFormMode('edit');
    setFormName(base.name);
    setFormDescription(base.description || '');
    setFormError(null);
    setBaseActionError(null);
    setBaseActionMessage(null);
  };

  const handleSaveBase = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!canManage || isSavingBase) return;
    const name = formName.trim();
    if (!name) {
      setFormError('Knowledge base name is required.');
      return;
    }
    setIsSavingBase(true);
    setFormError(null);
    setBaseActionMessage(null);
    try {
      if (formMode === 'edit' && selectedBase) {
        await updateKnowledgeBase(
          selectedBase.id,
          { name, description: formDescription },
          request,
        );
        setFormMode(null);
        setBaseActionMessage('Knowledge base updated.');
        await refreshBases(selectedBase.id);
      } else {
        const created = await createKnowledgeBase(
          { name, description: formDescription },
          request,
        );
        setFormMode(null);
        setBaseActionMessage('Knowledge base created.');
        await refreshBases(created.id);
      }
    } catch (error: unknown) {
      setFormError(errorMessage(error, 'Could not save the knowledge base.'));
    } finally {
      setIsSavingBase(false);
    }
  };

  const handleToggleEnabled = async (base: KnowledgeBaseOut) => {
    if (!canManage) return;
    setBusyBaseId(base.id);
    setBaseActionError(null);
    setBaseActionMessage(null);
    try {
      const updated = await updateKnowledgeBase(
        base.id,
        { is_enabled: !base.is_enabled },
        request,
      );
      setBases((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setBaseActionMessage(
        updated.is_enabled
          ? `"${updated.name}" is now enabled for agent retrieval.`
          : `"${updated.name}" is now disabled for agent retrieval.`,
      );
    } catch (error: unknown) {
      setBaseActionError(errorMessage(error, 'Could not update the knowledge base.'));
    } finally {
      setBusyBaseId(null);
    }
  };

  const handleArchiveBase = async (base: KnowledgeBaseOut) => {
    if (!canManage) return;
    if (
      !window.confirm(
        `Archive "${base.name}"? It will stop appearing in retrieval and agent responses.`,
      )
    ) {
      return;
    }
    setBusyBaseId(base.id);
    setBaseActionError(null);
    setBaseActionMessage(null);
    try {
      await archiveKnowledgeBase(base.id, request);
      setBaseActionMessage('Knowledge base archived.');
      setFormMode(null);
      await refreshBases(null);
    } catch (error: unknown) {
      setBaseActionError(errorMessage(error, 'Could not archive the knowledge base.'));
    } finally {
      setBusyBaseId(null);
    }
  };

  const handleUpload = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!canManage || !selectedBase || !selectedFile || isUploading) return;
    setIsUploading(true);
    setDocsError(null);
    setDocsMessage(null);
    try {
      const uploaded = await uploadKnowledgeDocument(selectedBase.id, selectedFile, request);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await Promise.all([loadDocuments(selectedBase.id), refreshBases(selectedBase.id)]);
      if (uploaded.status === 'failed') {
        setDocsMessageKind('error');
        setDocsMessage(
          `Uploaded "${uploaded.filename}" but processing failed: ${
            uploaded.error_message || uploaded.error_code || 'Unknown processing error.'
          }`,
        );
      } else {
        setDocsMessageKind('success');
        setDocsMessage(
          `Indexed "${uploaded.filename}" (${uploaded.chunk_count} chunk${
            uploaded.chunk_count === 1 ? '' : 's'
          }).`,
        );
      }
    } catch (error: unknown) {
      setDocsMessageKind('error');
      setDocsMessage(errorMessage(error, 'Could not upload the document.'));
    } finally {
      setIsUploading(false);
    }
  };

  const handleReprocess = async (doc: KnowledgeDocumentOut) => {
    if (!canManage) return;
    setDocActionId(doc.id);
    setDocsMessage(null);
    try {
      const updated = await reprocessKnowledgeDocument(doc.id, request);
      await Promise.all([loadDocuments(doc.knowledge_base_id), refreshBases(doc.knowledge_base_id)]);
      if (updated.status === 'failed') {
        setDocsMessageKind('error');
        setDocsMessage(
          `Reprocessing failed for "${updated.filename}": ${
            updated.error_message || updated.error_code || 'Unknown processing error.'
          }`,
        );
      } else {
        setDocsMessageKind('success');
        setDocsMessage(
          `Reprocessed "${updated.filename}" (${updated.chunk_count} chunk${
            updated.chunk_count === 1 ? '' : 's'
          }).`,
        );
      }
    } catch (error: unknown) {
      setDocsMessageKind('error');
      setDocsMessage(errorMessage(error, 'Could not reprocess the document.'));
    } finally {
      setDocActionId(null);
    }
  };

  const handleDeleteDocument = async (doc: KnowledgeDocumentOut) => {
    if (!canManage) return;
    if (
      !window.confirm(
        `Delete "${doc.filename}" from this knowledge base? Its indexed chunks and stored file will be removed.`,
      )
    ) {
      return;
    }
    setDocActionId(doc.id);
    setDocsMessage(null);
    try {
      await deleteKnowledgeDocument(doc.id, request);
      await Promise.all([loadDocuments(doc.knowledge_base_id), refreshBases(doc.knowledge_base_id)]);
      setDocsMessageKind('success');
      setDocsMessage(`Deleted "${doc.filename}".`);
    } catch (error: unknown) {
      setDocsMessageKind('error');
      setDocsMessage(errorMessage(error, 'Could not delete the document.'));
    } finally {
      setDocActionId(null);
    }
  };

  const handleSearch = async (event: React.FormEvent) => {
    event.preventDefault();
    if (searchLoading) return;
    const query = searchQuery.trim();
    if (!query) {
      setSearchError('Enter a query to test retrieval.');
      return;
    }
    setSearchLoading(true);
    setSearchError(null);
    try {
      const scopeId = searchScope ? Number(searchScope) : null;
      const result = await searchKnowledge(
        {
          query,
          ...(scopeId ? { knowledge_base_ids: [scopeId] } : {}),
          top_k: searchTopK,
        },
        request,
      );
      setSearchResponse(result);
    } catch (error: unknown) {
      setSearchResponse(null);
      setSearchError(errorMessage(error, 'Knowledge search failed.'));
    } finally {
      setSearchLoading(false);
    }
  };

  return (
    <div
      className={
        inline
          ? 'flex h-full min-h-0 w-full flex-col'
          : 'fixed inset-0 z-50 flex items-center justify-center bg-ink-950/80 p-3 backdrop-blur-sm sm:p-4'
      }
      role={inline ? undefined : 'dialog'}
      aria-modal={inline ? undefined : true}
      aria-label={inline ? undefined : 'Knowledge base'}
    >
      <div
        className={
          inline
            ? 'flex min-h-0 w-full flex-1 flex-col overflow-hidden'
            : 'flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-ink-800 bg-ink-950 shadow-2xl'
        }
      >
        <div className="flex items-start justify-between gap-3 border-b border-ink-800 bg-ink-900/50 px-4 py-4 sm:px-5">
          <div className="flex min-w-0 items-start gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-brand-500/30 bg-brand-500/10 text-brand-300">
              <BookOpen className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h2 className="text-base font-semibold tracking-tight text-ink-100">Knowledge Base</h2>
              <p className="mt-0.5 max-w-3xl text-[11px] leading-relaxed text-ink-400">
                Tenant-scoped documents and retrieval for the current company. Retrieved content is guidance only.
              </p>
            </div>
          </div>
          {!inline && (
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-2 text-ink-400 transition-colors hover:bg-ink-800 hover:text-ink-200"
              title="Close knowledge base"
              aria-label="Close knowledge base"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <div className="flex items-center gap-1 border-b border-ink-800 bg-ink-950/60 px-2 sm:px-4">
          <button
            type="button"
            onClick={() => setActiveTab('bases')}
            className={`sp-tab ${activeTab === 'bases' ? 'sp-tab-active' : 'sp-tab-idle'}`}
            aria-current={activeTab === 'bases' ? 'page' : undefined}
          >
            <Database className="h-3.5 w-3.5" />
            Bases & documents
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('search')}
            className={`sp-tab ${activeTab === 'search' ? 'sp-tab-active' : 'sp-tab-idle'}`}
            aria-current={activeTab === 'search' ? 'page' : undefined}
          >
            <Search className="h-3.5 w-3.5" />
            Retrieval test
          </button>
          {!canManage && (
            <span className="ml-auto hidden rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[10px] text-ink-400 sm:inline">
              Read-only role
            </span>
          )}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4 sp-scroll sm:p-5">
          {activeTab === 'bases' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-400">
                    Knowledge bases
                  </h3>
                  <p className="mt-0.5 text-[11px] text-ink-500">
                    Disabled or archived bases are excluded from agent retrieval.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void refreshBases(selectedBaseId)}
                    disabled={basesLoading}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-1.5 text-xs text-ink-300 hover:border-ink-600 disabled:opacity-50"
                  >
                    {basesLoading ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5" />
                    )}
                    Refresh
                  </button>
                  {canManage && (
                    <button
                      type="button"
                      onClick={openCreateForm}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-2.5 py-1.5 text-xs font-medium text-brand-100 hover:bg-brand-500/30"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      New knowledge base
                    </button>
                  )}
                </div>
              </div>

              {baseActionMessage && (
                <div className="flex items-center gap-2 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  <span>{baseActionMessage}</span>
                </div>
              )}
              {baseActionError && (
                <div
                  role="alert"
                  className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
                >
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  <span>{baseActionError}</span>
                </div>
              )}
              {basesError && (
                <div
                  role="alert"
                  className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
                >
                  <span className="flex items-center gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    {basesError}
                  </span>
                  <button
                    type="button"
                    onClick={() => void refreshBases()}
                    className="rounded-lg border border-rose-500/40 px-2 py-1 text-[11px] hover:bg-rose-600/20"
                  >
                    Try again
                  </button>
                </div>
              )}

              {formMode && canManage && (
                <form
                  onSubmit={(event) => void handleSaveBase(event)}
                  className="rounded-2xl border border-brand-400/25 bg-ink-900/70 p-4"
                >
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-xs font-semibold text-ink-200">
                      {formMode === 'edit' ? `Edit "${selectedBase?.name || 'knowledge base'}"` : 'Create knowledge base'}
                    </h4>
                    <button
                      type="button"
                      onClick={() => setFormMode(null)}
                      className="rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-200"
                      aria-label="Cancel knowledge base form"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <label className="block space-y-1">
                      <span className="text-[11px] text-ink-400">Name</span>
                      <input
                        type="text"
                        value={formName}
                        maxLength={120}
                        onChange={(event) => setFormName(event.target.value)}
                        placeholder="Customer policies"
                        className={fieldClass}
                        disabled={isSavingBase}
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[11px] text-ink-400">Description (optional)</span>
                      <input
                        type="text"
                        value={formDescription}
                        maxLength={1000}
                        onChange={(event) => setFormDescription(event.target.value)}
                        placeholder="Returns, shipping and warranty guidance"
                        className={fieldClass}
                        disabled={isSavingBase}
                      />
                    </label>
                  </div>
                  {formError && (
                    <p role="alert" className="mt-2 flex items-center gap-1.5 text-[11px] text-rose-300">
                      <AlertTriangle className="h-3 w-3" />
                      {formError}
                    </p>
                  )}
                  <div className="mt-3 flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setFormMode(null)}
                      disabled={isSavingBase}
                      className="rounded-lg border border-ink-700 px-3 py-1.5 text-xs text-ink-300 hover:bg-ink-800 disabled:opacity-50"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={isSavingBase}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-1.5 text-xs font-medium text-brand-100 hover:bg-brand-500/30 disabled:opacity-50"
                    >
                      {isSavingBase && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      {formMode === 'edit' ? 'Save changes' : 'Create'}
                    </button>
                  </div>
                </form>
              )}

              {basesLoading && bases.length === 0 ? (
                <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-ink-800 bg-ink-900/50 py-10 text-ink-400">
                  <Loader2 className="h-5 w-5 animate-spin text-brand-300" />
                  <span className="text-xs">Loading knowledge bases...</span>
                </div>
              ) : bases.length === 0 ? (
                <div className="rounded-xl border border-ink-800 bg-ink-900/50 p-8 text-center">
                  <BookOpen className="mx-auto mb-2 h-6 w-6 text-ink-500" />
                  <p className="text-xs text-ink-300">No knowledge bases yet.</p>
                  <p className="mt-1 text-[11px] text-ink-500">
                    {canManage
                      ? 'Create a knowledge base to upload PDF, DOCX, TXT, Markdown or CSV documents.'
                      : 'A company owner, admin or agent can create the first knowledge base.'}
                  </p>
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                  {bases.map((base) => {
                    const active = base.id === selectedBaseId;
                    return (
                      <div
                        key={base.id}
                        className={`rounded-xl border p-3 transition-colors ${
                          active
                            ? 'border-brand-400/50 bg-brand-400/10'
                            : 'border-ink-800 bg-ink-900/50'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => setSelectedBaseId(base.id)}
                          className="w-full text-left"
                          aria-label={`Select knowledge base ${base.name}`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="truncate text-xs font-semibold text-ink-100">
                              {base.name}
                            </span>
                            <span
                              className={`shrink-0 rounded-full border px-2 py-0.5 text-[9px] font-medium ${
                                base.is_enabled
                                  ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                                  : 'border-ink-700 bg-ink-800 text-ink-400'
                              }`}
                            >
                              {base.is_enabled ? 'Enabled' : 'Disabled'}
                            </span>
                          </div>
                          {base.description && (
                            <p className="mt-1 line-clamp-2 text-[11px] text-ink-400">
                              {base.description}
                            </p>
                          )}
                          <p className="mt-2 text-[10px] text-ink-500">
                            {base.ready_document_count} ready / {base.document_count} document
                            {base.document_count === 1 ? '' : 's'}
                          </p>
                        </button>
                        {canManage && (
                          <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-ink-800/80 pt-2">
                            <button
                              type="button"
                              onClick={() => openEditForm(base)}
                              disabled={busyBaseId === base.id}
                              className="inline-flex items-center gap-1 rounded-md border border-ink-700 bg-ink-950/60 px-2 py-1 text-[10px] text-ink-300 hover:border-ink-600 disabled:opacity-50"
                            >
                              <Pencil className="h-3 w-3" />
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleToggleEnabled(base)}
                              disabled={busyBaseId === base.id}
                              className="inline-flex items-center gap-1 rounded-md border border-ink-700 bg-ink-950/60 px-2 py-1 text-[10px] text-ink-300 hover:border-ink-600 disabled:opacity-50"
                            >
                              {busyBaseId === base.id ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : null}
                              {base.is_enabled ? 'Disable' : 'Enable'}
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleArchiveBase(base)}
                              disabled={busyBaseId === base.id}
                              className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[10px] text-rose-300 hover:bg-rose-500/20 disabled:opacity-50"
                            >
                              <Archive className="h-3 w-3" />
                              Archive
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {selectedBase && (
                <div className="rounded-2xl border border-ink-800 bg-ink-900/50 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink-100">
                        <FileText className="h-3.5 w-3.5 text-brand-300" />
                        Documents in {selectedBase.name}
                      </h3>
                      <p className="mt-0.5 text-[11px] text-ink-500">
                        Supported: PDF, DOCX, TXT, Markdown, CSV. Extraction and indexing run on the server.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void loadDocuments(selectedBase.id)}
                      disabled={docsLoading}
                      className="inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2 py-1 text-[11px] text-ink-300 hover:border-ink-600 disabled:opacity-50"
                    >
                      {docsLoading ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <RefreshCw className="h-3 w-3" />
                      )}
                      Refresh
                    </button>
                  </div>

                  {canManage && !selectedBase.is_archived && (
                    <form
                      onSubmit={(event) => void handleUpload(event)}
                      className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-ink-800 bg-ink-950/50 p-3"
                    >
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".pdf,.docx,.txt,.md,.markdown,.csv"
                        onChange={(event) => {
                          setSelectedFile(event.target.files?.[0] || null);
                          setDocsMessage(null);
                        }}
                        disabled={isUploading}
                        aria-label="Select knowledge document"
                        className="min-w-0 flex-1 text-xs text-ink-300 file:mr-3 file:rounded-lg file:border-0 file:bg-ink-800 file:px-3 file:py-1.5 file:text-xs file:text-ink-200 hover:file:bg-ink-700"
                      />
                      <button
                        type="submit"
                        disabled={!selectedFile || isUploading}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-1.5 text-xs font-medium text-brand-100 hover:bg-brand-500/30 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {isUploading ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Upload className="h-3.5 w-3.5" />
                        )}
                        Upload & index
                      </button>
                    </form>
                  )}

                  {docsMessage && (
                    <div
                      role={docsMessageKind === 'error' ? 'alert' : 'status'}
                      className={`mt-3 flex items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
                        docsMessageKind === 'error'
                          ? 'border-rose-500/25 bg-rose-500/10 text-rose-200'
                          : 'border-emerald-500/25 bg-emerald-500/10 text-emerald-200'
                      }`}
                    >
                      {docsMessageKind === 'error' ? (
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                      ) : (
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      )}
                      <span>{docsMessage}</span>
                    </div>
                  )}
                  {docsError && (
                    <div
                      role="alert"
                      className="mt-3 flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
                    >
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                      <span>{docsError}</span>
                    </div>
                  )}

                  <div className="mt-3 space-y-2">
                    {docsLoading ? (
                      <div className="flex items-center justify-center gap-2 py-6 text-xs text-ink-400">
                        <Loader2 className="h-4 w-4 animate-spin text-brand-300" />
                        Loading documents...
                      </div>
                    ) : documents.length === 0 ? (
                      <div className="rounded-xl border border-dashed border-ink-800 px-3 py-6 text-center text-[11px] text-ink-500">
                        No documents in this knowledge base yet.
                      </div>
                    ) : (
                      documents.map((doc) => {
                        const busy = docActionId === doc.id;
                        return (
                          <div
                            key={doc.id}
                            className="rounded-xl border border-ink-800 bg-ink-950/50 p-3"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-2">
                                  <FileText className="h-3.5 w-3.5 shrink-0 text-ink-400" />
                                  <span className="truncate text-xs font-medium text-ink-200">
                                    {doc.filename}
                                  </span>
                                  <span
                                    className={`rounded-full border px-2 py-0.5 text-[9px] font-medium uppercase ${statusStyles(
                                      doc.status,
                                    )}`}
                                  >
                                    {doc.status}
                                  </span>
                                </div>
                                <p className="mt-1 text-[10px] text-ink-500">
                                  {formatBytes(doc.file_size)} · {doc.page_count} page
                                  {doc.page_count === 1 ? '' : 's'} · {doc.chunk_count} chunk
                                  {doc.chunk_count === 1 ? '' : 's'}
                                  {doc.embedding_model
                                    ? ` · ${doc.embedding_provider}/${doc.embedding_model} (${doc.embedding_dimension} dims)`
                                    : ''}
                                </p>
                              </div>
                              {canManage && (
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => void handleReprocess(doc)}
                                    disabled={busy}
                                    title="Reprocess document"
                                    className="inline-flex items-center gap-1 rounded-md border border-ink-700 bg-ink-900 px-2 py-1 text-[10px] text-ink-300 hover:border-ink-600 disabled:opacity-50"
                                  >
                                    {busy ? (
                                      <Loader2 className="h-3 w-3 animate-spin" />
                                    ) : (
                                      <RotateCw className="h-3 w-3" />
                                    )}
                                    Reprocess
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => void handleDeleteDocument(doc)}
                                    disabled={busy}
                                    title="Delete document"
                                    className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[10px] text-rose-300 hover:bg-rose-500/20 disabled:opacity-50"
                                  >
                                    <Trash2 className="h-3 w-3" />
                                    Delete
                                  </button>
                                </div>
                              )}
                            </div>
                            {(doc.status === 'failed' ||
                              doc.status === 'processing' ||
                              doc.error_message) && (
                              <div className="mt-2 rounded-lg border border-rose-500/20 bg-rose-500/5 px-2.5 py-1.5 text-[11px] text-rose-200">
                                {doc.error_message || 'Processing did not complete.'}
                                {doc.error_code ? (
                                  <span className="ml-1 font-mono text-[10px] text-rose-300/80">
                                    ({doc.error_code})
                                  </span>
                                ) : null}
                              </div>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === 'search' && (
            <div className="space-y-4">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-400">
                  Retrieval test
                </h3>
                <p className="mt-0.5 text-[11px] text-ink-500">
                  Search tenant-scoped indexed chunks exactly as agent retrieval does. Only ready documents in enabled bases are eligible.
                </p>
              </div>

              <form
                onSubmit={(event) => void handleSearch(event)}
                className="rounded-2xl border border-ink-800 bg-ink-900/50 p-4"
              >
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-6">
                  <label className="block space-y-1 sm:col-span-4">
                    <span className="text-[11px] text-ink-400">Query</span>
                    <input
                      type="text"
                      value={searchQuery}
                      maxLength={2000}
                      onChange={(event) => setSearchQuery(event.target.value)}
                      placeholder="e.g. How long do refunds take?"
                      className={fieldClass}
                      disabled={searchLoading}
                    />
                  </label>
                  <label className="block space-y-1 sm:col-span-1">
                    <span className="text-[11px] text-ink-400">Scope</span>
                    <select
                      value={searchScope}
                      onChange={(event) => setSearchScope(event.target.value)}
                      className={fieldClass}
                      disabled={searchLoading}
                    >
                      <option value="">All enabled</option>
                      {bases
                        .filter((base) => base.is_enabled && !base.is_archived)
                        .map((base) => (
                          <option key={base.id} value={String(base.id)}>
                            {base.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label className="block space-y-1 sm:col-span-1">
                    <span className="text-[11px] text-ink-400">Top K</span>
                    <select
                      value={searchTopK}
                      onChange={(event) => setSearchTopK(Number(event.target.value))}
                      className={fieldClass}
                      disabled={searchLoading}
                    >
                      {[1, 3, 5, 10].map((value) => (
                        <option key={value} value={value}>
                          {value}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[10px] text-ink-500">
                    Results include knowledge base, filename, page/section/chunk metadata and similarity score.
                  </span>
                  <button
                    type="submit"
                    disabled={searchLoading}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-1.5 text-xs font-medium text-brand-100 hover:bg-brand-500/30 disabled:opacity-50"
                  >
                    {searchLoading ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Search className="h-3.5 w-3.5" />
                    )}
                    Search knowledge
                  </button>
                </div>
              </form>

              {searchError && (
                <div
                  role="alert"
                  className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
                >
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  <span>{searchError}</span>
                </div>
              )}

              {searchResponse && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-ink-800 bg-ink-900/50 px-3 py-2">
                    <span
                      className={`text-xs font-medium ${
                        searchResponse.results.length > 0 ? 'text-emerald-300' : 'text-ink-300'
                      }`}
                    >
                      {searchResponse.results.length > 0
                        ? `${searchResponse.total} matching chunk${
                            searchResponse.total === 1 ? '' : 's'
                          }`
                        : searchStatusMessage(searchResponse.status)}
                    </span>
                    {searchResponse.embedding_provider && (
                      <span className="font-mono text-[10px] text-ink-500">
                        {searchResponse.embedding_provider}/{searchResponse.embedding_model}
                        {searchResponse.embedding_dimension
                          ? ` · ${searchResponse.embedding_dimension} dims`
                          : ''}
                      </span>
                    )}
                  </div>

                  {searchResponse.results.map((result, index) => (
                    <article
                      key={result.chunk_id}
                      className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <h4 className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-ink-100">
                            <span className="rounded-md bg-brand-400/15 px-1.5 py-0.5 text-[10px] text-brand-200">
                              Source {index + 1}
                            </span>
                            <span className="truncate">{result.filename}</span>
                          </h4>
                          <p className="mt-1 text-[10px] text-ink-500">
                            {result.knowledge_base_name}
                            {result.page_number ? ` · page ${result.page_number}` : ''}
                            {result.section ? ` · section ${result.section}` : ''}
                            {` · chunk ${result.chunk_index}`}
                          </p>
                        </div>
                        <span className="rounded-full border border-ink-700 bg-ink-950/60 px-2 py-0.5 font-mono text-[10px] text-ink-300">
                          score {result.score.toFixed(3)}
                        </span>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap break-words rounded-lg border border-ink-800/80 bg-ink-950/50 p-2.5 text-xs leading-relaxed text-ink-300">
                        {result.content}
                      </p>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
