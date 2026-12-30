import { useCallback, useEffect, useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { Play, Plus, Timer, Trophy, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { assessmentApi, questionBankApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import type {
  AssessmentSummary,
  DifficultyLevel,
  QuestionType,
  Topic,
} from "../types/api";

const QUESTION_TYPES: { value: QuestionType; label: string }[] = [
  { value: "mcq", label: "MCQ" },
  { value: "output_prediction", label: "Output Prediction" },
  { value: "debugging", label: "Debugging" },
  { value: "coding", label: "Coding" },
];

export function AssessmentsPage() {
  const navigate = useNavigate();
  const [assessments, setAssessments] = useState<AssessmentSummary[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);

  // Form state
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [questionCount, setQuestionCount] = useState(5);
  const [durationMinutes, setDurationMinutes] = useState(15);
  const [difficulty, setDifficulty] = useState<"mixed" | DifficultyLevel>("mixed");
  const [selectedTopics, setSelectedTopics] = useState<string[]>([]);
  const [selectedTypes, setSelectedTypes] = useState<QuestionType[]>([]);
  const [randomize, setRandomize] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, topicList] = await Promise.all([
        assessmentApi.listAssessments(),
        questionBankApi.listTopics(),
      ]);
      setAssessments(list);
      setTopics(topicList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load assessments");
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

  const toggleType = (qt: QuestionType) => {
    setSelectedTypes((prev) =>
      prev.includes(qt) ? prev.filter((t) => t !== qt) : [...prev, qt]
    );
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      await assessmentApi.createAssessment({
        title,
        description: description.trim() ? description : null,
        question_count: questionCount,
        duration_minutes: durationMinutes,
        difficulty,
        topic_ids: selectedTopics,
        question_types: selectedTypes,
        randomize_questions: randomize,
      });
      setShowCreate(false);
      setTitle("");
      setDescription("");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create assessment");
    } finally {
      setCreating(false);
    }
  };

  const handleStartOrResume = async (assessment: AssessmentSummary) => {
    setError(null);
    try {
      const attempt = await assessmentApi.startAssessment(assessment.id);
      navigate(`/attempts/${attempt.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start assessment");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">Assessment Arena</h1>
            <p className="text-sm text-slate-400">
              Configure timed mock exams from your Question Bank with server-authoritative timers.
            </p>
          </div>
          <button
            onClick={() => setShowCreate(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:from-blue-500 hover:to-purple-500"
          >
            <Plus className="h-4 w-4" />
            Create Assessment
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
            {error}
          </div>
        )}

        {loading ? (
          <div className="grid gap-4 md:grid-cols-2">
            {[1, 2].map((i) => (
              <div key={i} className="h-40 animate-pulse rounded-2xl bg-slate-900" />
            ))}
          </div>
        ) : assessments.length === 0 ? (
          <div className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/60 p-10 text-center">
            <p className="text-sm text-slate-400">
              No assessments configured yet. Click <strong>Create Assessment</strong> to build one
              from your Question Bank.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {assessments.map((a) => (
              <motion.div
                key={a.id}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="flex flex-col justify-between rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5"
              >
                <div>
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 font-semibold capitalize text-indigo-300">
                      {a.difficulty}
                    </span>
                    <span className="flex items-center gap-1 text-slate-400">
                      <Timer className="h-3.5 w-3.5 text-blue-400" />
                      {a.duration_minutes} mins · {a.question_count} Qs · {a.total_marks} marks
                    </span>
                  </div>
                  <h3 className="mt-3 text-lg font-bold text-white">{a.title}</h3>
                  {a.description && (
                    <p className="mt-1 text-sm text-slate-400">{a.description}</p>
                  )}
                </div>

                <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-indigo-950 pt-4">
                  <button
                    onClick={() => void handleStartOrResume(a)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-2 text-xs font-semibold text-white transition hover:from-blue-500 hover:to-purple-500"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {a.latest_attempt_status === "in_progress" ? "Resume Exam" : "Start Exam"}
                  </button>

                  {a.latest_attempt_id && a.latest_attempt_status !== "in_progress" && (
                    <button
                      onClick={() => navigate(`/attempts/${a.latest_attempt_id}/result`)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/20"
                    >
                      <Trophy className="h-3.5 w-3.5" />
                      View Last Result
                    </button>
                  )}
                </div>
              </motion.div>
            ))}
          </div>
        )}
      </div>

      {/* Create Assessment Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-indigo-950 bg-[#0d142b] p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-bold text-white">Create Assessment</h2>
              <button
                onClick={() => setShowCreate(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Title</label>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., Python & SQL Timed Mock #1"
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Description (optional)
                </label>
                <textarea
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Question Count
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={questionCount}
                    onChange={(e) => setQuestionCount(Number(e.target.value))}
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Duration (mins)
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
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Difficulty
                  </label>
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as "mixed" | DifficultyLevel)}
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                  >
                    <option value="mixed">Mixed</option>
                    <option value="easy">Easy</option>
                    <option value="medium">Medium</option>
                    <option value="hard">Hard</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Topics (leave empty for all)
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

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Question Types (leave empty for all)
                </label>
                <div className="flex flex-wrap gap-2">
                  {QUESTION_TYPES.map((qt) => (
                    <button
                      key={qt.value}
                      type="button"
                      onClick={() => toggleType(qt.value)}
                      className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                        selectedTypes.includes(qt.value)
                          ? "border-purple-500 bg-purple-500/20 text-purple-200"
                          : "border-indigo-950 bg-[#080d1e] text-slate-400"
                      }`}
                    >
                      {qt.label}
                    </button>
                  ))}
                </div>
              </div>

              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={randomize}
                  onChange={(e) => setRandomize(e.target.checked)}
                />
                Randomize question selection
              </label>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreate(false)}
                  className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating}
                  className="rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-2 text-sm font-semibold text-white disabled:opacity-60"
                >
                  {creating ? "Creating..." : "Create Assessment"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </AppShell>
  );
}
