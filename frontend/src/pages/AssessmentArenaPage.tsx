import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cloud,
  CloudOff,
  Code2,
  Loader2,
  Send,
} from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import { assessmentApi } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { AnswerSaveItem, AttemptState } from "../types/api";

type SaveStatus = "saved" | "saving" | "offline";

function formatClock(totalSeconds: number): string {
  const s = Math.max(0, totalSeconds);
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function AssessmentArenaPage() {
  const { attemptId } = useParams<{ attemptId: string }>();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();

  const [attempt, setAttempt] = useState<AttemptState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);

  // Local map of answers & review flags
  const [answersMap, setAnswersMap] = useState<Record<string, Record<string, unknown> | null>>({});
  const [reviewMap, setReviewMap] = useState<Record<string, boolean>>({});
  const [saveStatus, setSaveStatus] = useState<SaveStatus>("saved");

  // Server-synchronized timer
  const [remainingSeconds, setRemainingSeconds] = useState<number>(0);
  const serverOffsetMsRef = useRef<number>(0);
  const expiresAtMsRef = useRef<number>(0);
  const autoSubmitTriggeredRef = useRef(false);

  // Pending saves queue for network interruption / debounce
  const pendingQueueRef = useRef<Record<string, AnswerSaveItem>>({});
  const debounceTimerRef = useRef<number | null>(null);

  // Submission confirmation modal
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const flushPendingSaves = useCallback(async () => {
    if (!attemptId) return;
    const items = Object.values(pendingQueueRef.current);
    if (items.length === 0) return;

    pendingQueueRef.current = {};
    setSaveStatus("saving");
    try {
      const res = await assessmentApi.saveAnswers(attemptId, items);
      serverOffsetMsRef.current = Date.parse(res.server_now) - Date.now();
      setSaveStatus("saved");
    } catch (err) {
      // Re-queue on network failure so reconnect will retry
      for (const item of items) {
        pendingQueueRef.current[item.question_id] = item;
      }
      setSaveStatus("offline");
      if (err instanceof Error && err.message.toLowerCase().includes("expired")) {
        navigate(`/attempts/${attemptId}/result`, { replace: true });
      }
    }
  }, [attemptId, navigate]);

  const queueAnswerSave = useCallback(
    (item: AnswerSaveItem, immediate = false) => {
      pendingQueueRef.current[item.question_id] = {
        ...pendingQueueRef.current[item.question_id],
        ...item,
      };
      setSaveStatus("saving");

      if (debounceTimerRef.current) {
        window.clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }

      if (immediate) {
        void flushPendingSaves();
      } else {
        debounceTimerRef.current = window.setTimeout(() => {
          void flushPendingSaves();
        }, 500);
      }
    },
    [flushPendingSaves]
  );

  // Load initial attempt state
  useEffect(() => {
    if (!attemptId) return;
    let active = true;

    async function loadAttempt() {
      setLoading(true);
      setError(null);
      try {
        const data = await assessmentApi.getAttempt(attemptId!);
        if (!active) return;

        if (data.status !== "in_progress") {
          navigate(`/attempts/${attemptId}/result`, { replace: true });
          return;
        }

        setAttempt(data);
        serverOffsetMsRef.current = Date.parse(data.server_now) - Date.now();
        expiresAtMsRef.current = Date.parse(data.expires_at);
        setRemainingSeconds(data.remaining_seconds);

        const initialAns: Record<string, Record<string, unknown> | null> = {};
        const initialRev: Record<string, boolean> = {};
        for (const a of data.answers) {
          initialAns[a.question_id] = a.answer_data;
          initialRev[a.question_id] = a.is_marked_for_review;
        }
        setAnswersMap(initialAns);
        setReviewMap(initialRev);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load attempt");
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadAttempt();
    return () => {
      active = false;
    };
  }, [attemptId, navigate]);

  // Retry pending saves on network reconnection
  useEffect(() => {
    const handleOnline = () => {
      void flushPendingSaves();
    };
    window.addEventListener("online", handleOnline);
    return () => {
      window.removeEventListener("online", handleOnline);
      if (debounceTimerRef.current) {
        window.clearTimeout(debounceTimerRef.current);
      }
    };
  }, [flushPendingSaves]);

  // Countdown tick synchronized with server clock
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;

    const interval = window.setInterval(() => {
      const serverNowMs = Date.now() + serverOffsetMsRef.current;
      const secs = Math.max(0, Math.ceil((expiresAtMsRef.current - serverNowMs) / 1000));
      setRemainingSeconds(secs);

      if (secs <= 0 && !autoSubmitTriggeredRef.current && attemptId) {
        autoSubmitTriggeredRef.current = true;
        void (async () => {
          try {
            await assessmentApi.submitAttempt(attemptId);
            await refreshUser();
          } finally {
            navigate(`/attempts/${attemptId}/result`, { replace: true });
          }
        })();
      }
    }, 1000);

    return () => window.clearInterval(interval);
  }, [attempt, attemptId, navigate, refreshUser]);

  const currentQuestion = attempt?.questions[currentIndex] ?? null;

  const stats = useMemo(() => {
    if (!attempt) return { answered: 0, marked: 0, unanswered: 0 };
    let answered = 0;
    let marked = 0;
    for (const q of attempt.questions) {
      const ans = answersMap[q.question_id];
      const hasVal = Boolean(
        ans &&
          (String(ans.selected_option ?? "").trim() || String(ans.text ?? "").trim())
      );
      if (hasVal) answered++;
      if (reviewMap[q.question_id]) marked++;
    }
    return {
      answered,
      marked,
      unanswered: attempt.questions.length - answered,
    };
  }, [attempt, answersMap, reviewMap]);

  const handleSelectMcq = (questionId: string, optionId: string) => {
    const answer_data = { selected_option: optionId };
    setAnswersMap((prev) => ({ ...prev, [questionId]: answer_data }));
    queueAnswerSave({ question_id: questionId, answer_data }, true);
  };

  const handleTextChange = (questionId: string, text: string) => {
    const answer_data = { text };
    setAnswersMap((prev) => ({ ...prev, [questionId]: answer_data }));
    queueAnswerSave({ question_id: questionId, answer_data }, false);
  };

  const handleToggleReview = (questionId: string) => {
    const nextVal = !reviewMap[questionId];
    setReviewMap((prev) => ({ ...prev, [questionId]: nextVal }));
    queueAnswerSave({ question_id: questionId, is_marked_for_review: nextVal }, true);
  };

  const handleSubmitExam = async () => {
    if (!attemptId) return;
    setSubmitting(true);
    setError(null);
    try {
      await flushPendingSaves();
      await assessmentApi.submitAttempt(attemptId);
      await refreshUser();
      navigate(`/attempts/${attemptId}/result`, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit assessment");
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#070b19] text-slate-300">
        <Loader2 className="h-8 w-8 animate-spin text-indigo-400" />
      </div>
    );
  }

  if (error && !attempt) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#070b19] p-6 text-slate-200">
        <p className="text-rose-300">{error}</p>
        <button
          onClick={() => navigate("/assessments")}
          className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white"
        >
          Back to Assessments
        </button>
      </div>
    );
  }

  if (!attempt || !currentQuestion) return null;

  const currentAns = answersMap[currentQuestion.question_id];
  const isMarked = Boolean(reviewMap[currentQuestion.question_id]);
  const isLowTime = remainingSeconds <= 60;

  return (
    <div className="min-h-screen bg-[#070b19] text-slate-100">
      {/* Top Exam Bar */}
      <header className="sticky top-0 z-30 border-b border-indigo-950/80 bg-[#090f24]/95 px-4 py-3 backdrop-blur-md sm:px-6">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-bold text-white sm:text-lg">
              {attempt.assessment_title}
            </h1>
            <p className="text-xs text-slate-400">
              Question {currentIndex + 1} of {attempt.questions.length} · {attempt.total_marks} Total Marks
            </p>
          </div>

          <div className="flex items-center gap-3">
            {/* Autosave Status */}
            <div className="flex items-center gap-1.5 rounded-lg border border-indigo-950 bg-[#0d142b] px-3 py-1.5 text-xs">
              {saveStatus === "saving" && (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-400" />
                  <span className="text-blue-300">Saving...</span>
                </>
              )}
              {saveStatus === "saved" && (
                <>
                  <Cloud className="h-3.5 w-3.5 text-emerald-400" />
                  <span className="text-emerald-300">Saved</span>
                </>
              )}
              {saveStatus === "offline" && (
                <>
                  <CloudOff className="h-3.5 w-3.5 text-amber-400" />
                  <span className="text-amber-300">Offline · Retrying</span>
                </>
              )}
            </div>

            {/* Server-Synced Countdown Timer */}
            <div
              className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-mono text-sm font-bold ${
                isLowTime
                  ? "border-rose-500/50 bg-rose-500/15 text-rose-300"
                  : "border-indigo-500/40 bg-indigo-500/15 text-indigo-200"
              }`}
            >
              <Clock className="h-4 w-4" />
              <span>{formatClock(remainingSeconds)}</span>
            </div>

            <button
              onClick={() => setConfirmOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-2 text-xs font-semibold text-white shadow-md hover:from-blue-500 hover:to-purple-500"
            >
              <Send className="h-3.5 w-3.5" />
              Submit
            </button>
          </div>
        </div>
      </header>

      {error && (
        <div className="mx-auto mt-4 max-w-7xl px-4 sm:px-6">
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
            {error}
          </div>
        </div>
      )}

      <main className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-12">
        {/* Question Panel */}
        <section className="space-y-5 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-6 lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 font-semibold text-indigo-300">
                {currentQuestion.topic_name ?? "General"}
              </span>
              <span className="rounded-full bg-blue-500/15 px-2.5 py-0.5 font-semibold uppercase text-blue-300">
                {currentQuestion.question_type.replace("_", " ")}
              </span>
              <span className="rounded-full bg-purple-500/15 px-2.5 py-0.5 font-semibold capitalize text-purple-300">
                {currentQuestion.difficulty}
              </span>
              <span className="text-slate-400">{currentQuestion.marks} mark(s)</span>
            </div>

            <button
              type="button"
              onClick={() => handleToggleReview(currentQuestion.question_id)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                isMarked
                  ? "border-amber-500/50 bg-amber-500/15 text-amber-300"
                  : "border-indigo-950 bg-[#080d1e] text-slate-300 hover:border-amber-500/40"
              }`}
            >
              <Bookmark className="h-3.5 w-3.5" />
              {isMarked ? "Marked for Review" : "Mark for Review"}
            </button>
          </div>

          <div className="space-y-3">
            <h2 className="text-lg font-bold text-white">{currentQuestion.title}</h2>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">
              {currentQuestion.prompt}
            </p>
            {currentQuestion.code_snippet && (
              <pre className="overflow-x-auto rounded-xl border border-indigo-950 bg-[#080d1e] p-4 font-mono text-xs text-cyan-200">
                <code>{currentQuestion.code_snippet}</code>
              </pre>
            )}
          </div>

          {/* Answer Input */}
          {currentQuestion.question_type === "mcq" && currentQuestion.options ? (
            <div className="space-y-2.5 pt-2">
              {currentQuestion.options.map((opt) => {
                const selected = currentAns?.selected_option === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => handleSelectMcq(currentQuestion.question_id, opt.id)}
                    className={`flex w-full items-center gap-3 rounded-xl border p-3.5 text-left text-sm transition ${
                      selected
                        ? "border-indigo-500 bg-indigo-500/20 text-white"
                        : "border-indigo-950 bg-[#080d1e] text-slate-300 hover:border-indigo-500/40"
                    }`}
                  >
                    <span
                      className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold uppercase ${
                        selected
                          ? "bg-indigo-500 text-white"
                          : "bg-slate-800 text-slate-400"
                      }`}
                    >
                      {opt.id}
                    </span>
                    <span>{opt.text}</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="space-y-3 pt-2">
              {currentQuestion.question_type === "coding" && (
                <div className="flex items-center justify-between rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-3">
                  <span className="text-xs text-indigo-200">
                    Open the full Monaco Python IDE to run & submit against test cases.
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      navigate(`/coding/${currentQuestion.question_id}?attemptId=${attempt.id}`)
                    }
                    className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-3.5 py-2 text-xs font-semibold text-white"
                  >
                    <Code2 className="h-3.5 w-3.5" />
                    Open Coding Arena
                  </button>
                </div>
              )}
              <label className="block text-xs font-medium text-slate-300">
                {currentQuestion.question_type === "output_prediction"
                  ? "Your Output"
                  : "Your Answer / Code Fix"}
              </label>
              <textarea
                rows={6}
                value={String(currentAns?.text ?? "")}
                onChange={(e) => handleTextChange(currentQuestion.question_id, e.target.value)}
                placeholder="Type your answer here (autosaves automatically)..."
                className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] p-3.5 font-mono text-sm text-white outline-none focus:border-indigo-500"
              />
            </div>
          )}

          {/* Prev / Next Navigation */}
          <div className="flex items-center justify-between border-t border-indigo-950 pt-4">
            <button
              type="button"
              disabled={currentIndex === 0}
              onClick={() => setCurrentIndex((i) => Math.max(0, i - 1))}
              className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-950 bg-[#080d1e] px-4 py-2 text-xs font-semibold text-slate-300 disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" />
              Previous
            </button>
            <button
              type="button"
              disabled={currentIndex === attempt.questions.length - 1}
              onClick={() =>
                setCurrentIndex((i) => Math.min(attempt.questions.length - 1, i + 1))
              }
              className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-950 bg-[#080d1e] px-4 py-2 text-xs font-semibold text-slate-300 disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </section>

        {/* Question Navigation Palette */}
        <aside className="space-y-4 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5 lg:col-span-4">
          <h3 className="text-sm font-bold text-white">Question Palette</h3>

          <div className="grid grid-cols-5 gap-2">
            {attempt.questions.map((q, idx) => {
              const ans = answersMap[q.question_id];
              const isAnswered = Boolean(
                ans &&
                  (String(ans.selected_option ?? "").trim() || String(ans.text ?? "").trim())
              );
              const marked = Boolean(reviewMap[q.question_id]);
              const isCurrent = idx === currentIndex;

              let style = "border-indigo-950 bg-[#080d1e] text-slate-400";
              if (marked && isAnswered) {
                style = "border-amber-400 bg-purple-500/25 text-amber-200";
              } else if (marked) {
                style = "border-amber-500/60 bg-amber-500/15 text-amber-300";
              } else if (isAnswered) {
                style = "border-emerald-500/50 bg-emerald-500/15 text-emerald-300";
              }

              return (
                <button
                  key={q.question_id}
                  type="button"
                  onClick={() => setCurrentIndex(idx)}
                  className={`flex h-10 items-center justify-center rounded-xl border text-xs font-bold transition ${style} ${
                    isCurrent ? "ring-2 ring-indigo-400 ring-offset-2 ring-offset-[#0d142b]" : ""
                  }`}
                >
                  {idx + 1}
                </button>
              );
            })}
          </div>

          <div className="space-y-2 border-t border-indigo-950 pt-4 text-xs text-slate-300">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2">
                <span className="h-3 w-3 rounded bg-emerald-500/40 ring-1 ring-emerald-500" />
                Answered
              </span>
              <span className="font-semibold">{stats.answered}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2">
                <span className="h-3 w-3 rounded bg-amber-500/40 ring-1 ring-amber-500" />
                Marked for Review
              </span>
              <span className="font-semibold">{stats.marked}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2">
                <span className="h-3 w-3 rounded bg-slate-800 ring-1 ring-indigo-950" />
                Unanswered
              </span>
              <span className="font-semibold">{stats.unanswered}</span>
            </div>
          </div>
        </aside>
      </main>

      {/* Submission Confirmation Modal */}
      {confirmOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl border border-indigo-950 bg-[#0d142b] p-6 shadow-2xl">
            <div className="flex items-center gap-3">
              <div className="rounded-xl bg-amber-500/15 p-2.5 text-amber-400">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-lg font-bold text-white">Submit Assessment?</h3>
                <p className="text-xs text-slate-400">
                  Answers cannot be modified after submission.
                </p>
              </div>
            </div>

            <div className="my-5 grid grid-cols-3 gap-2 rounded-xl border border-indigo-950 bg-[#080d1e] p-3 text-center text-xs">
              <div>
                <div className="text-base font-bold text-emerald-400">{stats.answered}</div>
                <div className="text-slate-400">Answered</div>
              </div>
              <div>
                <div className="text-base font-bold text-amber-400">{stats.marked}</div>
                <div className="text-slate-400">Marked</div>
              </div>
              <div>
                <div className="text-base font-bold text-slate-300">{stats.unanswered}</div>
                <div className="text-slate-400">Unanswered</div>
              </div>
            </div>

            <div className="flex justify-end gap-3">
              <button
                type="button"
                disabled={submitting}
                onClick={() => setConfirmOpen(false)}
                className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
              >
                Continue Exam
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleSubmitExam()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-2 text-sm font-semibold text-white disabled:opacity-60"
              >
                <CheckCircle2 className="h-4 w-4" />
                {submitting ? "Submitting..." : "Confirm Submit"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
