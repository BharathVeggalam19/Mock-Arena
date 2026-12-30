import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowLeft,
  Award,
  CheckCircle2,
  Lightbulb,
  Sparkles,
  TrendingUp,
  XCircle,
  Zap,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { interviewsApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import { StatCard } from "../components/StatCard";
import type { InterviewFeedback } from "../types/api";

export function InterviewFeedbackPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const [feedback, setFeedback] = useState<InterviewFeedback | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!sessionId) return;
    let active = true;
    async function load() {
      setLoading(true);
      try {
        const data = await interviewsApi.getFeedback(sessionId!);
        if (active) setFeedback(data);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load feedback");
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [sessionId]);

  return (
    <AppShell>
      {loading ? (
        <div className="space-y-4">
          <div className="h-32 animate-pulse rounded-2xl bg-slate-900" />
          <div className="h-64 animate-pulse rounded-2xl bg-slate-900" />
        </div>
      ) : error || !feedback ? (
        <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-300">
          {error ?? "Feedback not found."}
        </div>
      ) : (
        <div className="space-y-6">
          <div>
            <Link
              to="/interviews"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-300 hover:text-white"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to AI Mock Interviews
            </Link>
            <h1 className="mt-2 text-2xl font-bold text-white">
              Interview Feedback — {feedback.session.role}
            </h1>
            <p className="mt-1 text-sm text-slate-400">{feedback.summary}</p>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard
              label="Overall Score"
              value={`${feedback.overall_score}/100`}
              subtext={`Status: ${feedback.session.status}`}
              icon={Award}
              accentClass="bg-purple-500/15 text-purple-400"
            />
            <StatCard
              label="Questions Evaluated"
              value={feedback.evaluations.length}
              subtext={`${feedback.session.interview_type} interview`}
              icon={TrendingUp}
              accentClass="bg-blue-500/15 text-blue-400"
            />
            <StatCard
              label="XP Awarded"
              value={`+${feedback.session.xp_awarded} XP`}
              subtext="Added to your Arena profile"
              icon={Zap}
              accentClass="bg-amber-500/15 text-amber-400"
            />
          </div>

          {/* Dimension Averages */}
          {Object.keys(feedback.dimension_averages).length > 0 && (
            <section className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-6">
              <h2 className="mb-4 text-lg font-semibold text-white">Dimension Breakdown</h2>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                {Object.entries(feedback.dimension_averages).map(([dim, score]) => (
                  <div key={dim} className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3.5">
                    <div className="text-xs capitalize text-slate-400">
                      {dim.replace(/_/g, " ")}
                    </div>
                    <div className="mt-1 text-xl font-bold text-white">{score}/100</div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Strengths, Weaknesses, Recommendations */}
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="rounded-2xl border border-emerald-500/30 bg-[#0d142b]/90 p-5">
              <h3 className="mb-3 flex items-center gap-2 text-sm font-bold text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                Strengths
              </h3>
              <ul className="space-y-2 text-xs text-slate-300">
                {feedback.strengths.map((s, i) => (
                  <li key={i}>• {s}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-2xl border border-rose-500/30 bg-[#0d142b]/90 p-5">
              <h3 className="mb-3 flex items-center gap-2 text-sm font-bold text-rose-300">
                <XCircle className="h-4 w-4" />
                Areas to Improve
              </h3>
              <ul className="space-y-2 text-xs text-slate-300">
                {feedback.weaknesses.map((w, i) => (
                  <li key={i}>• {w}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-2xl border border-indigo-500/30 bg-[#0d142b]/90 p-5">
              <h3 className="mb-3 flex items-center gap-2 text-sm font-bold text-indigo-300">
                <Lightbulb className="h-4 w-4" />
                Recommendations
              </h3>
              <ul className="space-y-2 text-xs text-slate-300">
                {feedback.recommendations.map((r, i) => (
                  <li key={i}>• {r}</li>
                ))}
              </ul>
            </div>
          </div>

          {/* Question-wise Evaluations */}
          <section className="space-y-3">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
              <Sparkles className="h-5 w-5 text-indigo-400" />
              Question-by-Question Evaluation
            </h2>
            {feedback.evaluations.map((ev, idx) => {
              const q = feedback.questions.find((item) => item.id === ev.interview_question_id);
              return (
                <motion.div
                  key={ev.id}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="space-y-3 rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-sm font-bold text-white">
                      Q{idx + 1}: {q?.question_text ?? "Interview Question"}
                    </div>
                    <span className="rounded-full bg-indigo-500/20 px-3 py-1 text-xs font-bold text-indigo-200">
                      {ev.overall_score}/100
                    </span>
                  </div>

                  <p className="text-xs text-slate-300">{ev.feedback}</p>

                  <div className="grid gap-3 text-xs sm:grid-cols-2">
                    <div className="rounded-xl border border-emerald-500/20 bg-[#080d1e] p-3">
                      <div className="mb-1 font-semibold text-emerald-300">Answered Correctly</div>
                      <ul className="space-y-1 text-slate-300">
                        {ev.correct_points.length > 0 ? (
                          ev.correct_points.map((pt, i) => <li key={i}>• {pt}</li>)
                        ) : (
                          <li className="text-slate-500">None highlighted</li>
                        )}
                      </ul>
                    </div>

                    <div className="rounded-xl border border-amber-500/20 bg-[#080d1e] p-3">
                      <div className="mb-1 font-semibold text-amber-300">Missing Concepts</div>
                      <ul className="space-y-1 text-slate-300">
                        {ev.missing_concepts.length > 0 ? (
                          ev.missing_concepts.map((mc, i) => <li key={i}>• {mc}</li>)
                        ) : (
                          <li className="text-slate-500">None</li>
                        )}
                      </ul>
                    </div>
                  </div>

                  {ev.suggested_answer && (
                    <div className="rounded-xl border border-indigo-950 bg-[#080d1e] p-3 text-xs">
                      <div className="mb-1 font-semibold text-indigo-300">Suggested Answer</div>
                      <p className="text-slate-300">{ev.suggested_answer}</p>
                    </div>
                  )}
                </motion.div>
              );
            })}
          </section>
        </div>
      )}
    </AppShell>
  );
}
