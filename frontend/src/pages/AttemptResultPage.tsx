import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ArrowLeft, CheckCircle2, Clock, Trophy, XCircle, Zap } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { assessmentApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import { StatCard } from "../components/StatCard";
import type { AttemptResult } from "../types/api";

function formatAnswerValue(ans: Record<string, unknown> | null | undefined): string {
  if (!ans) return "No answer";
  if ("selected_option" in ans && ans.selected_option) return `Option ${String(ans.selected_option).toUpperCase()}`;
  if ("option_id" in ans && ans.option_id) return `Option ${String(ans.option_id).toUpperCase()}`;
  if ("expected_output" in ans) return String(ans.expected_output);
  if ("expected_answer" in ans) return String(ans.expected_answer);
  if ("text" in ans && ans.text) return String(ans.text);
  return JSON.stringify(ans);
}

export function AttemptResultPage() {
  const { attemptId } = useParams<{ attemptId: string }>();
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!attemptId) return;
    let active = true;
    async function loadResult() {
      setLoading(true);
      try {
        const data = await assessmentApi.getResult(attemptId!);
        if (active) setResult(data);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load result");
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadResult();
    return () => {
      active = false;
    };
  }, [attemptId]);

  return (
    <AppShell>
      {loading ? (
        <div className="space-y-4">
          <div className="h-32 animate-pulse rounded-2xl bg-slate-900" />
          <div className="h-64 animate-pulse rounded-2xl bg-slate-900" />
        </div>
      ) : error || !result ? (
        <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-300">
          {error ?? "Result not found."}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <Link
                to="/assessments"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-300 hover:text-white"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Back to Assessment Arena
              </Link>
              <h1 className="mt-2 text-2xl font-bold text-white">{result.assessment_title}</h1>
            </div>

            {result.auto_submitted && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/10 px-3 py-1 text-xs font-semibold text-amber-300">
                <Clock className="h-3.5 w-3.5" />
                Auto-submitted on timer expiry
              </span>
            )}
          </div>

          {/* Summary Stat Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Score"
              value={`${result.obtained_marks} / ${result.total_marks}`}
              subtext={`${result.percentage}% accuracy`}
              icon={Trophy}
              accentClass="bg-indigo-500/15 text-indigo-400"
            />
            <StatCard
              label="Correct Answers"
              value={`${result.correct_count} / ${result.total_questions}`}
              subtext={`${result.answered_count} answered`}
              icon={CheckCircle2}
              accentClass="bg-emerald-500/15 text-emerald-400"
            />
            <StatCard
              label="Percentage"
              value={`${result.percentage}%`}
              subtext={`Status: ${result.status}`}
              icon={Trophy}
              accentClass="bg-purple-500/15 text-purple-400"
            />
            <StatCard
              label="XP Awarded"
              value={`+${result.xp_awarded} XP`}
              subtext="Added to your Arena profile"
              icon={Zap}
              accentClass="bg-amber-500/15 text-amber-400"
            />
          </div>

          {/* Question-by-question Breakdown */}
          <section className="space-y-3">
            <h2 className="text-lg font-semibold text-white">Question Breakdown</h2>
            {result.breakdown.map((item, idx) => (
              <motion.div
                key={item.question_id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: idx * 0.03 }}
                className={`rounded-2xl border p-5 ${
                  item.is_correct
                    ? "border-emerald-500/30 bg-[#0d142b]/90"
                    : "border-rose-500/30 bg-[#0d142b]/90"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {item.is_correct ? (
                      <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                    ) : (
                      <XCircle className="h-5 w-5 text-rose-400" />
                    )}
                    <h3 className="text-sm font-bold text-white">
                      Q{idx + 1}. {item.title}
                    </h3>
                  </div>
                  <span className="text-xs font-semibold text-slate-300">
                    {item.marks_awarded} / {item.max_marks} marks
                  </span>
                </div>

                <div className="mt-3 grid gap-3 text-xs sm:grid-cols-2">
                  <div className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3">
                    <div className="mb-1 font-semibold text-slate-400">Your Answer</div>
                    <div className="font-mono text-slate-200">
                      {formatAnswerValue(item.user_answer)}
                    </div>
                  </div>
                  <div className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3">
                    <div className="mb-1 font-semibold text-slate-400">Correct Answer</div>
                    <div className="font-mono text-emerald-300">
                      {formatAnswerValue(item.correct_answer)}
                    </div>
                  </div>
                </div>

                {item.explanation && (
                  <p className="mt-3 text-xs leading-relaxed text-slate-400">
                    <strong className="text-slate-300">Explanation:</strong> {item.explanation}
                  </p>
                )}
              </motion.div>
            ))}
          </section>
        </div>
      )}
    </AppShell>
  );
}
