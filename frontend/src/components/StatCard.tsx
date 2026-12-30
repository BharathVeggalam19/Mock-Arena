import { motion } from "framer-motion";
import type { LucideIcon } from "lucide-react";

interface StatCardProps {
  label: string;
  value: string | number;
  subtext: string;
  icon: LucideIcon;
  accentClass: string;
  delay?: number;
}

export function StatCard({
  label,
  value,
  subtext,
  icon: Icon,
  accentClass,
  delay = 0,
}: StatCardProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, delay }}
      className="rounded-2xl border border-indigo-950/80 bg-[#0d142b]/90 p-5 shadow-lg shadow-black/20 transition hover:border-indigo-500/40"
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          {label}
        </span>
        <div className={`rounded-xl p-2 ${accentClass}`}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <div className="mt-3 text-2xl font-bold tracking-tight text-white">{value}</div>
      <div className="mt-1 text-xs text-slate-400">{subtext}</div>
    </motion.div>
  );
}
