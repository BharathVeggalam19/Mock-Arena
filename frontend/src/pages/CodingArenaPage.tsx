import { useCallback, useEffect, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  Code2,
  Cpu,
  History,
  Loader2,
  Play,
  RotateCcw,
  Send,
  Terminal,
  XCircle,
} from "lucide-react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { assessmentApi, codeApi } from "../api/client";
import type { AttemptState, CodeSubmission, CodingQuestionPublic } from "../types/api";

function formatClock(totalSeconds: number): string {
  const s = Math.max(0, totalSeconds);
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function CodingArenaPage() {
  const { questionId } = useParams<{ questionId: string }>();
  const [searchParams] = useSearchParams();
  const attemptId = searchParams.get("attemptId") || undefined;
  const navigate = useNavigate();

  const [question, setQuestion] = useState<CodingQuestionPublic | null>(null);
  const [attempt, setAttempt] = useState<AttemptState | null>(null);
  const [code, setCode] = useState("");
  const [theme, setTheme] = useState<"vs-dark" | "hc-black">("vs-dark");
  const [customInput, setCustomInput] = useState("");
  const [useCustomInput, setUseCustomInput] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeSubmission, setActiveSubmission] = useState<CodeSubmission | null>(null);
  const [history, setHistory] = useState<CodeSubmission[]>([]);
  const [rightTab, setRightTab] = useState<"cases" | "history">("cases");

  const [remainingSeconds, setRemainingSeconds] = useState<number>(0);
  const editorRef = useRef<{ getAction: (id: string) => { run: () => void } | null } | null>(null);

  const loadData = useCallback(async () => {
    if (!questionId) return;
    setLoading(true);
    setError(null);
    try {
      const [qData, hist] = await Promise.all([
        codeApi.getQuestion(questionId, attemptId),
        codeApi.getHistory({ question_id: questionId, attempt_id: attemptId }),
      ]);
      setQuestion(qData);
      setHistory(hist);
      setCode(hist[0]?.source_code || qData.starter_code);

      if (attemptId) {
        const att = await assessmentApi.getAttempt(attemptId);
        setAttempt(att);
        setRemainingSeconds(att.remaining_seconds);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load coding problem");
    } finally {
      setLoading(false);
    }
  }, [questionId, attemptId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Countdown tick if inside an assessment attempt
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    const timer = window.setInterval(() => {
      setRemainingSeconds((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [attempt]);

  // Poll active submission while queued or running
  useEffect(() => {
    if (
      !activeSubmission ||
      (activeSubmission.status !== "queued" && activeSubmission.status !== "running")
    ) {
      return;
    }

    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const updated = await codeApi.getSubmission(activeSubmission.id);
          setActiveSubmission(updated);
          if (updated.status !== "queued" && updated.status !== "running") {
            const hist = await codeApi.getHistory({ question_id: questionId, attempt_id: attemptId });
            setHistory(hist);
          }
        } catch (err) {
          setError(err instanceof Error ? err.message : "Failed to poll execution status");
        }
      })();
    }, 900);

    return () => window.clearInterval(timer);
  }, [activeSubmission, questionId, attemptId]);

  const handleRun = async () => {
    if (!questionId) return;
    setError(null);
    try {
      const sub = await codeApi.runCode({
        question_id: questionId,
        attempt_id: attemptId ?? null,
        source_code: code,
        custom_input: useCustomInput ? customInput : null,
      });
      setActiveSubmission(sub);
      setRightTab("cases");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run code");
    }
  };

  const handleSubmit = async () => {
    if (!questionId) return;
    setError(null);
    try {
      const sub = await codeApi.submitCode({
        question_id: questionId,
        attempt_id: attemptId ?? null,
        source_code: code,
      });
      setActiveSubmission(sub);
      setRightTab("cases");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit code");
    }
  };

  const handleReset = () => {
    if (question) setCode(question.starter_code);
  };

  const handleFormat = () => {
    editorRef.current?.getAction("editor.action.formatDocument")?.run();
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#070b19] text-slate-300">
        <Loader2 className="h-8 w-8 animate-spin text-indigo-400" />
      </div>
    );
  }

  if (!question) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#070b19] p-6 text-slate-200">
        <p className="text-rose-300">{error || "Coding question not found."}</p>
        <button
          onClick={() => navigate(-1)}
          className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white"
        >
          Go Back
        </button>
      </div>
    );
  }

  const isExecuting =
    activeSubmission?.status === "queued" || activeSubmission?.status === "running";

  return (
    <div className="flex min-h-screen flex-col bg-[#070b19] text-slate-100">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-indigo-950/80 bg-[#090f24] px-4 py-3">
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate(attemptId ? `/attempts/${attemptId}` : "/question-bank")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-950 bg-[#0d142b] px-3 py-1.5 text-xs font-semibold text-slate-300 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            {attemptId ? "Back to Exam" : "Question Bank"}
          </button>
          <div className="flex items-center gap-2">
            <Code2 className="h-4 w-4 text-indigo-400" />
            <span className="text-sm font-bold text-white">{question.title}</span>
            <span className="rounded-full bg-purple-500/15 px-2 py-0.5 text-[11px] font-semibold capitalize text-purple-300">
              {question.difficulty}
            </span>
            <span className="text-xs text-slate-400">{question.marks} marks</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {attempt && (
            <div className="flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 font-mono text-xs font-bold text-indigo-200">
              <Clock className="h-3.5 w-3.5" />
              <span>{formatClock(remainingSeconds)}</span>
            </div>
          )}

          <select
            value={theme}
            onChange={(e) => setTheme(e.target.value as "vs-dark" | "hc-black")}
            className="rounded-lg border border-indigo-950 bg-[#0d142b] px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="vs-dark">Dark Theme</option>
            <option value="hc-black">High Contrast</option>
          </select>

          <button
            type="button"
            onClick={handleFormat}
            className="rounded-lg border border-indigo-950 bg-[#0d142b] px-3 py-1.5 text-xs font-medium text-slate-300 hover:text-white"
          >
            Format
          </button>

          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1 rounded-lg border border-indigo-950 bg-[#0d142b] px-3 py-1.5 text-xs font-medium text-slate-300 hover:text-white"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>

          <button
            type="button"
            disabled={isExecuting}
            onClick={() => void handleRun()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-blue-500/40 bg-blue-500/15 px-3.5 py-1.5 text-xs font-semibold text-blue-200 hover:bg-blue-500/25 disabled:opacity-50"
          >
            {isExecuting && activeSubmission?.mode === "run" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            Run Code
          </button>

          <button
            type="button"
            disabled={isExecuting}
            onClick={() => void handleSubmit()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-1.5 text-xs font-semibold text-white shadow-md hover:from-blue-500 hover:to-purple-500 disabled:opacity-50"
          >
            {isExecuting && activeSubmission?.mode === "submit" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            Submit Code
          </button>
        </div>
      </header>

      {error && (
        <div className="mx-4 mt-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Main Split Layout */}
      <div className="grid flex-1 gap-4 p-4 lg:grid-cols-12">
        {/* Left: Problem Description */}
        <section className="space-y-4 overflow-y-auto rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5 lg:col-span-4">
          <div>
            <h2 className="text-base font-bold text-white">Problem Statement</h2>
            <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-300">
              {question.problem_description}
            </p>
          </div>

          {question.function_signature && (
            <div className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3">
              <div className="text-[11px] font-semibold uppercase text-slate-400">
                Function Signature
              </div>
              <code className="mt-1 block font-mono text-xs text-cyan-300">
                {question.function_signature}
              </code>
            </div>
          )}

          {question.input_format && (
            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-400">Input Format</h3>
              <p className="mt-1 text-xs text-slate-300">{question.input_format}</p>
            </div>
          )}

          {question.output_format && (
            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-400">Output Format</h3>
              <p className="mt-1 text-xs text-slate-300">{question.output_format}</p>
            </div>
          )}

          {question.constraints && (
            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-400">Constraints</h3>
              <p className="mt-1 whitespace-pre-wrap font-mono text-xs text-slate-300">
                {question.constraints}
              </p>
            </div>
          )}

          {question.examples.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase text-slate-400">Examples</h3>
              {question.examples.map((ex, i) => (
                <div
                  key={i}
                  className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3 font-mono text-xs"
                >
                  <div className="text-slate-400">
                    Input: <span className="text-slate-200">{ex.input}</span>
                  </div>
                  <div className="mt-1 text-slate-400">
                    Output: <span className="text-emerald-300">{ex.output}</span>
                  </div>
                  {ex.explanation && (
                    <div className="mt-1 font-sans text-slate-400">{ex.explanation}</div>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="flex items-center gap-4 border-t border-indigo-950 pt-3 text-xs text-slate-400">
            <span>Time Limit: {question.time_limit_seconds}s</span>
            <span>Memory: {question.memory_limit_mb} MB</span>
            <span>Hidden Cases: {question.hidden_test_cases_count}</span>
          </div>
        </section>

        {/* Center: Monaco Editor + Bottom Input/Output */}
        <section className="flex flex-col gap-4 lg:col-span-5">
          <div className="min-h-[380px] flex-1 overflow-hidden rounded-2xl border border-indigo-950/80 bg-[#1e1e1e]">
            <Editor
              height="100%"
              min-height="380px"
              defaultLanguage="python"
              theme={theme}
              value={code}
              onChange={(val) => setCode(val ?? "")}
              onMount={(editor) => {
                editorRef.current = editor;
              }}
              options={{
                fontSize: 13,
                minimap: { enabled: false },
                lineNumbers: "on",
                scrollBeyondLastLine: false,
                automaticLayout: true,
              }}
            />
          </div>

          <div className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-4">
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-300">
                <Terminal className="h-4 w-4 text-indigo-400" />
                Console & Custom Input
              </div>
              <label className="flex items-center gap-1.5 text-xs text-slate-400">
                <input
                  type="checkbox"
                  checked={useCustomInput}
                  onChange={(e) => setUseCustomInput(e.target.checked)}
                />
                Use custom stdin
              </label>
            </div>

            {useCustomInput && (
              <textarea
                rows={2}
                value={customInput}
                onChange={(e) => setCustomInput(e.target.value)}
                placeholder="Enter custom stdin..."
                className="mb-3 w-full rounded-xl border border-indigo-950 bg-[#080d1e] p-2.5 font-mono text-xs text-white"
              />
            )}

            {activeSubmission && (
              <div className="space-y-2 rounded-xl border border-indigo-950 bg-[#080d1e] p-3 font-mono text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span
                    className={`font-bold uppercase ${
                      activeSubmission.status === "accepted"
                        ? "text-emerald-400"
                        : activeSubmission.status === "queued" || activeSubmission.status === "running"
                        ? "text-blue-400"
                        : "text-rose-400"
                    }`}
                  >
                    {activeSubmission.status.replace(/_/g, " ")}
                  </span>
                  <span className="flex items-center gap-3 text-slate-400">
                    {activeSubmission.execution_time_ms !== null && (
                      <span>{activeSubmission.execution_time_ms} ms</span>
                    )}
                    {activeSubmission.memory_used_kb !== null && (
                      <span className="inline-flex items-center gap-1">
                        <Cpu className="h-3 w-3" />
                        {activeSubmission.memory_used_kb} KB
                      </span>
                    )}
                  </span>
                </div>
                {activeSubmission.stdout && (
                  <pre className="whitespace-pre-wrap text-emerald-200">{activeSubmission.stdout}</pre>
                )}
                {activeSubmission.stderr && (
                  <pre className="whitespace-pre-wrap text-rose-300">{activeSubmission.stderr}</pre>
                )}
              </div>
            )}
          </div>
        </section>

        {/* Right: Test Cases & History */}
        <aside className="flex flex-col rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-4 lg:col-span-3">
          <div className="mb-3 flex rounded-xl border border-indigo-950 bg-[#080d1e] p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setRightTab("cases")}
              className={`flex-1 rounded-lg py-1.5 ${
                rightTab === "cases" ? "bg-indigo-600 text-white" : "text-slate-400"
              }`}
            >
              Test Cases
            </button>
            <button
              type="button"
              onClick={() => setRightTab("history")}
              className={`flex flex-1 items-center justify-center gap-1 rounded-lg py-1.5 ${
                rightTab === "history" ? "bg-indigo-600 text-white" : "text-slate-400"
              }`}
            >
              <History className="h-3.5 w-3.5" />
              History ({history.length})
            </button>
          </div>

          {rightTab === "cases" ? (
            <div className="space-y-2.5 overflow-y-auto">
              {activeSubmission && activeSubmission.total_test_cases > 0 && (
                <div className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3 text-xs">
                  <div className="font-semibold text-white">
                    Passed: {activeSubmission.passed_test_cases} / {activeSubmission.total_test_cases}
                  </div>
                  {activeSubmission.mode === "submit" && (
                    <div className="mt-1 text-indigo-300">
                      Score: {activeSubmission.marks_awarded} / {activeSubmission.max_marks} marks
                    </div>
                  )}
                </div>
              )}

              {activeSubmission && activeSubmission.test_results.length > 0 ? (
                activeSubmission.test_results.map((tc) => (
                  <div
                    key={tc.case_id}
                    className={`rounded-xl border p-3 text-xs ${
                      tc.passed
                        ? "border-emerald-500/30 bg-emerald-500/10"
                        : "border-rose-500/30 bg-rose-500/10"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="flex items-center gap-1.5 font-semibold text-white">
                        {tc.passed ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5 text-rose-400" />
                        )}
                        {tc.is_hidden ? "Hidden Case" : tc.case_id}
                      </span>
                      <span className="text-slate-400">{tc.execution_time_ms} ms</span>
                    </div>
                    {!tc.is_hidden && tc.expected_output !== null && (
                      <div className="mt-1.5 font-mono text-[11px] text-slate-300">
                        Expected: {tc.expected_output}
                      </div>
                    )}
                  </div>
                ))
              ) : (
                <p className="text-xs text-slate-400">
                  Run or submit your Python code to see test-case results.
                </p>
              )}
            </div>
          ) : (
            <div className="space-y-2 overflow-y-auto">
              {history.length === 0 ? (
                <p className="text-xs text-slate-400">No submissions yet.</p>
              ) : (
                history.map((sub) => (
                  <button
                    key={sub.id}
                    type="button"
                    onClick={() => {
                      setActiveSubmission(sub);
                      setCode(sub.source_code);
                    }}
                    className="w-full rounded-xl border border-indigo-950 bg-[#080d1e] p-3 text-left text-xs hover:border-indigo-500/40"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold uppercase text-indigo-300">
                        {sub.status.replace(/_/g, " ")}
                      </span>
                      <span className="text-slate-400">{sub.mode}</span>
                    </div>
                    <div className="mt-1 text-slate-400">
                      {sub.passed_test_cases}/{sub.total_test_cases} passed · {sub.marks_awarded} marks
                    </div>
                  </button>
                ))
              )}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
