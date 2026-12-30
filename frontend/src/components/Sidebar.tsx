import {
  BarChart3,
  BrainCircuit,
  Database,
  FileText,
  LayoutDashboard,
  LogOut,
  Sparkles,
  Timer,
  X,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  badge?: string;
}

export const NAV_ITEMS: NavItem[] = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard, badge: "Active" },
  { to: "/question-bank", label: "Question Bank", icon: Database, badge: "Active" },
  { to: "/documents", label: "Papers & RAG", icon: FileText, badge: "Active" },
  { to: "/assessments", label: "Assessment Arena", icon: Timer, badge: "Active" },
  { to: "/ai-generator", label: "AI Question Gen", icon: Sparkles, badge: "Active" },
  { to: "/interviews", label: "AI Mock Interview", icon: BrainCircuit, badge: "Active" },
  { to: "/analytics", label: "Analytics", icon: BarChart3, badge: "Phase 7" },
];

interface SidebarProps {
  mobileOpen: boolean;
  onClose: () => void;
}

export function Sidebar({ mobileOpen, onClose }: SidebarProps) {
  const { user, logout } = useAuth();

  const content = (
    <div className="flex h-full flex-col border-r border-indigo-950/80 bg-[#090f24] px-4 py-5">
      <div className="flex items-center justify-between px-2">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 via-indigo-500 to-purple-600 shadow-lg shadow-indigo-500/25">
            <Sparkles className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">AI Interview Arena</div>
            <div className="text-[11px] font-medium text-indigo-300/80">Phase 1 · Foundation</div>
          </div>
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          aria-label="Close sidebar"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <div className="mt-6 space-y-1">
        <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Modules
        </div>
        {NAV_ITEMS.map((item) => {
          const isActiveModule = item.badge === "Active";
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={onClose}
              className={({ isActive }) =>
                `flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-gradient-to-r from-blue-600/25 to-purple-600/25 text-white ring-1 ring-indigo-500/40"
                    : "text-slate-400 hover:bg-slate-900/80 hover:text-slate-200"
                }`
              }
            >
              <span className="flex items-center gap-3">
                <item.icon className="h-4 w-4 shrink-0 text-indigo-400" />
                <span>{item.label}</span>
              </span>
              {item.badge && (
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    isActiveModule
                      ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                      : "bg-slate-800/90 text-slate-400"
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </NavLink>
          );
        })}
      </div>

      {user && (
        <div className="mt-auto border-t border-indigo-950/80 pt-4">
          <div className="mb-3 rounded-xl border border-indigo-950/80 bg-[#0d142b] p-3">
            <div className="truncate text-sm font-semibold text-white">{user.full_name}</div>
            <div className="truncate text-xs text-slate-400">{user.email}</div>
          </div>
          <button
            onClick={logout}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-800 bg-slate-900/80 px-3 py-2 text-xs font-semibold text-slate-300 transition hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-300"
          >
            <LogOut className="h-4 w-4" />
            Sign Out
          </button>
        </div>
      )}
    </div>
  );

  return (
    <>
      {/* Desktop fixed sidebar */}
      <aside className="hidden w-72 shrink-0 lg:block">{content}</aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
          <aside className="relative z-10 w-72 max-w-[85vw]">{content}</aside>
        </div>
      )}
    </>
  );
}
