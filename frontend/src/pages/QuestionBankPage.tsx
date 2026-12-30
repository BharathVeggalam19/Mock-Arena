import { useCallback, useEffect, useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { Edit2, Plus, Search, Trash2, X } from "lucide-react";
import { questionBankApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import type {
  DifficultyLevel,
  Question,
  QuestionCreatePayload,
  QuestionOption,
  QuestionType,
  Topic,
} from "../types/api";

const QUESTION_TYPES: { value: QuestionType; label: string }[] = [
  { value: "mcq", label: "Multiple Choice (MCQ)" },
  { value: "output_prediction", label: "Output Prediction" },
  { value: "debugging", label: "Debugging" },
  { value: "coding", label: "Coding" },
];

const DIFFICULTIES: DifficultyLevel[] = ["easy", "medium", "hard"];

const DEFAULT_OPTIONS: QuestionOption[] = [
  { id: "a", text: "" },
  { id: "b", text: "" },
  { id: "c", text: "" },
  { id: "d", text: "" },
];

export function QuestionBankPage() {
  const [topics, setTopics] = useState<Topic[]>([]);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [filterTopic, setFilterTopic] = useState("");
  const [filterType, setFilterType] = useState("");
  const [filterDifficulty, setFilterDifficulty] = useState("");
  const [search, setSearch] = useState("");

  // Modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Question | null>(null);
  const [saving, setSaving] = useState(false);

  // Form fields
  const [topicId, setTopicId] = useState("");
  const [questionType, setQuestionType] = useState<QuestionType>("mcq");
  const [difficulty, setDifficulty] = useState<DifficultyLevel>("medium");
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [codeSnippet, setCodeSnippet] = useState("");
  const [options, setOptions] = useState<QuestionOption[]>(DEFAULT_OPTIONS);
  const [correctOptionId, setCorrectOptionId] = useState("a");
  const [expectedText, setExpectedText] = useState("");
  const [explanation, setExplanation] = useState("");
  const [marks, setMarks] = useState(1);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [topicList, questionList] = await Promise.all([
        questionBankApi.listTopics(),
        questionBankApi.listQuestions({
          topic_id: filterTopic || undefined,
          question_type: filterType || undefined,
          difficulty: filterDifficulty || undefined,
          search: search || undefined,
        }),
      ]);
      setTopics(topicList);
      setQuestions(questionList);
      if (!topicId && topicList.length > 0) {
        setTopicId(topicList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Question Bank");
    } finally {
      setLoading(false);
    }
  }, [filterTopic, filterType, filterDifficulty, search, topicId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const openCreateModal = () => {
    setEditing(null);
    setTopicId(topics[0]?.id ?? "");
    setQuestionType("mcq");
    setDifficulty("medium");
    setTitle("");
    setPrompt("");
    setCodeSnippet("");
    setOptions(DEFAULT_OPTIONS.map((o) => ({ ...o, text: "" })));
    setCorrectOptionId("a");
    setExpectedText("");
    setExplanation("");
    setMarks(1);
    setModalOpen(true);
  };

  const openEditModal = (q: Question) => {
    setEditing(q);
    setTopicId(q.topic_id);
    setQuestionType(q.question_type);
    setDifficulty(q.difficulty);
    setTitle(q.title);
    setPrompt(q.prompt);
    setCodeSnippet(q.code_snippet ?? "");
    if (q.question_type === "mcq" && q.options) {
      setOptions(q.options);
      setCorrectOptionId(String(q.correct_answer.option_id ?? "a"));
      setExpectedText("");
    } else {
      setOptions(DEFAULT_OPTIONS.map((o) => ({ ...o, text: "" })));
      setExpectedText(
        String(
          q.question_type === "output_prediction"
            ? q.correct_answer.expected_output ?? ""
            : q.correct_answer.expected_answer ?? ""
        )
      );
    }
    setExplanation(q.explanation ?? "");
    setMarks(q.marks);
    setModalOpen(true);
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const correct_answer =
        questionType === "mcq"
          ? { option_id: correctOptionId }
          : questionType === "output_prediction"
          ? { expected_output: expectedText.trim() }
          : { expected_answer: expectedText.trim() };

      const payload: QuestionCreatePayload = {
        topic_id: topicId,
        question_type: questionType,
        difficulty,
        title,
        prompt,
        code_snippet: codeSnippet.trim() ? codeSnippet : null,
        options: questionType === "mcq" ? options.filter((o) => o.text.trim()) : null,
        correct_answer,
        explanation: explanation.trim() ? explanation : null,
        marks,
      };

      if (editing) {
        await questionBankApi.updateQuestion(editing.id, payload);
      } else {
        await questionBankApi.createQuestion(payload);
      }
      setModalOpen(false);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save question");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm("Delete this question from your Question Bank?")) return;
    try {
      await questionBankApi.deleteQuestion(id);
      setQuestions((prev) => prev.filter((q) => q.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete question");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">Question Bank</h1>
            <p className="text-sm text-slate-400">
              Manage MCQ, output prediction, debugging, and coding questions for assessments.
            </p>
          </div>
          <button
            onClick={openCreateModal}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:from-blue-500 hover:to-purple-500"
          >
            <Plus className="h-4 w-4" />
            Add Question
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
            {error}
          </div>
        )}

        {/* Filters */}
        <div className="grid gap-3 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/80 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search questions..."
              className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 outline-none focus:border-indigo-500"
            />
          </div>
          <select
            value={filterTopic}
            onChange={(e) => setFilterTopic(e.target.value)}
            className="rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white outline-none focus:border-indigo-500"
          >
            <option value="">All Topics</option>
            {topics.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
          <select
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
            className="rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white outline-none focus:border-indigo-500"
          >
            <option value="">All Types</option>
            {QUESTION_TYPES.map((qt) => (
              <option key={qt.value} value={qt.value}>
                {qt.label}
              </option>
            ))}
          </select>
          <select
            value={filterDifficulty}
            onChange={(e) => setFilterDifficulty(e.target.value)}
            className="rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white outline-none focus:border-indigo-500"
          >
            <option value="">All Difficulties</option>
            {DIFFICULTIES.map((d) => (
              <option key={d} value={d}>
                {d.charAt(0).toUpperCase() + d.slice(1)}
              </option>
            ))}
          </select>
        </div>

        {/* Questions List */}
        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-24 animate-pulse rounded-2xl bg-slate-900" />
            ))}
          </div>
        ) : questions.length === 0 ? (
          <div className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/60 p-10 text-center">
            <p className="text-sm text-slate-400">
              No questions found. Add questions to your Question Bank to build timed assessments.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {questions.map((q) => (
              <motion.div
                key={q.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5"
              >
                <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 font-semibold text-indigo-300">
                        {q.topic_name ?? "Topic"}
                      </span>
                      <span className="rounded-full bg-blue-500/15 px-2.5 py-0.5 font-semibold uppercase text-blue-300">
                        {q.question_type.replace("_", " ")}
                      </span>
                      <span className="rounded-full bg-purple-500/15 px-2.5 py-0.5 font-semibold capitalize text-purple-300">
                        {q.difficulty}
                      </span>
                      <span className="text-slate-400">{q.marks} mark{q.marks > 1 ? "s" : ""}</span>
                    </div>
                    <h3 className="text-base font-semibold text-white">{q.title}</h3>
                    <p className="text-sm text-slate-300">{q.prompt}</p>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      onClick={() => openEditModal(q)}
                      className="rounded-lg border border-indigo-950 bg-[#080d1e] p-2 text-slate-300 hover:border-indigo-500/40 hover:text-white"
                      title="Edit"
                    >
                      <Edit2 className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() => void handleDelete(q.id)}
                      className="rounded-lg border border-indigo-950 bg-[#080d1e] p-2 text-slate-300 hover:border-rose-500/40 hover:text-rose-400"
                      title="Delete"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              </motion.div>
            ))}
          </div>
        )}
      </div>

      {/* Create/Edit Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-indigo-950 bg-[#0d142b] p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-bold text-white">
                {editing ? "Edit Question" : "Add Question"}
              </h2>
              <button
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-3">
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
                  <label className="mb-1 block text-xs font-medium text-slate-300">Type</label>
                  <select
                    value={questionType}
                    onChange={(e) => setQuestionType(e.target.value as QuestionType)}
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                  >
                    {QUESTION_TYPES.map((qt) => (
                      <option key={qt.value} value={qt.value}>
                        {qt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">Difficulty</label>
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as DifficultyLevel)}
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                  >
                    {DIFFICULTIES.map((d) => (
                      <option key={d} value={d}>
                        {d.charAt(0).toUpperCase() + d.slice(1)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-4">
                <div className="sm:col-span-3">
                  <label className="mb-1 block text-xs font-medium text-slate-300">Title</label>
                  <input
                    type="text"
                    required
                    minLength={3}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g., Python List Comprehension Output"
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">Marks</label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={marks}
                    onChange={(e) => setMarks(Number(e.target.value))}
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">Prompt</label>
                <textarea
                  required
                  minLength={5}
                  rows={3}
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  placeholder="Enter the full question statement..."
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Code Snippet (optional)
                </label>
                <textarea
                  rows={3}
                  value={codeSnippet}
                  onChange={(e) => setCodeSnippet(e.target.value)}
                  placeholder="def solve(): ..."
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 font-mono text-xs text-cyan-200"
                />
              </div>

              {questionType === "mcq" ? (
                <div className="space-y-2">
                  <label className="block text-xs font-medium text-slate-300">
                    Options (select the correct option)
                  </label>
                  {options.map((opt, idx) => (
                    <div key={opt.id} className="flex items-center gap-2">
                      <input
                        type="radio"
                        name="correct_opt"
                        checked={correctOptionId === opt.id}
                        onChange={() => setCorrectOptionId(opt.id)}
                      />
                      <span className="w-6 text-xs font-bold uppercase text-slate-400">
                        {opt.id}.
                      </span>
                      <input
                        type="text"
                        required={idx < 2}
                        value={opt.text}
                        onChange={(e) => {
                          const val = e.target.value;
                          setOptions((prev) =>
                            prev.map((item) =>
                              item.id === opt.id ? { ...item, text: val } : item
                            )
                          );
                        }}
                        placeholder={`Option ${opt.id.toUpperCase()}`}
                        className="flex-1 rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-1.5 text-sm text-white"
                      />
                    </div>
                  ))}
                </div>
              ) : (
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    {questionType === "output_prediction"
                      ? "Expected Exact Output"
                      : "Expected Answer / Fix"}
                  </label>
                  <textarea
                    required
                    rows={2}
                    value={expectedText}
                    onChange={(e) => setExpectedText(e.target.value)}
                    placeholder="Exact expected output or solution..."
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 font-mono text-xs text-emerald-200"
                  />
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Explanation (shown after submission)
                </label>
                <textarea
                  rows={2}
                  value={explanation}
                  onChange={(e) => setExplanation(e.target.value)}
                  placeholder="Why is this answer correct?"
                  className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] px-3 py-2 text-sm text-white"
                />
              </div>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-xl border border-slate-700 px-4 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-2 text-sm font-semibold text-white disabled:opacity-60"
                >
                  {saving ? "Saving..." : editing ? "Update Question" : "Create Question"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </AppShell>
  );
}
