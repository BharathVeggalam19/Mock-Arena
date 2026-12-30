import { useState, type ReactNode } from "react";
import { Flame, Menu, Trophy, Zap } from "lucide-react";
import { Sidebar } from "./Sidebar";
import { useAuth } from "../context/AuthContext";

export function AppShell({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="flex min-h-screen bg-[#070b19] text-slate-100">
      <Sidebar mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} />

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-indigo-950/80 bg-[#070b19]/85 px-4 py-3 backdrop-blur-md sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-indigo-950 bg-[#0d142b] p-2 text-slate-300 hover:text-white lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-sm font-semibold text-slate-300 lg:hidden">
              AI Interview Arena
            </span>
          </div>

          {user && (
            <div className="flex items-center gap-2.5 sm:gap-3">
              <div className="flex items-center gap-1.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-xs font-semibold text-amber-300">
                <Flame className="h-3.5 w-3.5 text-amber-400" />
                <span>{user.rewards.current_streak}d</span>
              </div>
              <div className="flex items-center gap-1.5 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1 text-xs font-semibold text-indigo-300">
                <Zap className="h-3.5 w-3.5 text-indigo-400" />
                <span>{user.rewards.xp} XP</span>
              </div>
              <div className="hidden items-center gap-1.5 rounded-lg border border-indigo-950 bg-[#0d142b] px-2.5 py-1 text-xs font-semibold text-emerald-300 sm:flex">
                <Trophy className="h-3.5 w-3.5 text-emerald-400" />
                <span>{user.rewards.level}</span>
              </div>
            </div>
          )}
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
