import { motion } from "framer-motion";
import { Clock, Layers } from "lucide-react";
import { Link } from "react-router-dom";
import { AppShell } from "../components/AppShell";

interface PlannedModulePageProps {
  title: string;
  phase: string;
  description: string;
  plannedCapabilities: string[];
}

export function PlannedModulePage({
  title,
  phase,
  description,
  plannedCapabilities,
}: PlannedModulePageProps) {
  return (
    <AppShell>
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        className="mx-auto max-w-3xl rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-6 sm:p-8"
      >
        <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-semibold text-indigo-300">
          <Clock className="h-3.5 w-3.5" />
          Planned Module · {phase}
        </div>

        <h1 className="mt-4 text-2xl font-bold text-white sm:text-3xl">{title}</h1>
        <p className="mt-2 text-sm leading-relaxed text-slate-400">{description}</p>

        <div className="mt-6 rounded-xl border border-indigo-950 bg-[#080d1e] p-5">
          <div className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
            <Layers className="h-4 w-4 text-indigo-400" />
            Scheduled Deliverables
          </div>
          <ul className="space-y-2 text-sm text-slate-300">
            {plannedCapabilities.map((item) => (
              <li key={item} className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="mt-6">
          <Link
            to="/dashboard"
            className="inline-flex items-center rounded-xl bg-gradient-to-r from-blue-600 to-purple-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:from-blue-500 hover:to-purple-500"
          >
            ← Back to Dashboard
          </Link>
        </div>
      </motion.div>
    </AppShell>
  );
}
