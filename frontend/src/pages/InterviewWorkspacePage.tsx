import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import Editor from "@monaco-editor/react";
import {
  Bot,
  Clock,
  Code2,
  Loader2,
  Play,
  Send,
  StopCircle,
  User as UserIcon,
} from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import { codeApi, interviewsApi } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { CodeSubmission, InterviewSessionState } from "../types/api";

function formatClock(secs: number): string {
  const s = Math.max(0, secs);
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

export function InterviewWorkspacePage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();

  const [state, setState] = useState<InterviewSessionState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [answerText, setAnswerText] = useState("");
  const [sending, setSending] = useState(false);
  const [finishing, setFinishing] = useState(false);

  // Optional coding integration (per-question code preservation + starter_code init)
  const [codeByQuestion, setCodeByQuestion] = useState<Record<string, string>>({});
  const [codeSub, setCodeSub] = useState<CodeSubmission | null>(null);
  const [codeRunState, setCodeRunState] = useState<
    "idle" | "pending" | "completed" | "timeout" | "error"
  >("idle");
  const [codeError, setCodeError] = useState<string | null>(null);
  const runningCode = codeRunState === "pending";

  const [remainingSeconds, setRemainingSeconds] = useState(0);
  const serverOffsetMsRef = useRef<number>(0);
  const expiresAtMsRef = useRef<number>(0);
  const autoFinishTriggeredRef = useRef(false);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  const loadSession = useCallback(async () => {
    if (!sessionId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await interviewsApi.get(sessionId);
      if (data.session.status === "completed" || data.session.status === "expired") {
        navigate(`/interviews/${sessionId}/feedback`, { replace: true });
        return;
      }
      setState(data);
      serverOffsetMsRef.current = Date.parse(data.server_now) - Date.now();
      expiresAtMsRef.current = data.session.expires_at
        ? Date.parse(data.session.expires_at)
        : Date.now() + serverOffsetMsRef.current + data.remaining_seconds * 1000;
      setRemainingSeconds(data.remaining_seconds);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load interview");
    } finally {
      setLoading(false);
    }
  }, [sessionId, navigate]);

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [state?.messages.length]);

  // Server-synchronized countdown (handles tab sleep & throttling; no side effects in setState)
  useEffect(() => {
    if (!state || state.session.status !== "in_progress") return;

    const syncClock = () => {
      const serverNowMs = Date.now() + serverOffsetMsRef.current;
      const secs = Math.max(0, Math.ceil((expiresAtMsRef.current - serverNowMs) / 1000));
      setRemainingSeconds(secs);

      if (secs <= 0 && !autoFinishTriggeredRef.current && sessionId) {
        autoFinishTriggeredRef.current = true;
        void (async () => {
          try {
            await interviewsApi.finish(sessionId);
            await refreshUser();
          } finally {
            navigate(`/interviews/${sessionId}/feedback`, { replace: true });
          }
        })();
      }
    };

    syncClock();
    const timer = window.setInterval(syncClock, 1000);
    document.addEventListener("visibilitychange", syncClock);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", syncClock);
    };
  }, [state, sessionId, navigate, refreshUser]);

  const handleSendAnswer = async (e: FormEvent) => {
    e.preventDefault();
    if (!sessionId || !answerText.trim() || sending) return;

    setSending(true);
    setError(null);
    const idempotencyKey = `${sessionId}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

    try {
      const turn = await interviewsApi.sendMessage(sessionId, {
        content: answerText.trim(),
        idempotency_key: idempotencyKey,
        code_submission_id: codeSub?.id ?? null,
      });

      setAnswerText("");
      setCodeSub(null);
      setRemainingSeconds(turn.remaining_seconds);

      if (turn.is_completed) {
        await refreshUser();
        navigate(`/interviews/${sessionId}/feedback`, { replace: true });
        return;
      }

      const refreshed = await interviewsApi.get(sessionId);
      setState(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit response");
    } finally {
      setSending(false);
    }
  };

  const currentCodingQ = state?.current_question;
  const currentQId = currentCodingQ?.id;
  const currentStarterCode =
    (currentCodingQ?.coding_metadata?.starter_code as string | undefined) ??
    currentCodingQ?.code_snippet ??
    "# Write your Python solution here\n";
  const codeValue = currentQId ? codeByQuestion[currentQId] ?? currentStarterCode : currentStarterCode;

  // Initialize starter_code when switching to a new coding question (preserving prior edits)
  useEffect(() => {
    if (!currentQId || currentCodingQ?.question_type !== "coding") return;
    setCodeByQuestion((prev) =>
      prev[currentQId] !== undefined ? prev : { ...prev, [currentQId]: currentStarterCode }
    );
    setCodeSub(null);
    setCodeRunState("idle");
    setCodeError(null);
  }, [currentQId, currentCodingQ?.question_type, currentStarterCode]);

  // Reliable terminal-status polling for coding submissions
  useEffect(() => {
    if (!codeSub || (codeSub.status !== "queued" && codeSub.status !== "running")) return;

    let cancelled = false;
    const startedAt = Date.now();
    const maxWaitMs = 60_000;

    const timer = window.setInterval(() => {
      if (cancelled) return;
      if (Date.now() - startedAt > maxWaitMs) {
        setCodeRunState("timeout");
        setCodeError("Code execution timed out while waiting for sandbox results.");
        window.clearInterval(timer);
        return;
      }

      void (async () => {
        try {
          const latest = await codeApi.getSubmission(codeSub.id);
          if (cancelled) return;
          setCodeSub(latest);
          if (latest.status !== "queued" && latest.status !== "running") {
            setCodeRunState("completed");
            window.clearInterval(timer);
          }
        } catch (err) {
          if (!cancelled) {
            setCodeRunState("error");
            setCodeError(err instanceof Error ? err.message : "Failed to poll execution status");
            window.clearInterval(timer);
          }
        }
      })();
    }, 800);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [codeSub]);

  const handleRunCodingQuestion = async () => {
    const q = state?.current_question;
    if (!q?.source_question_id || runningCode) return;
    setCodeRunState("pending");
    setCodeError(null);
    try {
      const sub = await codeApi.submitCode({
        question_id: q.source_question_id,
        source_code: codeValue,
      });
      setCodeSub(sub);
      if (sub.status !== "queued" && sub.status !== "running") {
        setCodeRunState("completed");
      }
    } catch (err) {
      setCodeRunState("error");
      setCodeError(err instanceof Error ? err.message : "Code execution failed");
    }
  };

  const handleEndInterview = async () => {
    if (!sessionId || !window.confirm("End this interview now and generate your feedback report?")) {
      return;
    }
    setFinishing(true);
    try {
      await interviewsApi.finish(sessionId);
      await refreshUser();
      navigate(`/interviews/${sessionId}/feedback`, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to end interview");
      setFinishing(false);
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#070b19] text-slate-300">
        <Loader2 className="h-8 w-8 animate-spin text-indigo-400" />
      </div>
    );
  }

  if (!state) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#070b19] text-slate-200">
        <p className="text-rose-300">{error || "Interview session not found."}</p>
        <button
          onClick={() => navigate("/interviews")}
          className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white"
        >
          Back to Setup
        </button>
      </div>
    );
  }

  const totalQs = state.questions.length;
  const answeredQs = state.questions.filter((q) => q.status === "answered").length;
  const progressPct = totalQs > 0 ? Math.round((answeredQs / totalQs) * 100) : 0;
  const isCodingQ = state.current_question?.question_type === "coding";

  return (
    <div className="flex min-h-screen flex-col bg-[#070b19] text-slate-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-indigo-950/80 bg-[#090f24]/95 px-4 py-3 backdrop-blur-md sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-bold text-white sm:text-lg">
              {state.session.role} · <span className="capitalize">{state.session.interview_type}</span> Interview
            </h1>
            <div className="flex items-center gap-3 text-xs text-slate-400">
              <span>
                Question {Math.min(answeredQs + 1, totalQs)} of {totalQs}
              </span>
              <span>·</span>
              <span>Difficulty: {state.session.current_difficulty}</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 font-mono text-sm font-bold text-indigo-200">
              <Clock className="h-4 w-4" />
              <span>{formatClock(remainingSeconds)}</span>
            </div>

            <button
              type="button"
              disabled={finishing}
              onClick={() => void handleEndInterview()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
            >
              <StopCircle className="h-3.5 w-3.5" />
              End Interview
            </button>
          </div>
        </div>

        {/* Progress bar */}
        <div className="mx-auto mt-2.5 h-1.5 max-w-6xl overflow-hidden rounded-full bg-slate-900">
          <div
            className="h-full bg-gradient-to-r from-blue-500 via-indigo-500 to-purple-500 transition-all duration-500"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </header>

      {error && (
        <div className="mx-auto mt-4 w-full max-w-5xl px-4">
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
            {error}
          </div>
        </div>
      )}

      {/* Main Conversation Workspace */}
      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-4 px-4 py-6">
        <div className="flex-1 space-y-4 overflow-y-auto rounded-2xl border border-indigo-950/80 bg-[#0d142b]/80 p-5">
          {state.messages.map((msg) => {
            const isAI = msg.role === "interviewer";
            return (
              <motion.div
                key={msg.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className={`flex gap-3 ${isAI ? "justify-start" : "justify-end"}`}
              >
                {isAI && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-purple-600">
                    <Bot className="h-4 w-4 text-white" />
                  </div>
                )}
                <div
                  className={`max-w-[80%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    isAI
                      ? "border border-indigo-950 bg-[#080d1e] text-slate-200"
                      : "bg-gradient-to-r from-blue-600 to-purple-600 text-white"
                  }`}
                >
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                </div>
                {!isAI && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-slate-800">
                    <UserIcon className="h-4 w-4 text-slate-300" />
                  </div>
                )}
              </motion.div>
            );
          })}

          {sending && (
            <div className="flex items-center gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-purple-600">
                <Loader2 className="h-4 w-4 animate-spin text-white" />
              </div>
              <div className="rounded-2xl border border-indigo-950 bg-[#080d1e] px-4 py-2.5 text-xs text-indigo-300">
                AI Interviewer is evaluating your response and preparing the next question...
              </div>
            </div>
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Optional Monaco Coding Panel when current question is coding */}
        {isCodingQ && (
          <div className="rounded-2xl border border-indigo-500/30 bg-[#0d142b]/90 p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="flex items-center gap-2 text-xs font-semibold text-indigo-300">
                <Code2 className="h-4 w-4" />
                Python Coding Scratchpad
              </span>
              {state.current_question?.source_question_id && (
                <button
                  type="button"
                  disabled={runningCode}
                  onClick={() => void handleRunCodingQuestion()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" />
                  {runningCode ? "Running..." : "Run & Attach Tests"}
                </button>
              )}
            </div>
            <div className="h-48 overflow-hidden rounded-xl border border-indigo-950">
              <Editor
                height="192px"
                defaultLanguage="python"
                theme="vs-dark"
                value={codeValue}
                onChange={(v) => {
                  if (currentQId) {
                    setCodeByQuestion((prev) => ({ ...prev, [currentQId]: v ?? "" }));
                  }
                }}
                options={{ minimap: { enabled: false }, fontSize: 13 }}
              />
            </div>
            {codeRunState === "pending" && (
              <div className="mt-2 flex items-center gap-1.5 text-xs text-blue-300">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Executing in isolated Docker sandbox...
              </div>
            )}
            {codeError && <div className="mt-2 text-xs text-rose-300">{codeError}</div>}
            {codeSub && (
              <div className="mt-2 text-xs text-slate-300">
                Execution: <strong className="uppercase text-emerald-300">{codeSub.status}</strong> (
                {codeSub.passed_test_cases}/{codeSub.total_test_cases} passed)
              </div>
            )}
          </div>
        )}

        {/* Candidate Response Input */}
        <form onSubmit={handleSendAnswer} className="flex gap-3">
          <textarea
            rows={3}
            required
            disabled={sending}
            value={answerText}
            onChange={(e) => setAnswerText(e.target.value)}
            placeholder="Type your interview response here..."
            className="flex-1 rounded-2xl border border-indigo-950 bg-[#0d142b] p-3.5 text-sm text-white placeholder-slate-500 outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={sending || !answerText.trim()}
            className="inline-flex shrink-0 items-center gap-2 self-end rounded-2xl bg-gradient-to-r from-blue-600 to-purple-600 px-5 py-3.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 hover:from-blue-500 hover:to-purple-500 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            Submit Answer
          </button>
        </form>
      </main>
    </div>
  );
}
