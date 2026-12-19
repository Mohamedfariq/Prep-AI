export function LoadingState({ label = 'Loading data...' }: { label?: string }) {
  return (
    <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 text-xs sm:text-sm text-zinc-400 flex items-center gap-3">
      <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-[#8B5CF6] border-t-transparent" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({ title, body, action }: { title: string; body: string; action?: React.ReactNode }) {
  return (
    <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
      <h3 className="text-lg sm:text-xl font-normal text-zinc-100 tracking-tight font-display">{title}</h3>
      <p className="mt-2 max-w-2xl text-xs sm:text-sm text-zinc-400 leading-relaxed">{body}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
