import React, { useRef, useState } from 'react';
import {
  AlertCircle,
  FileCode,
  FileSpreadsheet,
  FileText,
  Info,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { DocItem, KnowledgeBase } from '../types';

interface UploadState {
  filename: string;
  sizeBytes: number;
  percent: number;
  stageLabel: string;
}

interface DocumentsTabProps {
  kb: KnowledgeBase | null;
  kbs: KnowledgeBase[];
  documents: DocItem[];
  loadingDocs: boolean;
  uploading: boolean;
  uploadState?: UploadState | null;
  deletingDocId: string | null;
  retryingDocId: string | null;
  usingSample: boolean;
  onSelectKb: (kb: KnowledgeBase) => void;
  onUploadFiles: (files: FileList | null) => void;
  onRetryDoc: (docId: string) => void;
  onDeleteDoc: (doc: DocItem) => void;
  onUseSampleDoc: () => void;
}

const getFileIcon = (filename: string) => {
  const ext = filename.split('.').pop()?.toLowerCase();
  if (ext === 'pdf') return <FileText className="w-4 h-4 text-[#b30000] dark:text-[#ffad9b]" />;
  if (ext === 'csv') return <FileSpreadsheet className="w-4 h-4 text-[#003c33] dark:text-[#edfce9]" />;
  if (ext === 'json' || ext === 'md' || ext === 'txt') {
    return <FileCode className="w-4 h-4 text-[#1863dc] dark:text-[#9dc0f6]" />;
  }
  return <FileText className="w-4 h-4 text-[#555562] dark:text-[#93939f]" />;
};

const stageBadgeClasses = (stage: string) => {
  if (stage === 'indexed') {
    return 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border-[#003c33]/20 dark:border-white/15';
  }
  if (stage === 'failed' || stage === 'quarantined') {
    return 'bg-[#fff5f5] dark:bg-[#b30000]/20 text-[#b30000] dark:text-[#ffad9b] border-[#b30000]/30';
  }
  if (stage === 'deleting' || stage === 'purged') {
    return 'bg-[#eeece7] dark:bg-[#222229] text-[#555562] dark:text-[#93939f] border-[#d9d9dd] dark:border-[#2c2c35]';
  }
  return 'bg-[#fff7ed] dark:bg-[#ff7759]/20 text-[#9a3412] dark:text-[#ffad9b] border-[#fb923c]/50';
};

export const DocumentsTab: React.FC<DocumentsTabProps> = ({
  kb,
  kbs,
  documents,
  loadingDocs,
  uploading,
  uploadState = null,
  deletingDocId,
  retryingDocId,
  usingSample,
  onSelectKb,
  onUploadFiles,
  onRetryDoc,
  onDeleteDoc,
  onUseSampleDoc,
}) => {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [confirmDeleteDoc, setConfirmDeleteDoc] = useState<DocItem | null>(null);
  const [detailsDoc, setDetailsDoc] = useState<DocItem | null>(null);

  if (kbs.length === 0) {
    return null;
  }

  const maxDocuments = kb?.max_documents ?? 3;
  const quotaDocsUsed = kb
    ? documents.filter(
      (d) => !d.is_sample && d.stage !== 'deleting' && d.stage !== 'purged'
    ).length
    : 0;
  const limitReached = Boolean(kb) && quotaDocsUsed >= maxDocuments;
  const uploadDisabled = !kb || uploading || limitReached;

  return (
    <div className="space-y-6">
      {/* If a KB exists but is not selected, show a KB picker and keep zone disabled */}
      {!kb && (
        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/50 dark:bg-[#1b1b22] p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium text-[#17171c] dark:text-white">
              Select a knowledge base before uploading
            </p>
            <p className="text-xs text-[#555562] dark:text-[#93939f]">
              Documents must belong to an explicit knowledge base.
            </p>
          </div>
          <select
            aria-label="Select knowledge base"
            value=""
            onChange={(e) => {
              const found = kbs.find((item) => item.id === e.target.value);
              if (found) onSelectKb(found);
            }}
            className="rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
          >
            <option value="" disabled>
              Choose a knowledge base...
            </option>
            {kbs.map((item) => (
              <option key={item.id} value={item.id}>
                {item.display_name} ({item.environment})
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Upload Dropzone (disabled unless a KB is selected) */}
      <div
        aria-disabled={uploadDisabled}
        onDragOver={(e) => {
          e.preventDefault();
          if (!uploadDisabled) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          if (!uploadDisabled) {
            onUploadFiles(e.dataTransfer.files);
          }
        }}
        onClick={() => {
          if (!uploadDisabled) fileInputRef.current?.click();
        }}
        role="button"
        tabIndex={uploadDisabled ? -1 : 0}
        onKeyDown={(e) => {
          if (!uploadDisabled && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        className={`relative border border-dashed rounded-[16px] p-8 text-center transition-colors duration-200 ${uploadDisabled
            ? 'border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/30 dark:bg-[#1b1b22]/40 opacity-60 cursor-not-allowed'
            : isDragging
              ? 'border-[#003c33] dark:border-[#edfce9] bg-[#edfce9] dark:bg-[#003c33]/40 cursor-pointer'
              : 'border-[#75758a] dark:border-[#3e3e4a] bg-[#eeece7]/45 dark:bg-[#1e1e26]/60 hover:bg-[#eeece7]/80 dark:hover:bg-[#1e1e26] hover:border-[#17171c] dark:hover:border-white/40 cursor-pointer'
          }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          disabled={uploadDisabled}
          className="hidden"
          accept=".pdf,.txt,.md,.docx,.csv,.json"
          onChange={(e) => onUploadFiles(e.target.files)}
        />

        <div className="w-11 h-11 rounded-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] flex items-center justify-center mx-auto mb-3 text-[#17171c] dark:text-white">
          <Upload className="w-4 h-4" />
        </div>

        <p className="text-sm font-medium text-[#17171c] dark:text-white mb-1">
          {!kb
            ? 'Select a knowledge base above to enable upload'
            : uploading && uploadState
              ? `${uploadState.stageLabel} ${uploadState.filename}... ${uploadState.percent}%`
              : uploading
                ? 'Uploading and indexing document...'
                : limitReached
                  ? `Document limit reached (${quotaDocsUsed} / ${maxDocuments})`
                  : 'Upload your first document — click or drag and drop'}
        </p>
        <p className="text-xs text-[#555562] dark:text-[#a8a8b3]">
          {limitReached
            ? 'Delete an existing document or contact your administrator to increase the limit for this knowledge base.'
            : `PDF, TXT, MD, DOCX, CSV or JSON (max. 100 MB) · ${quotaDocsUsed} / ${maxDocuments} documents used · Original files are deleted right after indexing`}
        </p>

        {uploading && (
          <div className="w-60 mx-auto mt-4 space-y-1.5">
            <div className="w-full h-1.5 bg-[#d9d9dd] dark:bg-[#2c2c35] rounded-full overflow-hidden">
              <div
                className="h-full bg-[#003c33] dark:bg-[#edfce9] transition-all duration-200"
                style={{ width: `${Math.max(2, uploadState?.percent ?? 10)}%` }}
              />
            </div>
            {uploadState && (
              <div className="font-mono text-[11px] tabular-nums text-[#003c33] dark:text-[#edfce9]">
                {uploadState.percent}%
              </div>
            )}
          </div>
        )}
      </div>

      {/* Empty KB quick sample action */}
      {kb && documents.length === 0 && !loadingDocs && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/35 dark:bg-[#1b1b22] px-4 py-3">
          <span className="text-xs text-[#4a4a55] dark:text-[#c7c7d1]">
            Want to test retrieval right away? Ingest a bundled sample guide (excluded from quota).
          </span>
          <button
            type="button"
            onClick={onUseSampleDoc}
            disabled={usingSample}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] hover:border-[#17171c] text-xs font-medium text-[#17171c] dark:text-white disabled:opacity-50"
          >
            <Sparkles className="w-3.5 h-3.5 text-[#003c33] dark:text-[#edfce9]" />
            <span>{usingSample ? 'Indexing sample...' : 'Use a sample document'}</span>
          </button>
        </div>
      )}

      {/* Documents Table (DOC-1) */}
      <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] flex flex-col">
        <div className="overflow-x-auto">
          <div className="min-w-[700px]">
            <div className="grid grid-cols-12 px-4 py-3 font-mono text-[11px] uppercase tracking-[0.03em] text-[#4a4a55] dark:text-[#b4b4c0] border-b border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/50 dark:bg-[#222229]">
              <div className="col-span-4 flex items-center gap-2">
                <span>File Name</span>
                {kb && (
                  <span
                    className={`px-2 py-0.5 border rounded-[30px] text-[10px] tabular-nums ${limitReached
                        ? 'bg-[#fff5f5] dark:bg-[#b30000]/20 border-[#b30000]/30 text-[#b30000] dark:text-[#ffad9b]'
                        : 'bg-white dark:bg-[#111115] border-[#d9d9dd] dark:border-[#2c2c35] text-[#17171c] dark:text-white'
                      }`}
                  >
                    {quotaDocsUsed} / {maxDocuments}
                  </span>
                )}
              </div>
              <div className="col-span-2 text-center">Status</div>
              <div className="col-span-1 text-right">Chunks</div>
              <div className="col-span-1 text-right">Size</div>
              <div className="col-span-2 text-center">Uploaded By</div>
              <div className="col-span-1 text-center">Added</div>
              <div className="col-span-1 text-center">Actions</div>
            </div>

            <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {(() => {
                const displayDocs: DocItem[] = [...documents];
                if (uploading && uploadState) {
                  const idx = displayDocs.findIndex((d) => d.filename === uploadState.filename);
                  if (idx >= 0) {
                    const existing = displayDocs[idx];
                    const mergedPct = Math.max(existing.progress || 0, uploadState.percent);
                    displayDocs[idx] = {
                      ...existing,
                      progress: mergedPct,
                      status: existing.stage === 'indexed' ? existing.status : uploadState.stageLabel,
                    };
                  } else {
                    const sizeKb = Math.max(1, Math.round(uploadState.sizeBytes / 1024));
                    displayDocs.unshift({
                      id: `uploading-${uploadState.filename}`,
                      kb_id: kb?.id || '',
                      filename: uploadState.filename,
                      status: uploadState.stageLabel,
                      stage: 'uploading',
                      progress: uploadState.percent,
                      chunks: 0,
                      size:
                        uploadState.sizeBytes >= 1024 * 1024
                          ? `${(uploadState.sizeBytes / (1024 * 1024)).toFixed(1)} MB`
                          : `${sizeKb} KB`,
                      size_bytes: uploadState.sizeBytes,
                      is_sample: false,
                      added: 'Just now',
                    });
                  }
                }
                if (loadingDocs && displayDocs.length === 0) {
                  return (
                    <div className="p-8 text-center text-sm text-[#555562] dark:text-[#93939f] animate-pulse">
                      Loading documents...
                    </div>
                  );
                }
                if (displayDocs.length === 0) {
                  return (
                    <div className="p-8 text-center text-sm text-[#555562] dark:text-[#93939f]">
                      No documents uploaded yet. Upload a file or use a sample document above.
                    </div>
                  );
                }
                return displayDocs.map((doc) => {
                  const isDeleting = deletingDocId === doc.id || doc.stage === 'deleting';
                  const isIndexing = ['queued', 'uploading', 'parsing', 'chunking', 'embedding'].includes(doc.stage);
                  const isFailed = doc.stage === 'failed' || doc.stage === 'quarantined';
                  const pct = Math.min(100, Math.max(0, doc.progress || 0));
                  return (
                    <div key={doc.id} className="px-4 py-3.5 hover:bg-[#eeece7]/35 dark:hover:bg-white/5 transition-colors text-xs">
                      <div className="grid grid-cols-12 items-center gap-2">
                        <div className="col-span-4 flex items-center gap-2.5 min-w-0">
                          <div className="p-1.5 rounded-[4px] bg-[#eeece7] dark:bg-[#111115] border border-[#e5e7eb] dark:border-[#2c2c35] flex-shrink-0">
                            {getFileIcon(doc.filename)}
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className="font-medium text-[#17171c] dark:text-white truncate" title={doc.filename}>
                                {doc.filename}
                              </span>
                              {doc.is_sample && (
                                <span className="px-1.5 py-0.5 rounded-[30px] border border-[#003c33]/25 bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] font-mono text-[9px] uppercase flex-shrink-0">
                                  Sample
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="col-span-2 text-center">
                          <span className={`inline-block px-2.5 py-0.5 rounded-[30px] border text-[11px] font-medium tabular-nums ${stageBadgeClasses(doc.stage)}`}>
                            {isDeleting ? 'Deleting...' : isIndexing ? `${doc.status} · ${pct}%` : doc.status}
                          </span>
                          {isIndexing && (
                            <div className="w-24 h-1 mx-auto mt-1 rounded-full bg-[#d9d9dd] dark:bg-[#2c2c35] overflow-hidden">
                              <div className="h-full bg-[#d97706] transition-all duration-200" style={{ width: `${Math.max(2, pct)}%` }} />
                            </div>
                          )}
                        </div>

                        <div className="col-span-1 text-right font-mono text-[11px] tabular-nums text-[#17171c] dark:text-white">
                          {doc.chunks}
                        </div>

                        <div className="col-span-1 text-right font-mono text-[11px] tabular-nums text-[#212121] dark:text-[#d9d9dd]">
                          {doc.size}
                        </div>

                        <div className="col-span-2 text-center text-[#555562] dark:text-[#a8a8b3] truncate" title={doc.uploaded_by || ''}>
                          {doc.uploaded_by ? doc.uploaded_by.split('@')[0] : '—'}
                        </div>

                        <div className="col-span-1 text-center text-[#555562] dark:text-[#a8a8b3]">
                          {doc.added}
                        </div>

                        <div className="col-span-1 flex items-center justify-center gap-1">
                          {isFailed && (
                            <>
                              <button
                                type="button"
                                onClick={() => onRetryDoc(doc.id)}
                                disabled={retryingDocId === doc.id}
                                className="p-1.5 rounded-[4px] text-[#1863dc] hover:bg-[#f1f5ff] dark:hover:bg-white/10 disabled:opacity-40"
                                title="Retry ingestion"
                              >
                                <RefreshCw className={`w-3.5 h-3.5 ${retryingDocId === doc.id ? 'animate-spin' : ''}`} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDetailsDoc(doc)}
                                className="p-1.5 rounded-[4px] text-[#555562] dark:text-[#a8a8b3] hover:text-[#17171c] dark:hover:text-white"
                                title="Error details"
                              >
                                <Info className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )}
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteDoc(doc)}
                            disabled={isDeleting}
                            className="p-1.5 rounded-[4px] text-[#555562] dark:text-[#93939f] hover:text-[#b30000] dark:hover:text-[#ffad9b] hover:bg-[#fff5f5] dark:hover:bg-[#b30000]/15 transition-colors disabled:opacity-50"
                            title={`Delete ${doc.filename}`}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>

                      {isFailed && doc.error_message && (
                        <div className="mt-2 ml-9 flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-[#b30000]/25 bg-[#fff5f5] dark:bg-[#b30000]/15 px-3 py-1.5 text-[11px] text-[#b30000] dark:text-[#ffad9b]">
                          <span className="flex items-center gap-1.5">
                            <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
                            <span>{doc.error_message}</span>
                          </span>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => setDetailsDoc(doc)}
                              className="underline font-medium"
                            >
                              Details
                            </button>
                            <button
                              type="button"
                              onClick={() => onRetryDoc(doc.id)}
                              className="px-2 py-0.5 rounded-[30px] bg-[#b30000] text-white font-medium"
                            >
                              Retry
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                });
              })()}
            </div>
          </div>
        </div>
      </div>

      {/* DOC-2: Delete Confirmation Dialog */}
      {confirmDeleteDoc && (
        <div className="fixed inset-0 z-50 bg-black/50 dark:bg-black/70 backdrop-blur-[1px] flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[22px] p-6 shadow-[0_24px_48px_rgba(0,0,0,0.18)]">
            <h3 className="font-display text-xl font-normal text-[#17171c] dark:text-white mb-2">
              Delete document
            </h3>
            <p className="text-sm text-[#4a4a55] dark:text-[#c7c7d1] mb-5">
              Delete <span className="font-medium text-[#17171c] dark:text-white">{confirmDeleteDoc.filename}</span>? Its{' '}
              <span className="font-mono">{confirmDeleteDoc.chunks}</span> chunks will be permanently removed from search.
            </p>
            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setConfirmDeleteDoc(null)}
                className="px-4 py-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-xs font-medium text-[#212121] dark:text-[#d9d9dd]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  const target = confirmDeleteDoc;
                  setConfirmDeleteDoc(null);
                  onDeleteDoc(target);
                }}
                className="px-4 py-2 rounded-[32px] bg-[#b30000] text-white text-xs font-medium hover:bg-[#990000] transition-colors"
              >
                Delete &amp; purge
              </button>
            </div>
          </div>
        </div>
      )}

      {/* DOC-1: Error Details Drawer */}
      {detailsDoc && (
        <div className="fixed inset-0 z-50 bg-black/40 flex justify-end">
          <div className="w-full max-w-md bg-white dark:bg-[#1b1b22] border-l border-[#d9d9dd] dark:border-[#2c2c35] h-full p-6 flex flex-col justify-between overflow-y-auto">
            <div>
              <div className="flex items-center justify-between pb-4 mb-4 border-b border-[#d9d9dd] dark:border-[#2c2c35]">
                <h3 className="font-display text-xl font-normal text-[#17171c] dark:text-white">
                  Ingestion Details
                </h3>
                <button
                  type="button"
                  onClick={() => setDetailsDoc(null)}
                  className="p-1 rounded-full text-[#555562] hover:bg-[#eeece7] dark:hover:bg-white/10"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <dl className="space-y-3 text-xs">
                <div>
                  <dt className="font-mono text-[10px] uppercase text-[#555562]">File</dt>
                  <dd className="text-[#17171c] dark:text-white font-medium mt-0.5">{detailsDoc.filename}</dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase text-[#555562]">Stage</dt>
                  <dd className="text-[#17171c] dark:text-white mt-0.5">{detailsDoc.stage}</dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase text-[#555562]">Error Code</dt>
                  <dd className="font-mono text-[#b30000] dark:text-[#ffad9b] mt-0.5">{detailsDoc.error_code || 'unknown_error'}</dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase text-[#555562]">Request ID</dt>
                  <dd className="font-mono text-[#17171c] dark:text-white mt-0.5">{detailsDoc.request_id || '—'}</dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase text-[#555562]">Reason</dt>
                  <dd className="mt-1 p-3 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000]/25 text-[#b30000] dark:text-[#ffad9b]">
                    {detailsDoc.error_message || 'No additional details.'}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="flex items-center justify-end gap-2 pt-4 border-t border-[#d9d9dd] dark:border-[#2c2c35]">
              <button
                type="button"
                onClick={() => setDetailsDoc(null)}
                className="px-4 py-2 rounded-[30px] border border-[#d9d9dd] text-xs font-medium"
              >
                Close
              </button>
              <button
                type="button"
                onClick={() => {
                  const id = detailsDoc.id;
                  setDetailsDoc(null);
                  onRetryDoc(id);
                }}
                className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium"
              >
                Retry ingestion
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
