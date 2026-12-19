export function MetricCard({ label, value, note, icon }: { label: string; value: string; note: React.ReactNode; icon: React.ReactNode }) {
  return (
    <article className="p-5 sm:p-6 rounded-3xl border border-white/[0.06] bg-white/[0.02] hover:bg-white/[0.03] hover:border-white/[0.1] backdrop-blur-xl transition-all duration-200">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-mono uppercase tracking-widest text-zinc-500">{label}</p>
        <div className="w-8 h-8 rounded-xl bg-white/[0.04] border border-white/[0.08] flex items-center justify-center text-[#A78BFA] shrink-0">
          {icon}
        </div>
      </div>
      <div className="mt-3 text-3xl font-light tracking-tight text-zinc-100 font-display tabular-nums">{value}</div>
      <div className="mt-1.5 text-xs text-zinc-500">{note}</div>
    </article>
  );
}
