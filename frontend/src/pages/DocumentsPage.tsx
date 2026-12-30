import { useCallback, useEffect, useState, type DragEvent } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  CheckCircle2,
  Edit2,
  FileText,
  Loader2,
  Search,
  Sparkles,
  Trash2,
  UploadCloud,
  X,
  XCircle,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { documentsApi, questionBankApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import type {
  DocumentSummary,
  ExtractedQuestionPreview,
  Topic,
} from "../types/api";

export function DocumentsPage() {
  const navigate = useNavigate();
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Search & filter
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // Upload state
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPct, setUploadPct] = useState(0);

  // Selected document & extracted questions
  const [activeDoc, setActiveDoc] = useState<DocumentSummary | null>(null);
  const [extracted, setExtracted] = useState<ExtractedQuestionPreview[]>([]);
  const [selectedIds, setSelectedIds] = useState<Record<string, boolean>>({});
  const [selectedTopicId, setSelectedTopicId] = useState("");
  const [approving, setApproving] = useState(false);
  const [generatingSimilar, setGeneratingSimilar] = useState(false);
  const [editingItem, setEditingItem] = useState<ExtractedQuestionPreview | null>(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [docs, topicList] = await Promise.all([
        documentsApi.list({
          search: search || undefined,
          status: statusFilter || undefined,
        }),
        questionBankApi.listTopics(),
      ]);
      setDocuments(docs);
      setTopics(topicList);
      if (!selectedTopicId && topicList.length > 0) {
        setSelectedTopicId(topicList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, selectedTopicId]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  // Poll any processing documents
  useEffect(() => {
    const processingDocs = documents.filter(
      (d) => d.status === "uploaded" || d.status === "processing"
    );
    if (processingDocs.length === 0) return;

    const timer = window.setInterval(() => {
      void (async () => {
        for (const d of processingDocs) {
          try {
            const st = await documentsApi.getStatus(d.id);
            setDocuments((prev) =>
              prev.map((item) =>
                item.id === d.id
                  ? {
                      ...item,
                      status: st.status,
                      progress_percent: st.progress_percent,
                      page_count: st.page_count,
                      ocr_pages_count: st.ocr_pages_count,
                      extracted_count: st.extracted_count,
                      error_message: st.error_message,
                      completed_at: st.completed_at,
                    }
                  : item
              )
            );
          } catch {
            // ignore transient poll errors
          }
        }
      })();
    }, 1500);

    return () => window.clearInterval(timer);
  }, [documents]);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const file = files[0];
    setUploading(true);
    setUploadPct(0);
    setError(null);
    setSuccessMsg(null);
    try {
      const uploaded = await documentsApi.upload(file, (pct) => setUploadPct(pct));
      setDocuments((prev) => [uploaded, ...prev]);
      setSuccessMsg(`Uploaded "${uploaded.filename}" — processing started.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    void handleFiles(e.dataTransfer.files);
  };

  const openDocumentQuestions = async (doc: DocumentSummary) => {
    setError(null);
    setSuccessMsg(null);
    try {
      const res = await documentsApi.getQuestions(doc.id);
      setActiveDoc(res.document);
      setExtracted(res.questions);
      const sel: Record<string, boolean> = {};
      for (const q of res.questions) {
        sel[q.temp_id] = q.validation_status !== "rejected";
      }
      setSelectedIds(sel);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load extracted questions");
    }
  };

  const handleApproveSelected = async () => {
    if (!activeDoc || !selectedTopicId) return;
    const chosen = extracted.filter((q) => selectedIds[q.temp_id]);
    if (chosen.length === 0) {
      setError("Select at least one extracted question to approve.");
      return;
    }

    setApproving(true);
    setError(null);
    try {
      const res = await documentsApi.approve(
        activeDoc.id,
        chosen.map((q) => ({
          temp_id: q.temp_id,
          topic_id: selectedTopicId,
          page_number: q.page_number,
          source_reference: q.source_reference,
          title: q.title,
          prompt: q.prompt,
          question_type: q.question_type,
          difficulty: q.difficulty,
          code_snippet: q.code_snippet,
          options: q.options,
          correct_answer: q.correct_answer,
          explanation: q.explanation,
          marks: q.marks,
        }))
      );
      setSuccessMsg(`Approved and saved ${res.saved_question_ids.length} questions to Question Bank.`);
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve extracted questions");
    } finally {
      setApproving(false);
    }
  };

  const handleGenerateSimilar = async (doc: DocumentSummary) => {
    if (!selectedTopicId) return;
    setGeneratingSimilar(true);
    setError(null);
    try {
      await documentsApi.generateSimilar(doc.id, {
        topic_id: selectedTopicId,
        question_count: 3,
        difficulty: "mixed",
        question_types: ["mcq"],
      });
      setSuccessMsg(
        `Generated similar RAG-grounded questions from "${doc.filename}". View them in AI Question Generator or Question Bank.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate similar questions");
    } finally {
      setGeneratingSimilar(false);
    }
  };

  const handleDeleteDoc = async (id: string) => {
    if (!window.confirm("Delete this document and its indexed chunks?")) return;
    try {
      await documentsApi.delete(id);
      setDocuments((prev) => prev.filter((d) => d.id !== id));
      if (activeDoc?.id === id) {
        setActiveDoc(null);
        setExtracted([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete document");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">Previous-Year Papers & RAG</h1>
            <p className="text-sm text-slate-400">
              Upload PDF, DOCX, or TXT papers to extract questions with page references and
              generate RAG-grounded practice sets.
            </p>
          </div>
          <button
            onClick={() => navigate("/question-bank")}
            className="rounded-xl border border-indigo-950 bg-[#0d142b] px-4 py-2 text-xs font-semibold text-indigo-300 hover:border-indigo-500/40 hover:text-white"
          >
            Open Question Bank →
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
            {error}
          </div>
        )}
        {successMsg && (
          <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-300">
            {successMsg}
          </div>
        )}

        {/* Drag & Drop Upload Area */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition ${
            dragging
              ? "border-indigo-400 bg-indigo-500/10"
              : "border-indigo-950 bg-[#0d142b]/70 hover:border-indigo-500/40"
          }`}
        >
          <UploadCloud className="mb-3 h-10 w-10 text-indigo-400" />
          <p className="text-sm font-semibold text-white">
            Drag & drop a previous-year paper here, or browse
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Supports PDF (with OCR for scanned pages), DOCX, and TXT up to 15 MB
          </p>
          <label className="mt-4 cursor-pointer rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-2.5 text-xs font-semibold text-white shadow-lg shadow-indigo-600/25 hover:from-blue-500 hover:to-purple-500">
            {uploading ? `Uploading (${uploadPct}%)...` : "Select File"}
            <input
              type="file"
              accept=".pdf,.docx,.txt"
              disabled={uploading}
              onChange={(e) => void handleFiles(e.target.files)}
              className="hidden"
            />
          </label>
          {uploading && (
            <div className="mt-4 h-2 w-full max-w-xs overflow-hidden rounded-full bg-slate-900">
              <div
                className="h-full bg-gradient-to-r from-blue-500 to-purple-500 transition-all"
                style={{ width: `${uploadPct}%` }}
              />
            </div>
          )}
        </div>

        {/* Search & Filter */}
        <div className="grid gap-3 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/80 p-4 sm:grid-cols-3">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search uploaded documents..."
              className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] py-2 pl-9 pr-3 text-sm text-white"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
          >
            <option value="">All Statuses</option>
            <option value="uploaded">Uploaded</option>
            <option value="processing">Processing</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
          </select>
        </div>

        {/* Uploaded Document List */}
        {loading ? (
          <div className="space-y-3">
            {[1, 2].map((i) => (
              <div key={i} className="h-24 animate-pulse rounded-2xl bg-slate-900" />
            ))}
          </div>
        ) : documents.length === 0 ? (
          <div className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/60 p-8 text-center text-sm text-slate-400">
            No documents uploaded yet.
          </div>
        ) : (
          <div className="space-y-3">
            {documents.map((doc) => (
              <motion.div
                key={doc.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5"
              >
                <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <FileText className="h-4 w-4 text-indigo-400" />
                      <span className="font-semibold text-white">{doc.filename}</span>
                      <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] font-bold uppercase text-slate-300">
                        {doc.file_type}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold capitalize ${
                          doc.status === "completed"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : doc.status === "failed"
                            ? "bg-rose-500/15 text-rose-300"
                            : "bg-blue-500/15 text-blue-300"
                        }`}
                      >
                        {doc.status}
                      </span>
                    </div>
                    <div className="text-xs text-slate-400">
                      {doc.page_count} page(s)
                      {doc.ocr_pages_count > 0 ? ` (${doc.ocr_pages_count} OCR)` : ""} ·{" "}
                      {doc.extracted_count} extracted · {doc.approved_count} approved
                    </div>
                    {doc.error_message && (
                      <div className="text-xs text-rose-300">{doc.error_message}</div>
                    )}
                    {(doc.status === "uploaded" || doc.status === "processing") && (
                      <div className="mt-2 flex items-center gap-2">
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-400" />
                        <div className="h-1.5 w-40 overflow-hidden rounded-full bg-slate-900">
                          <div
                            className="h-full bg-blue-500 transition-all"
                            style={{ width: `${doc.progress_percent}%` }}
                          />
                        </div>
                        <span className="text-xs text-slate-400">{doc.progress_percent}%</span>
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {doc.status === "completed" && (
                      <>
                        <button
                          onClick={() => void openDocumentQuestions(doc)}
                          className="rounded-xl border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-semibold text-indigo-200 hover:bg-indigo-500/25"
                        >
                          Review Extracted ({doc.extracted_count})
                        </button>
                        <button
                          disabled={generatingSimilar}
                          onClick={() => void handleGenerateSimilar(doc)}
                          className="inline-flex items-center gap-1 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          Generate Similar
                        </button>
                      </>
                    )}
                    <button
                      onClick={() => void handleDeleteDoc(doc.id)}
                      className="rounded-lg border border-indigo-950 bg-[#080d1e] p-2 text-slate-400 hover:border-rose-500/40 hover:text-rose-400"
                      title="Delete document"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              </motion.div>
            ))}
          </div>
        )}

        {/* Extracted Questions Preview */}
        {activeDoc && (
          <section className="space-y-4 rounded-2xl border border-indigo-500/30 bg-[#0d142b]/95 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-white">
                  Extracted Questions — {activeDoc.filename}
                </h2>
                <p className="text-xs text-slate-400">
                  Review page references, edit uncertain answers, and approve into your Question Bank.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={selectedTopicId}
                  onChange={(e) => setSelectedTopicId(e.target.value)}
                  className="rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-xs text-white"
                >
                  {topics.map((t) => (
                    <option key={t.id} value={t.id}>
                      Topic: {t.name}
                    </option>
                  ))}
                </select>
                <button
                  disabled={approving}
                  onClick={() => void handleApproveSelected()}
                  className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-60"
                >
                  {approving ? "Saving..." : "Approve Selected"}
                </button>
              </div>
            </div>

            {extracted.length === 0 ? (
              <p className="text-sm text-slate-400">No questions were extracted from this document.</p>
            ) : (
              <div className="space-y-3">
                {extracted.map((q) => (
                  <div
                    key={q.temp_id}
                    className="rounded-xl border border-indigo-950 bg-[#080d1e]/90 p-4"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-3">
                        <input
                          type="checkbox"
                          checked={Boolean(selectedIds[q.temp_id])}
                          onChange={(e) =>
                            setSelectedIds((prev) => ({ ...prev, [q.temp_id]: e.target.checked }))
                          }
                          className="mt-1 h-4 w-4"
                        />
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 font-semibold text-indigo-300">
                              {q.source_reference}
                            </span>
                            {q.validation_status === "valid" && (
                              <span className="inline-flex items-center gap-1 text-emerald-400">
                                <CheckCircle2 className="h-3.5 w-3.5" /> Valid
                              </span>
                            )}
                            {q.validation_status === "needs_review" && (
                              <span className="inline-flex items-center gap-1 text-amber-400">
                                <AlertTriangle className="h-3.5 w-3.5" /> Needs Review
                              </span>
                            )}
                            {q.validation_status === "rejected" && (
                              <span className="inline-flex items-center gap-1 text-rose-400">
                                <XCircle className="h-3.5 w-3.5" /> Rejected
                              </span>
                            )}
                          </div>
                          <h3 className="text-sm font-bold text-white">{q.title}</h3>
                          <p className="text-xs text-slate-300">{q.prompt}</p>
                        </div>
                      </div>

                      <button
                        onClick={() => setEditingItem(q)}
                        className="rounded-lg border border-indigo-950 p-1.5 text-slate-400 hover:text-white"
                      >
                        <Edit2 className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    {q.validation_issues.length > 0 && (
                      <ul className="mt-2 space-y-0.5 rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                        {q.validation_issues.map((iss, i) => (
                          <li key={i}>• {iss}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </div>

      {editingItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-2xl border border-indigo-950 bg-[#0d142b] p-6">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Edit Extracted Question</h3>
              <button onClick={() => setEditingItem(null)} className="text-slate-400">
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="space-y-3">
              <input
                type="text"
                value={editingItem.title}
                onChange={(e) => setEditingItem({ ...editingItem, title: e.target.value })}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              />
              <textarea
                rows={3}
                value={editingItem.prompt}
                onChange={(e) => setEditingItem({ ...editingItem, prompt: e.target.value })}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              />
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setEditingItem(null)}
                  className="rounded-xl border border-slate-700 px-4 py-2 text-xs text-slate-300"
                >
                  Cancel
                </button>
                <button
                  onClick={() => {
                    setExtracted((prev) =>
                      prev.map((x) => (x.temp_id === editingItem.temp_id ? editingItem : x))
                    );
                    setEditingItem(null);
                  }}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
                >
                  Save
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
