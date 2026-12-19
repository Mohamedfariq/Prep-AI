import { Zap } from 'lucide-react';

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-3">
      <div className="w-10 h-10 rounded-xl bg-[#1e1b4b] border border-indigo-500/30 text-indigo-400 flex items-center justify-center shadow-lg shadow-indigo-950/50 shrink-0">
        <Zap className="h-5 w-5 fill-indigo-400 text-indigo-400" />
      </div>
      {!compact && (
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xl font-bold tracking-tight text-white">PrepAI</span>
            <span className="px-2 py-0.5 rounded-full bg-[#1e1b4b] border border-indigo-500/30 text-indigo-300 font-mono text-[11px] uppercase tracking-wider font-semibold">
              INTELLIGENCE
            </span>
          </div>
          <p className="font-mono text-[11px] text-slate-400">Engineering Campus Placement OS</p>
        </div>
      )}
    </div>
  );
}

