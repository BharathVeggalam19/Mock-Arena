import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Award,
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  ClipboardCheck,
  Flame,
  Lock,
  Target,
  Timer,
  Trophy,
  Zap,
} from "lucide-react";
import { Link } from "react-router-dom";
import { authApi } from "../api/client";
import { AppShell } from "../components/AppShell";
import { StatCard } from "../components/StatCard";
import { useAuth } from "../context/AuthContext";
import type { Achievement, UserProgress } from "../types/api";

const ARENAS = [
  {
    to: "/question-bank",
    title: "Question Bank",
    subtitle: "Create & organize MCQ, output prediction, debugging, and coding questions",
    badge: "Active",
    icon: BookOpen,
    accent: "text-cyan-400",
    border: "border-cyan-500/30 hover:border-cyan-400/50",
  },
  {
    to: "/assessments",
    title: "Assessment Arena",
    subtitle: "Server-timed company-style mock exams with autosave & scoring",
    badge: "Active",
    icon: Timer,
    accent: "text-blue-400",
    border: "border-blue-500/30 hover:border-blue-400/50",
  },
  {
    to: "/interviews",
    title: "Interview Arena",
    subtitle: "Conversational AI mock interviews & structured feedback",
    badge: "Active",
    icon: BrainCircuit,
    accent: "text-purple-400",
    border: "border-purple-500/30 hover:border-purple-400/50",
  },
];

export function DashboardPage() {
  const { user } = useAuth();
  const [progress, setProgress] = useState<UserProgress | null>(null);
  const [achievements, setAchievements] = useState<Achievement[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function loadDashboard() {
      try {
        const [prog, achs] = await Promise.all([
          authApi.getProgress(),
          authApi.getAchievements(),
        ]);
        if (active) {
          setProgress(prog);
          setAchievements(achs);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadDashboard();
    return () => {
      active = false;
    };
  }, []);

  if (!user) return null;

  const unlockedCount = achievements.filter((a) => a.unlocked).length;

  return (
    <AppShell>
      <div className="space-y-8">
        {/* Welcome Banner & Level Progress */}
        <motion.section
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="rounded-2xl border border-indigo-950/80 bg-gradient-to-br from-[#0d142b] via-[#101938] to-[#1a1338] p-6 shadow-xl shadow-black/25 sm:p-8"
        >
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div className="space-y-2">
              <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-semibold text-indigo-300">
                <Target className="h-3.5 w-3.5" />
                {user.profile.target_role} · {user.profile.experience_level}
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">
                Welcome back, {user.full_name}
              </h1>
              <p className="text-sm text-slate-300/80">
                Your Phase 1 profile and gamification foundation are active. Complete modules as
                they unlock to earn XP and climb toward Arena Champion.
              </p>
            </div>
          </div>

          {progress && (
            <div className="mt-6 space-y-2">
              <div className="flex items-center justify-between text-xs text-slate-300">
                <span>
                  Current Tier: <strong className="text-white">{progress.level}</strong>
                </span>
                <span className="text-slate-400">
                  {progress.next_level
                    ? `${progress.xp} / ${progress.next_level_xp} XP to ${progress.next_level}`
                    : "Max Tier Reached"}
                </span>
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-900/90 ring-1 ring-indigo-950">
                <motion.div
                  initial={{ width: 0 }}
                  animate={{ width: `${progress.level_progress_percent}%` }}
                  transition={{ duration: 0.7, ease: "easeOut" }}
                  className="h-full rounded-full bg-gradient-to-r from-blue-500 via-indigo-500 to-purple-500"
                />
              </div>
            </div>
          )}
        </motion.section>

        {/* Dashboard Cards: XP, Level, Streaks, Assessment Progress */}
        <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="Total XP"
            value={user.rewards.xp}
            subtext="Earned from onboarding & activities"
            icon={Zap}
            accentClass="bg-blue-500/15 text-blue-400"
            delay={0.02}
          />
          <StatCard
            label="Current Level"
            value={user.rewards.level}
            subtext={
              progress?.next_level
                ? `Next: ${progress.next_level} (${progress.next_level_xp} XP)`
                : "Top tier unlocked"
            }
            icon={Trophy}
            accentClass="bg-purple-500/15 text-purple-400"
            delay={0.06}
          />
          <StatCard
            label="Daily Streak"
            value={`${user.rewards.current_streak} day${user.rewards.current_streak === 1 ? "" : "s"}`}
            subtext={`Longest streak: ${user.rewards.longest_streak} day${user.rewards.longest_streak === 1 ? "" : "s"}`}
            icon={Flame}
            accentClass="bg-amber-500/15 text-amber-400"
            delay={0.1}
          />
          <StatCard
            label="Assessment Progress"
            value={loading ? "—" : `${progress?.assessments_completed ?? 0} completed`}
            subtext="Timed exams in Assessment Arena"
            icon={ClipboardCheck}
            accentClass="bg-emerald-500/15 text-emerald-400"
            delay={0.14}
          />
        </section>

        {/* Core Modules */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-white">Arena Modules</h2>
            <span className="rounded-full border border-indigo-950 bg-[#0d142b] px-3 py-1 text-xs text-slate-400">
              Phase 2 Active
            </span>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            {ARENAS.map((arena) => (
              <Link
                key={arena.to}
                to={arena.to}
                className={`group rounded-2xl border bg-[#0d142b]/80 p-5 transition hover:-translate-y-0.5 ${arena.border}`}
              >
                <div className="mb-4 flex items-center justify-between">
                  <div className="rounded-xl bg-[#080d1e] p-2.5">
                    <arena.icon className={`h-5 w-5 ${arena.accent}`} />
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                      arena.badge === "Active"
                        ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
                        : "border-slate-800 bg-[#080d1e] text-slate-400"
                    }`}
                  >
                    {arena.badge}
                  </span>
                </div>
                <h3 className="text-base font-bold text-white group-hover:text-indigo-300">
                  {arena.title}
                </h3>
                <p className="mt-1 text-sm text-slate-400">{arena.subtitle}</p>
              </Link>
            ))}
          </div>
        </section>

        {/* Achievements (Real DB state) */}
        <section className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/80 p-6">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Award className="h-5 w-5 text-emerald-400" />
              <h2 className="text-lg font-semibold text-white">Achievements</h2>
            </div>
            <span className="text-xs text-slate-400">
              {unlockedCount} / {achievements.length} unlocked
            </span>
          </div>

          {loading ? (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[1, 2, 3, 4].map((i) => (
                <div key={i} className="h-28 animate-pulse rounded-xl bg-slate-900" />
              ))}
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {achievements.map((ach) => (
                <div
                  key={ach.code}
                  className={`rounded-xl border p-4 transition ${
                    ach.unlocked
                      ? "border-emerald-500/40 bg-emerald-500/10"
                      : "border-indigo-950 bg-[#080d1e]/80 opacity-75"
                  }`}
                >
                  <div className="mb-2 flex items-center justify-between">
                    {ach.unlocked ? (
                      <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                    ) : (
                      <Lock className="h-4 w-4 text-slate-500" />
                    )}
                    <span className="text-xs font-semibold text-slate-300">+{ach.xp_bonus} XP</span>
                  </div>
                  <div className="text-sm font-semibold text-white">{ach.title}</div>
                  <p className="mt-1 text-xs text-slate-400">{ach.description}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
