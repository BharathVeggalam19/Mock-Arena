import { useCallback, useEffect, useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { BrainCircuit, Loader2, Play, Sparkles, Trophy } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { documentsApi, interviewsApi, questionBankApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import { StatCard } from "../components/StatCard";
import type {
  AIProviderName,
  DocumentSummary,
  InterviewDifficulty,
  InterviewExperience,
  InterviewQuestionSource,
  InterviewStatsSummary,
  InterviewType,
  Topic,
} from "../types/api";

const PRESET_ROLES = [
  "Python Developer",
  "Backend Developer",
  "Full Stack Developer",
  "AI/ML Engineer",
  "Data Analyst",
  "Software Developer",
  "Custom",
];

export function InterviewsSetupPage() {
  const navigate = useNavigate();
  const [stats, setStats] = useState<InterviewStatsSummary | null>(null);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Configuration state
  const [rolePreset, setRolePreset] = useState("Python Developer");
  const [customRole, setCustomRole] = useState("");
  const [experience, setExperience] = useState<InterviewExperience>("fresher");
  const [difficulty, setDifficulty] = useState<InterviewDifficulty>("mixed");
  const [interviewType, setInterviewType] = useState<InterviewType>("technical");
  const [duration, setDuration] = useState<15 | 30 | 45 | 60>(30);
  const [questionCount, setQuestionCount] = useState(5);
  const [source, setSource] = useState<InterviewQuestionSource>("ai");
  const [selectedTopics, setSelectedTopics] = useState<string[]>([]);
  const [documentId, setDocumentId] = useState("");
  const [provider, setProvider] = useState<AIProviderName>("gemini");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [st, topicList, docList] = await Promise.all([
        interviewsApi.list(),
        questionBankApi.listTopics(),
        documentsApi.list({ status: "completed" }),
      ]);
      setStats(st);
      setTopics(topicList);
      setDocuments(docList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load interviews");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const toggleTopic = (id: string) => {
    setSelectedTopics((prev) =>
      prev.includes(id) ? prev.filter((t) => t !== id) : [...prev, id]
    );
  };

  const handleCreateAndStart = async (e: FormEvent) => {
    e.preventDefault();
    const role = rolePreset === "Custom" ? customRole.trim() : rolePreset;
    if (role.length < 2) {
      setError("Please enter a valid target role.");
      return;
    }

    setStarting(true);
    setError(null);
    try {
      const created = await interviewsApi.create({
        role,
        experience_level: experience,
        difficulty,
        interview_type: interviewType,
        duration_minutes: duration,
        question_count: questionCount,
        question_source: source,
        topic_ids: selectedTopics,
        document_id: documentId || null,
        provider,
      });
      await interviewsApi.start(created.id);
      navigate(`/interviews/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start interview");
      setStarting(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-purple-500/30 bg-purple-500/10 px-3 py-1 text-xs font-semibold text-purple-300">
            <BrainCircuit className="h-3.5 w-3.5" />
            Phase 6 · Conversational AI Mock Interview Arena
          </div>
          <h1 className="mt-2 text-2xl font-bold text-white">AI Mock Interview</h1>
          <p className="text-sm text-slate-400">
            Configure your role, interview type, duration, and question source for a live adaptive
            AI interview with rubric-based feedback.
          </p>
        </div>

        {/* Summary Stats */}
        <div className="grid gap-4 sm:grid-cols-3">
          <StatCard
            label="Interviews Completed"
            value={stats?.interviews_completed ?? 0}
            subtext="Completed sessions"
            icon={BrainCircuit}
            accentClass="bg-purple-500/15 text-purple-400"
          />
          <StatCard
            label="Best Interview Score"
            value={stats?.best_score !== null && stats?.best_score !== undefined ? `${stats.best_score}/100` : "—"}
            subtext="Highest session score"
            icon={Trophy}
            accentClass="bg-emerald-500/15 text-emerald-400"
          />
          <StatCard
            label="Average Score"
            value={stats?.average_score !== null && stats?.average_score !== undefined ? `${stats.average_score}/100` : "—"}
            subtext="Across completed interviews"
            icon={Sparkles}
            accentClass="bg-blue-500/15 text-blue-400"
          />
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
            {error}
          </div>
        )}

        {/* Setup Form */}
        <motion.form
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          onSubmit={handleCreateAndStart}
          className="space-y-4 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-6"
        >
          <h2 className="text-lg font-bold text-white">Configure Interview</h2>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Job Role</label>
              <select
                value={rolePreset}
                onChange={(e) => setRolePreset(e.target.value)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                {PRESET_ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>

            {rolePreset === "Custom" && (
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Custom Role</label>
                <input
                  type="text"
                  required
                  value={customRole}
                  onChange={(e) => setCustomRole(e.target.value)}
                  placeholder="e.g., Site Reliability Engineer"
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Experience</label>
              <select
                value={experience}
                onChange={(e) => setExperience(e.target.value as InterviewExperience)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="fresher">Fresher</option>
                <option value="0-1 years">0–1 years</option>
                <option value="1-2 years">1–2 years</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Interview Type</label>
              <select
                value={interviewType}
                onChange={(e) => setInterviewType(e.target.value as InterviewType)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="technical">Technical</option>
                <option value="hr">HR / Behavioral</option>
                <option value="coding">Coding</option>
                <option value="mixed">Mixed</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Difficulty</label>
              <select
                value={difficulty}
                onChange={(e) => setDifficulty(e.target.value as InterviewDifficulty)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="mixed">Mixed (Adaptive)</option>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Duration</label>
              <select
                value={duration}
                onChange={(e) => setDuration(Number(e.target.value) as 15 | 30 | 45 | 60)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value={15}>15 minutes</option>
                <option value={30}>30 minutes</option>
                <option value={45}>45 minutes</option>
                <option value={60}>60 minutes</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Questions (1–15)
              </label>
              <input
                type="number"
                min={1}
                max={15}
                value={questionCount}
                onChange={(e) => setQuestionCount(Number(e.target.value))}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Question Source
              </label>
              <select
                value={source}
                onChange={(e) => setSource(e.target.value as InterviewQuestionSource)}
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="ai">AI-Generated</option>
                <option value="question_bank">Existing Question Bank</option>
                <option value="documents">Uploaded Documents</option>
                <option value="rag">RAG-Grounded</option>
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

          {(source === "documents" || source === "rag") && documents.length > 0 && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Source Document (optional)
              </label>
              <select
                value={documentId}
                onChange={(e) => setDocumentId(e.target.value)}
                className="w-full max-w-md rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
              >
                <option value="">All uploaded documents</option>
                {documents.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.filename}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Topics (optional)
            </label>
            <div className="flex flex-wrap gap-2">
              {topics.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => toggleTopic(t.id)}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                    selectedTopics.includes(t.id)
                      ? "border-indigo-500 bg-indigo-500/20 text-indigo-200"
                      : "border-indigo-950 bg-[#080d1e] text-slate-400"
                  }`}
                >
                  {t.name}
                </button>
              ))}
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <button
              type="submit"
              disabled={starting}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 hover:from-blue-500 hover:to-purple-500 disabled:opacity-60"
            >
              {starting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Preparing Interview...
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" />
                  Start Mock Interview
                </>
              )}
            </button>
          </div>
        </motion.form>

        {/* Interview History */}
        <section className="space-y-3">
          <h2 className="text-lg font-semibold text-white">Recent Interviews</h2>
          {loading ? (
            <div className="h-24 animate-pulse rounded-2xl bg-slate-900" />
          ) : !stats || stats.sessions.length === 0 ? (
            <div className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/60 p-6 text-center text-sm text-slate-400">
              No mock interviews yet. Configure one above to get started.
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {stats.sessions.map((s) => (
                <div
                  key={s.id}
                  className="flex items-center justify-between rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-4"
                >
                  <div>
                    <div className="text-sm font-bold text-white">
                      {s.role} · <span className="capitalize">{s.interview_type}</span>
                    </div>
                    <div className="mt-1 text-xs text-slate-400">
                      Status: <strong className="uppercase text-indigo-300">{s.status}</strong>
                      {s.overall_score !== null ? ` · Score: ${s.overall_score}/100` : ""}
                      {s.xp_awarded > 0 ? ` · +${s.xp_awarded} XP` : ""}
                    </div>
                  </div>
                  <button
                    onClick={() =>
                      navigate(
                        s.status === "in_progress" || s.status === "paused"
                          ? `/interviews/${s.id}`
                          : `/interviews/${s.id}/feedback`
                      )
                    }
                    className="rounded-xl border border-indigo-500/40 bg-indigo-500/15 px-3.5 py-2 text-xs font-semibold text-indigo-200 hover:bg-indigo-500/25"
                  >
                    {s.status === "in_progress" ? "Resume" : "View Feedback"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
