import React, { useEffect, useState, useRef } from 'react';
import { kbApi, uploadApi, widgetKeyApi } from '../api/client';
import { KnowledgeBase, WidgetKey, WidgetKeyCreated, UploadResult } from '../types';
import {
  BookOpen,
  Plus,
  Trash2,
  UploadCloud,
  Key,
  Copy,
  Check,
  RefreshCw,
  Code2,
  AlertTriangle,
  FileText,
  ShieldAlert,
} from 'lucide-react';

export const AdminPage: React.FC = () => {
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [selectedKb, setSelectedKb] = useState<KnowledgeBase | null>(null);
  const [loading, setLoading] = useState(true);
  const [newKbName, setNewKbName] = useState('');
  const [creatingKb, setCreatingKb] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Upload state
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [sessionUploads, setSessionUploads] = useState<UploadResult[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Widget keys state
  const [widgetKeys, setWidgetKeys] = useState<WidgetKey[]>([]);
  const [newKeyLabel, setNewKeyLabel] = useState('');
  const [newKeyOrigins, setNewKeyOrigins] = useState('');
  const [createdRawKey, setCreatedRawKey] = useState<WidgetKeyCreated | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);

  // Snippets tab
  const [activeSnippetTab, setActiveSnippetTab] = useState<'curl' | 'python' | 'js' | 'widget'>('curl');
  const [snippetCopied, setSnippetCopied] = useState(false);

  const fetchKbs = async () => {
    try {
      setLoading(true);
      const res = await kbApi.list();
      setKbs(res.data);
      if (res.data.length > 0 && !selectedKb) {
        setSelectedKb(res.data[0]);
      } else if (selectedKb) {
        const updated = res.data.find((k) => k.id === selectedKb.id);
        setSelectedKb(updated || res.data[0] || null);
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to fetch knowledge bases.');
    } finally {
      setLoading(false);
    }
  };

  const fetchWidgetKeys = async (kbId: string) => {
    try {
      const res = await widgetKeyApi.list(kbId);
      setWidgetKeys(res.data);
    } catch {
      setWidgetKeys([]);
    }
  };

  useEffect(() => {
    fetchKbs();
  }, []);

  useEffect(() => {
    if (selectedKb) {
      fetchWidgetKeys(selectedKb.id);
    } else {
      setWidgetKeys([]);
    }
  }, [selectedKb?.id]);

  const handleCreateKb = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKbName.trim()) return;
    setCreatingKb(true);
    setError(null);

    try {
      const res = await kbApi.create(newKbName.trim());
      setNewKbName('');
      await fetchKbs();
      setSelectedKb(res.data);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to create knowledge base.');
    } finally {
      setCreatingKb(false);
    }
  };

  const handleDeleteKb = async (kb: KnowledgeBase, e: React.MouseEvent) => {
    e.stopPropagation();
    if (
      !window.confirm(
        `Are you sure you want to delete knowledge base "${kb.display_name}" and all its vector points? This cannot be undone.`
      )
    ) {
      return;
    }

    try {
      await kbApi.delete(kb.id);
      if (selectedKb?.id === kb.id) {
        setSelectedKb(null);
      }
      await fetchKbs();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || 'Failed to delete knowledge base.');
    }
  };

  const handleFileUpload = async (files: FileList | null) => {
    if (!files || files.length === 0 || !selectedKb) return;

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      setUploadProgress(Math.round(((i + 1) / files.length) * 100));

      try {
        const res = await uploadApi.upload(file, selectedKb.id);
        setSessionUploads((prev) => [res.data, ...prev]);
      } catch (err: unknown) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setSessionUploads((prev) => [
          {
            kb_id: selectedKb.id,
            file: file.name,
            chunks: 0,
            status: `Error: ${axiosErr.response?.data?.detail || 'Upload failed'}`,
          },
          ...prev,
        ]);
      }
    }

    setUploadProgress(null);
    fetchKbs();
  };

  const handleCreateWidgetKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedKb) return;

    const origins = newKeyOrigins.trim()
      ? newKeyOrigins
          .split(',')
          .map((o) => o.trim())
          .filter(Boolean)
      : undefined;

    try {
      const res = await widgetKeyApi.create(selectedKb.id, newKeyLabel.trim() || undefined, origins);
      setCreatedRawKey(res.data);
      setNewKeyLabel('');
      setNewKeyOrigins('');
      fetchWidgetKeys(selectedKb.id);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || 'Failed to create widget key.');
    }
  };

  const handleRevokeWidgetKey = async (keyId: string) => {
    if (!selectedKb || !window.confirm('Revoke this widget key? It will immediately stop working.')) return;
    try {
      await widgetKeyApi.revoke(selectedKb.id, keyId);
      fetchWidgetKeys(selectedKb.id);
    } catch {
      alert('Failed to revoke widget key.');
    }
  };

  const getSnippets = () => {
    const origin = window.location.origin;
    const sampleKey = widgetKeys.find((k) => !k.revoked_at)
      ? `wk_${widgetKeys.find((k) => !k.revoked_at)!.key_prefix}...`
      : 'wk_YOUR_WIDGET_KEY';

    return {
      curl: `# Chat with this knowledge base using a Widget Key:
curl -X POST "${origin}/chat" \\
  -H "X-Widget-Key: ${sampleKey}" \\
  -H "Content-Type: application/json" \\
  -d '{"query": "What is the policy?"}'`,

      python: `import requests

API_URL = "${origin}"
WIDGET_KEY = "${sampleKey}"

def ask_bot(query: str):
    res = requests.post(
        f"{API_URL}/chat",
        headers={
            "X-Widget-Key": WIDGET_KEY,
            "Content-Type": "application/json",
        },
        json={"query": query},
    )
    res.raise_for_status()
    return res.json()["answer"]

print(ask_bot("What are the working hours?"))`,

      js: `// Frontend or Node.js Chat query
const res = await fetch("${origin}/chat", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-Widget-Key": "${sampleKey}",
  },
  body: JSON.stringify({ query: "Hello!" }),
});

const data = await res.json();
console.log(data.answer);`,

      widget: `<!-- Embeddable Widget snippet for your website -->
<script
  src="${origin}/widget.js"
  data-api-url="${origin}"
  data-api-key="${sampleKey}"
  data-title="Chat Support"
  data-allow-upload="false"
></script>`,
    };
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      {error && (
        <div className="mb-6 flex items-center justify-between rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4" />
            <span>{error}</span>
          </div>
          <button onClick={() => setError(null)} className="text-xs font-semibold underline">
            Dismiss
          </button>
        </div>
      )}

      {/* Raw key modal notification */}
      {createdRawKey && (
        <div className="mb-6 rounded-2xl border border-orange-300 bg-orange-50 p-5 shadow-sm">
          <div className="flex items-start gap-3">
            <ShieldAlert className="mt-0.5 h-5 w-5 text-orange-600 flex-shrink-0" />
            <div className="flex-1">
              <h4 className="text-sm font-bold text-gray-900">
                New Widget Key Created — Copy It Now!
              </h4>
              <p className="mt-1 text-xs text-gray-600">
                This secret token will <strong>never be shown again</strong>. Store it securely in your integration.
              </p>
              <div className="mt-3 flex items-center gap-2 rounded-xl border border-orange-200 bg-white p-2">
                <code className="flex-1 font-mono text-xs text-orange-950 font-bold select-all">
                  {createdRawKey.raw_key}
                </code>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(createdRawKey.raw_key);
                    setCopiedKey(true);
                    setTimeout(() => setCopiedKey(false), 2000);
                  }}
                  className="flex items-center gap-1.5 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-bold text-white transition hover:bg-orange-700"
                >
                  {copiedKey ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  <span>{copiedKey ? 'Copied' : 'Copy Key'}</span>
                </button>
              </div>
            </div>
            <button
              onClick={() => setCreatedRawKey(null)}
              className="text-gray-400 hover:text-gray-600 text-sm font-bold"
            >
              ✕
            </button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        {/* Left column: KB List & Create */}
        <div className="space-y-6 lg:col-span-4">
          <div className="overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-black/5">
            <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
              <div className="flex items-center gap-2 font-bold text-gray-900">
                <BookOpen className="h-4 w-4 text-orange-600" />
                <span>Knowledge Bases</span>
              </div>
              <button
                onClick={fetchKbs}
                disabled={loading}
                title="Refresh"
                className="rounded-lg p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-600 transition"
              >
                <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin text-orange-600' : ''}`} />
              </button>
            </div>

            {/* List */}
            <div className="divide-y divide-gray-50 max-h-[380px] overflow-y-auto p-2">
              {kbs.length === 0 && !loading && (
                <div className="p-8 text-center text-xs text-gray-400">
                  No knowledge bases yet. Create your first one below!
                </div>
              )}
              {kbs.map((kb) => {
                const isSelected = selectedKb?.id === kb.id;
                return (
                  <div
                    key={kb.id}
                    onClick={() => setSelectedKb(kb)}
                    className={`group flex cursor-pointer items-center justify-between rounded-xl p-3 transition ${
                      isSelected
                        ? 'bg-orange-50/70 border border-orange-200'
                        : 'hover:bg-gray-50 border border-transparent'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-sm text-gray-900 truncate">
                          {kb.display_name}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center gap-2 text-[11px] text-gray-500">
                        <span>{kb.vectors_count} vectors</span>
                        <span>•</span>
                        <span className="font-mono text-[10px] text-gray-400">ID: {kb.id.slice(0, 8)}...</span>
                      </div>
                    </div>
                    <button
                      onClick={(e) => handleDeleteKb(kb, e)}
                      title="Delete knowledge base"
                      className="opacity-0 group-hover:opacity-100 rounded-lg p-1.5 text-red-500 hover:bg-red-50 transition"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                );
              })}
            </div>

            {/* Create form */}
            <form onSubmit={handleCreateKb} className="border-t border-gray-100 p-4">
              <label className="block text-xs font-bold uppercase tracking-wider text-gray-500 mb-2">
                Create Knowledge Base
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  required
                  placeholder="e.g. hr_policies, faqs"
                  value={newKbName}
                  onChange={(e) => setNewKbName(e.target.value)}
                  className="flex-1 rounded-xl border border-gray-200 bg-gray-50 px-3 py-2 text-xs text-gray-900 outline-none focus:border-orange-500 focus:bg-white focus:ring-2 focus:ring-orange-500/20"
                />
                <button
                  type="submit"
                  disabled={creatingKb || !newKbName.trim()}
                  className="flex items-center gap-1 rounded-xl bg-orange-600 px-3.5 py-2 text-xs font-bold text-white shadow-sm hover:bg-orange-700 disabled:opacity-50"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>Create</span>
                </button>
              </div>
              <p className="mt-1.5 text-[10px] text-gray-400">
                Letters, numbers, underscores, and hyphens only (max 64).
              </p>
            </form>
          </div>

          {/* Integration Snippets */}
          <div className="overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-black/5">
            <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
              <div className="flex items-center gap-2 font-bold text-gray-900">
                <Code2 className="h-4 w-4 text-orange-600" />
                <span>API & Widget Integration</span>
              </div>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(getSnippets()[activeSnippetTab]);
                  setSnippetCopied(true);
                  setTimeout(() => setSnippetCopied(false), 2000);
                }}
                className="flex items-center gap-1 rounded-lg bg-gray-100 px-2.5 py-1 text-xs font-medium text-gray-700 hover:bg-gray-200 transition"
              >
                {snippetCopied ? <Check className="h-3 w-3 text-green-600" /> : <Copy className="h-3 w-3" />}
                <span>{snippetCopied ? 'Copied' : 'Copy'}</span>
              </button>
            </div>

            <div className="flex border-b border-gray-100 bg-gray-50/50 px-3 pt-2 text-xs">
              {(['curl', 'python', 'js', 'widget'] as const).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setActiveSnippetTab(tab)}
                  className={`border-b-2 px-3 py-1.5 font-semibold transition ${
                    activeSnippetTab === tab
                      ? 'border-orange-600 text-orange-600'
                      : 'border-transparent text-gray-500 hover:text-gray-800'
                  }`}
                >
                  {tab === 'js' ? 'JavaScript' : tab === 'widget' ? 'Widget Embed' : tab.toUpperCase()}
                </button>
              ))}
            </div>

            <div className="p-4 bg-gray-900 overflow-x-auto text-xs text-gray-200 font-mono leading-relaxed max-h-56">
              <pre>{getSnippets()[activeSnippetTab]}</pre>
            </div>
          </div>
        </div>

        {/* Right column: Selected KB Details, Uploads & Widget Keys */}
        <div className="space-y-6 lg:col-span-8">
          {selectedKb ? (
            <>
              {/* Header */}
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-white p-6 shadow-sm ring-1 ring-black/5">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xl font-black text-gray-900">{selectedKb.display_name}</span>
                    <span className="rounded-full bg-orange-100 px-2.5 py-0.5 text-[11px] font-bold text-orange-700">
                      Active
                    </span>
                  </div>
                  <div className="mt-1 flex items-center gap-4 text-xs text-gray-500">
                    <span>
                      UUID: <code className="font-mono text-gray-700 font-semibold">{selectedKb.id}</code>
                    </span>
                    <span>•</span>
                    <span>{selectedKb.vectors_count} indexed chunks</span>
                  </div>
                </div>
              </div>

              {/* Upload Zone */}
              <div className="rounded-2xl bg-white p-6 shadow-sm ring-1 ring-black/5">
                <h3 className="text-sm font-bold text-gray-900 mb-3 flex items-center gap-2">
                  <UploadCloud className="h-4 w-4 text-orange-600" />
                  <span>Upload Documents</span>
                </h3>

                <div
                  onClick={() => fileInputRef.current?.click()}
                  className="flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-gray-200 bg-gray-50/50 p-8 text-center transition hover:border-orange-500 hover:bg-orange-50/20 cursor-pointer"
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept=".csv,.pdf,.docx,.txt,.md"
                    className="hidden"
                    onChange={(e) => handleFileUpload(e.target.files)}
                  />
                  <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-orange-100 text-orange-600 mb-3">
                    <UploadCloud className="h-6 w-6" />
                  </div>
                  <p className="text-sm font-bold text-gray-900">
                    Click to browse or drag and drop documents
                  </p>
                  <p className="mt-1 text-xs text-gray-500">
                    Supported formats: <code>.csv</code>, <code>.pdf</code>, <code>.docx</code>,{' '}
                    <code>.txt</code>, <code>.md</code> (Max 50MB)
                  </p>
                </div>

                {uploadProgress !== null && (
                  <div className="mt-4">
                    <div className="flex justify-between text-xs font-semibold text-gray-600 mb-1">
                      <span>Ingesting files...</span>
                      <span>{uploadProgress}%</span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-gray-100">
                      <div
                        className="h-full bg-gradient-to-r from-orange-500 to-orange-600 transition-all duration-300"
                        style={{ width: `${uploadProgress}%` }}
                      />
                    </div>
                  </div>
                )}

                {/* Session upload history */}
                {sessionUploads.length > 0 && (
                  <div className="mt-5 border-t border-gray-100 pt-4">
                    <h4 className="text-xs font-bold uppercase text-gray-500 mb-2">
                      Recent Ingestions
                    </h4>
                    <div className="divide-y divide-gray-100 border border-gray-100 rounded-xl overflow-hidden text-xs">
                      {sessionUploads.map((u, i) => (
                        <div key={i} className="flex items-center justify-between p-3 bg-white">
                          <div className="flex items-center gap-2">
                            <FileText className="h-4 w-4 text-gray-400" />
                            <span className="font-medium text-gray-900">{u.file}</span>
                          </div>
                          <div className="flex items-center gap-3">
                            <span className="text-gray-500">{u.chunks} chunks</span>
                            <span
                              className={`rounded-md px-2 py-0.5 text-[10px] font-bold ${
                                u.status === 'success'
                                  ? 'bg-green-100 text-green-700'
                                  : 'bg-red-100 text-red-700'
                              }`}
                            >
                              {u.status}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Widget Keys Manager */}
              <div className="rounded-2xl bg-white p-6 shadow-sm ring-1 ring-black/5">
                <div className="flex items-center justify-between mb-4">
                  <div>
                    <h3 className="text-sm font-bold text-gray-900 flex items-center gap-2">
                      <Key className="h-4 w-4 text-orange-600" />
                      <span>Widget Keys (Chat-only Access)</span>
                    </h3>
                    <p className="text-xs text-gray-500 mt-0.5">
                      Scoped to this knowledge base. Cannot list, upload or delete.
                    </p>
                  </div>
                </div>

                {/* Create widget key form */}
                <form
                  onSubmit={handleCreateWidgetKey}
                  className="mb-6 rounded-xl border border-gray-100 bg-gray-50/50 p-4 space-y-3"
                >
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs font-semibold text-gray-600 mb-1">
                        Key Label (optional)
                      </label>
                      <input
                        type="text"
                        placeholder="e.g. Website Widget, Helpdesk"
                        value={newKeyLabel}
                        onChange={(e) => setNewKeyLabel(e.target.value)}
                        className="w-full rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/10"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-gray-600 mb-1">
                        Allowed Origins (comma-separated, optional)
                      </label>
                      <input
                        type="text"
                        placeholder="e.g. https://example.com, http://localhost:3000"
                        value={newKeyOrigins}
                        onChange={(e) => setNewKeyOrigins(e.target.value)}
                        className="w-full rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/10"
                      />
                    </div>
                  </div>
                  <div className="flex justify-end">
                    <button
                      type="submit"
                      className="flex items-center gap-1 rounded-lg bg-orange-600 px-4 py-1.5 text-xs font-bold text-white shadow-sm hover:bg-orange-700 transition"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      <span>Generate Widget Key</span>
                    </button>
                  </div>
                </form>

                {/* Key table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-gray-100 text-gray-400 uppercase font-semibold">
                        <th className="pb-2">Prefix</th>
                        <th className="pb-2">Label</th>
                        <th className="pb-2">Allowed Origins</th>
                        <th className="pb-2">Status</th>
                        <th className="pb-2 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-50">
                      {widgetKeys.length === 0 && (
                        <tr>
                          <td colSpan={5} className="py-6 text-center text-gray-400">
                            No widget keys created yet. Generate one to embed chat on external sites.
                          </td>
                        </tr>
                      )}
                      {widgetKeys.map((k) => (
                        <tr key={k.id} className="hover:bg-gray-50/50">
                          <td className="py-3 font-mono font-bold text-gray-800">
                            wk_{k.key_prefix}...
                          </td>
                          <td className="py-3 text-gray-600">{k.label || '—'}</td>
                          <td className="py-3 text-gray-500">
                            {k.allowed_origins && k.allowed_origins.length > 0 ? (
                              <span className="font-mono text-[11px]">{k.allowed_origins.join(', ')}</span>
                            ) : (
                              <span className="text-gray-400">Any origin (*)</span>
                            )}
                          </td>
                          <td className="py-3">
                            {k.revoked_at ? (
                              <span className="rounded-full bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-700">
                                Revoked
                              </span>
                            ) : (
                              <span className="rounded-full bg-green-100 px-2 py-0.5 text-[10px] font-bold text-green-700">
                                Active
                              </span>
                            )}
                          </td>
                          <td className="py-3 text-right">
                            {!k.revoked_at && (
                              <button
                                onClick={() => handleRevokeWidgetKey(k.id)}
                                className="text-red-500 hover:text-red-700 font-semibold"
                              >
                                Revoke
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : (
            <div className="flex h-96 flex-col items-center justify-center rounded-2xl bg-white p-8 text-center shadow-sm ring-1 ring-black/5">
              <BookOpen className="h-12 w-12 text-gray-300 mb-3" />
              <h3 className="text-base font-bold text-gray-900">Select a Knowledge Base</h3>
              <p className="mt-1 max-w-sm text-xs text-gray-500">
                Choose a knowledge base on the left to upload documents, manage widget keys, and configure API integrations.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
