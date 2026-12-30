import { useEffect, useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  CheckCircle2,
  Edit2,
  Loader2,
  RefreshCw,
  Save,
  Sparkles,
  Timer,
  X,
  XCircle,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { aiApi, questionBankApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import type {
  AIJob,
  AIProviderName,
  GeneratedQuestionPreview,
  QuestionType,
  Topic,
} from "../types/api";

const JOB_ROLES = [
  "Software Development",
  "Python & Backend",
  "AI / Machine Learning",
  "Data & SQL",
  "Full-Stack Engineering",
];

const QUESTION_TYPES: { value: QuestionType; label: string }[] = [
  { value: "mcq", label: "MCQ" },
  { value: "output_prediction", label: "Output Prediction" },
  { value: "debugging", label: "Debugging" },
  { value: "coding", label: "Coding" },
];

export function AIQuestionGeneratorPage() {
  const navigate = useNavigate();
  const [topics, setTopics] = useState<Topic[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Generator form
  const [prompt, setPrompt] = useState("");
  const [jobRole, setJobRole] = useState(JOB_ROLES[0]);
  const [topicId, setTopicId] = useState("");
  const [difficulty, setDifficulty] = useState<"easy" | "medium" | "hard" | "mixed">("mixed");
  const [questionCount, setQuestionCount] = useState(5);
  const [selectedTypes, setSelectedTypes] = useState<QuestionType[]>(["mcq", "output_prediction"]);
  const [durationMinutes, setDurationMinutes] = useState(15);
  const [provider, setProvider] = useState<AIProviderName>("gemini");

  // Job & Preview state
  const [job, setJob] = useState<AIJob | null>(null);
  const [items, setItems] = useState<GeneratedQuestionPreview[]>([]);
  const [selectedIds, setSelectedIds] = useState<Record<string, boolean>>({});
  const [submitting, setSubmitting] = useState(false);
  const [approving, setApproving] = useState(false);
  const [assessmentTitle, setAssessmentTitle] = useState("");

  // Edit preview item modal
  const [editingItem, setEditingItem] = useState<GeneratedQuestionPreview | null>(null);

  useEffect(() => {
    async function loadTopics() {
      try {
        const list = await questionBankApi.listTopics();
        setTopics(list);
        if (list.length > 0) setTopicId(list[0].id);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load topics");
      }
    }
    void loadTopics();
  }, []);

  // Poll job while queued or running
  useEffect(() => {
    if (!job || (job.status !== "queued" && job.status !== "running")) return;

    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const updated = await aiApi.getJob(job.id);
          setJob(updated);
          if (updated.status === "completed") {
            const preview = await aiApi.getPreview(updated.id);
            setItems(preview.items);
            const initialSel: Record<string, boolean> = {};
            for (const it of preview.items) {
              initialSel[it.temp_id] = it.validation_status !== "rejected";
            }
            setSelectedIds(initialSel);
          } else if (updated.status === "failed") {
            setError(updated.error_message || "AI generation failed.");
          }
        } catch (err) {
          setError(err instanceof Error ? err.message : "Error polling AI job");
        }
      })();
    }, 1200);

    return () => window.clearInterval(timer);
  }, [job]);

  const toggleType = (qt: QuestionType) => {
    setSelectedTypes((prev) =>
      prev.includes(qt) ? (prev.length > 1 ? prev.filter((t) => t !== qt) : prev) : [...prev, qt]
    );
  };

  const handleGenerate = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setSubmitting(true);
    setItems([]);
    try {
      const created = await aiApi.generateQuestions({
        prompt,
        job_role: jobRole,
        topic_id: topicId,
        difficulty,
        question_count: questionCount,
        question_types: selectedTypes,
        duration_minutes: durationMinutes,
        provider,
      });
      setJob(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start AI generation");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegenerate = async () => {
    if (!job) return;
    setError(null);
    setSuccessMsg(null);
    try {
      const nextJob = await aiApi.regenerate(job.id, provider);
      setJob(nextJob);
      setItems([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to regenerate");
    }
  };

  const handleApprove = async (createAssessment: boolean) => {
    if (!job) return;
    const chosen = items.filter((it) => selectedIds[it.temp_id]);
    if (chosen.length === 0) {
      setError("Select at least one valid question to approve.");
      return;
    }

    setApproving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const res = await aiApi.approve(job.id, {
        items: chosen.map((it) => ({
          temp_id: it.temp_id,
          title: it.title,
          prompt: it.prompt,
          question_type: it.question_type,
          difficulty: it.difficulty,
          code_snippet: it.code_snippet,
          options: it.options,
          correct_answer: it.correct_answer,
          explanation: it.explanation,
          marks: it.marks,
          estimated_time_seconds: it.estimated_time_seconds,
        })),
        create_assessment: createAssessment,
        assessment_title: assessmentTitle.trim() || undefined,
        duration_minutes: durationMinutes,
      });

      if (res.assessment_id) {
        navigate("/assessments");
      } else {
        setSuccessMsg(`Saved ${res.saved_question_ids.length} approved questions to your Question Bank.`);
        const updatedJob = await aiApi.getJob(job.id);
        setJob(updatedJob);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve questions");
    } finally {
      setApproving(false);
    }
  };

  const isRunning = job?.status === "queued" || job?.status === "running";

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-purple-500/30 bg-purple-500/10 px-3 py-1 text-xs font-semibold text-purple-300">
            <Sparkles className="h-3.5 w-3.5" />
            Phase 3 · AI Question Generator
          </div>
          <h1 className="mt-2 text-2xl font-bold text-white">AI Question Generator</h1>
          <p className="text-sm text-slate-400">
            Generate structured interview questions, validate them independently, edit if needed,
            and approve into your Question Bank or a new Assessment.
          </p>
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

        {/* Configuration Form */}
        <form
          onSubmit={handleGenerate}
          className="space-y-4 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-6"
        >
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Custom Prompt / Focus Areas
            </label>
            <textarea
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="e.g., Focus on Python decorators, async/await, and SQL window functions for backend freshers..."
              className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none focus:border-indigo-500"
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Job Role</label>
              <select
                value={jobRole}
                onChange={(e) => setJobRole(e.target.value)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                {JOB_ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Topic</label>
              <select
                required
                value={topicId}
                onChange={(e) => setTopicId(e.target.value)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                {topics.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Difficulty</label>
              <select
                value={difficulty}
                onChange={(e) =>
                  setDifficulty(e.target.value as "easy" | "medium" | "hard" | "mixed")
                }
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="mixed">Mixed</option>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">LLM Provider</label>
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value as AIProviderName)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="gemini">Google Gemini</option>
                <option value="openai">OpenAI</option>
              </select>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Question Count (1–20)
              </label>
              <input
                type="number"
                min={1}
                max={20}
                value={questionCount}
                onChange={(e) => setQuestionCount(Number(e.target.value))}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Assessment Duration (mins)
              </label>
              <input
                type="number"
                min={1}
                max={240}
                value={durationMinutes}
                onChange={(e) => setDurationMinutes(Number(e.target.value))}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Question Types
              </label>
              <div className="flex flex-wrap gap-1.5">
                {QUESTION_TYPES.map((qt) => (
                  <button
                    key={qt.value}
                    type="button"
                    onClick={() => toggleType(qt.value)}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                      selectedTypes.includes(qt.value)
                        ? "border-indigo-500 bg-indigo-500/20 text-indigo-200"
                        : "border-indigo-950 bg-[#080d1e] text-slate-400"
                    }`}
                  >
                    {qt.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            {job && (
              <button
                type="button"
                disabled={isRunning}
                onClick={() => void handleRegenerate()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-950 bg-[#080d1e] px-4 py-2.5 text-sm font-semibold text-slate-200 hover:border-indigo-500/50 disabled:opacity-50"
              >
                <RefreshCw className="h-4 w-4" />
                Regenerate
              </button>
            )}
            <button
              type="submit"
              disabled={submitting || isRunning}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:from-blue-500 hover:to-purple-500 disabled:opacity-60"
            >
              {isRunning ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Generating ({job?.status})...
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Generate Questions
                </>
              )}
            </button>
          </div>
        </form>

        {/* Job Status & Token Usage */}
        {job && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/80 px-5 py-3.5 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-slate-300">
                Job Status:{" "}
                <strong className="uppercase text-indigo-300">{job.status}</strong>
              </span>
              <span className="text-slate-400">
                Provider: {job.provider} ({job.model_name})
              </span>
              {job.total_generated > 0 && (
                <span className="text-slate-300">
                  Valid: <strong className="text-emerald-400">{job.valid_count}</strong> · Needs
                  Review: <strong className="text-amber-400">{job.needs_review_count}</strong> ·
                  Rejected: <strong className="text-rose-400">{job.rejected_count}</strong>
                </span>
              )}
            </div>
            {job.token_usage && (
              <span className="text-slate-400">
                Tokens: {job.token_usage.total_tokens} (~${job.token_usage.estimated_cost_usd.toFixed(5)})
              </span>
            )}
          </div>
        )}

        {/* Preview & Approval */}
        {items.length > 0 && (
          <section className="space-y-4">
            <div className="flex flex-col justify-between gap-3 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5 sm:flex-row sm:items-center">
              <div className="flex-1">
                <label className="mb-1 block text-xs font-medium text-slate-400">
                  Optional Assessment Title (when creating an assessment)
                </label>
                <input
                  type="text"
                  value={assessmentTitle}
                  onChange={(e) => setAssessmentTitle(e.target.value)}
                  placeholder="e.g., AI Practice Set — Python & SQL"
                  className="w-full max-w-md rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={approving}
                  onClick={() => void handleApprove(false)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-4 py-2.5 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-60"
                >
                  <Save className="h-4 w-4" />
                  Approve & Save to Bank
                </button>
                <button
                  type="button"
                  disabled={approving}
                  onClick={() => void handleApprove(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-2.5 text-xs font-semibold text-white hover:from-blue-500 hover:to-purple-500 disabled:opacity-60"
                >
                  <Timer className="h-4 w-4" />
                  Approve & Create Assessment
                </button>
              </div>
            </div>

            <div className="space-y-3">
              {items.map((item) => {
                const checked = Boolean(selectedIds[item.temp_id]);
                return (
                  <motion.div
                    key={item.temp_id}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    className={`rounded-2xl border p-5 ${
                      checked
                        ? "border-indigo-500/40 bg-[#0d142b]/95"
                        : "border-indigo-950/60 bg-[#0d142b]/60 opacity-75"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="flex items-start gap-3">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setSelectedIds((prev) => ({
                              ...prev,
                              [item.temp_id]: e.target.checked,
                            }))
                          }
                          className="mt-1 h-4 w-4"
                        />
                        <div className="space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            {item.validation_status === "valid" && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-semibold text-emerald-300">
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Valid
                              </span>
                            )}
                            {item.validation_status === "needs_review" && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 font-semibold text-amber-300">
                                <AlertTriangle className="h-3.5 w-3.5" />
                                Needs Review
                              </span>
                            )}
                            {item.validation_status === "rejected" && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 font-semibold text-rose-300">
                                <XCircle className="h-3.5 w-3.5" />
                                Rejected
                              </span>
                            )}
                            <span className="rounded-full bg-blue-500/15 px-2.5 py-0.5 font-semibold uppercase text-blue-300">
                              {item.question_type.replace("_", " ")}
                            </span>
                            <span className="rounded-full bg-purple-500/15 px-2.5 py-0.5 font-semibold capitalize text-purple-300">
                              {item.difficulty}
                            </span>
                            <span className="text-slate-400">
                              {item.marks} mark(s) · ~{item.estimated_time_seconds}s
                            </span>
                          </div>
                          <h3 className="text-base font-bold text-white">{item.title}</h3>
                          <p className="text-sm text-slate-300">{item.prompt}</p>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => setEditingItem(item)}
                        className="rounded-lg border border-indigo-950 bg-[#080d1e] p-2 text-slate-300 hover:border-indigo-500/40 hover:text-white"
                        title="Edit before approving"
                      >
                        <Edit2 className="h-4 w-4" />
                      </button>
                    </div>

                    {item.validation_issues.length > 0 && (
                      <ul className="mt-3 space-y-1 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                        {item.validation_issues.map((issue, idx) => (
                          <li key={idx}>• {issue}</li>
                        ))}
                      </ul>
                    )}
                  </motion.div>
                );
              })}
            </div>
          </section>
        )}
      </div>

      {/* Edit Preview Modal */}
      {editingItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-indigo-950 bg-[#0d142b] p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-lg font-bold text-white">Edit Generated Question</h3>
              <button
                onClick={() => setEditingItem(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Title</label>
                <input
                  type="text"
                  value={editingItem.title}
                  onChange={(e) =>
                    setEditingItem({ ...editingItem, title: e.target.value })
                  }
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Prompt</label>
                <textarea
                  rows={3}
                  value={editingItem.prompt}
                  onChange={(e) =>
                    setEditingItem({ ...editingItem, prompt: e.target.value })
                  }
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Explanation</label>
                <textarea
                  rows={2}
                  value={editingItem.explanation ?? ""}
                  onChange={(e) =>
                    setEditingItem({ ...editingItem, explanation: e.target.value })
                  }
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingItem(null)}
                  className="rounded-xl border border-slate-700 px-4 py-2 text-xs text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setItems((prev) =>
                      prev.map((it) =>
                        it.temp_id === editingItem.temp_id ? editingItem : it
                      )
                    );
                    setEditingItem(null);
                  }}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
                >
                  Save Changes
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
