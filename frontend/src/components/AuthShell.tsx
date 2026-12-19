import { Activity, BrainCircuit, CheckCircle2, TerminalSquare, Zap } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';

export function AuthShell({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const isRegister = location.pathname.includes('register');

  return (
    <main className="relative flex min-h-screen w-full items-center justify-center p-6 sm:p-10 lg:p-14 overflow-hidden bg-[#08090C] text-zinc-100 selection:bg-[#8B5CF6]/30 selection:text-white">
      {/* Ambient Glacial Radial Glows */}
      <div className="pointer-events-none absolute -top-40 -left-40 w-[680px] h-[680px] rounded-full bg-[radial-gradient(circle,rgba(139,92,246,0.12)_0%,rgba(56,189,248,0.04)_45%,transparent_70%)] blur-3xl" />
      <div className="pointer-events-none absolute -bottom-48 -right-32 w-[620px] h-[620px] rounded-full bg-[radial-gradient(circle,rgba(56,189,248,0.08)_0%,rgba(139,92,246,0.05)_45%,transparent_70%)] blur-3xl" />
      <div className="pointer-events-none absolute inset-0 opacity-[0.06] bg-[radial-gradient(#94A3B8_1px,transparent_1px)] [background-size:24px_24px]" />

      {/* Seamless Split Layout */}
      <div className="relative z-10 w-full max-w-6xl flex flex-col lg:flex-row items-stretch gap-12 lg:gap-16">
        {/* LEFT: Brand & Intelligence Showcase Panel (52%) */}
        <div className="w-full lg:w-[52%] flex flex-col justify-between py-2">
          <div>
            {/* Top Badge & Identity */}
            <div className="flex items-center gap-3.5 mb-10">
              <div className="w-10 h-10 rounded-xl bg-white/[0.04] backdrop-blur-xl text-white flex items-center justify-center border border-white/[0.08]">
                <Zap className="h-5 w-5 text-white" />
              </div>
              <div>
                <div className="flex items-center gap-2.5">
                  <span className="font-display text-lg text-white tracking-tight font-medium">PrepAI</span>
                  <span className="px-2 py-0.5 rounded-full bg-white/[0.04] text-[#A1A1AA] border border-white/[0.08] font-mono text-[10px] uppercase tracking-widest font-medium">
                    Intelligence
                  </span>
                </div>
                <p className="font-mono text-xs text-zinc-500 tracking-wide">Engineering Campus Placement OS</p>
              </div>
            </div>

            {/* Headline & Core Promise */}
            <div className="space-y-5 max-w-xl">
              <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white/[0.03] backdrop-blur-xl border border-white/[0.08] text-[#A1A1AA] text-xs font-normal tracking-wide">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#A78BFA]" />
                Comprehensive Placement OS • 2024–2025 Season
              </div>
              <h1 className="font-display text-3xl sm:text-4xl lg:text-[2.75rem] text-white tracking-tight font-light leading-[1.15]">
                Master Company Placements from OAs to{' '}
                <span className="font-normal bg-gradient-to-r from-[#C4B5FD] via-[#8B5CF6] to-[#38BDF8] bg-clip-text text-transparent">
                  Final Interviews.
                </span>
              </h1>
              <p className="text-[15px] text-[#A1A1AA] font-light leading-relaxed">
                Holistic company-specific intelligence covering Online Assessments, Live Coding Interviews, System Design, and Behavioral Rounds tailored for engineering candidates.
              </p>
            </div>

            {/* Feature Highlights / Value Props */}
            <div className="mt-10 space-y-3 max-w-xl">
              <div className="p-4 rounded-2xl bg-white/[0.03] backdrop-blur-xl border border-white/[0.08] flex items-start gap-4 transition-all duration-300 hover:bg-white/[0.05] hover:border-white/[0.14]">
                <div className="w-9 h-9 rounded-lg bg-[#8B5CF6]/10 border border-[#8B5CF6]/20 flex items-center justify-center text-[#A78BFA] shrink-0 mt-0.5">
                  <Activity className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <h2 className="font-display text-[15px] font-medium text-white">Company OA &amp; Test Patterns</h2>
                  </div>
                  <p className="text-xs text-[#A1A1AA] mt-1 font-light leading-relaxed">
                    Company round blueprints, weighted test-cases, and topic distributions across tracked campus recruiters.
                  </p>
                </div>
              </div>

              <div className="p-4 rounded-2xl bg-white/[0.03] backdrop-blur-xl border border-white/[0.08] flex items-start gap-4 transition-all duration-300 hover:bg-white/[0.05] hover:border-white/[0.14]">
                <div className="w-9 h-9 rounded-lg bg-[#38BDF8]/10 border border-[#38BDF8]/20 flex items-center justify-center text-[#7DD3FC] shrink-0 mt-0.5">
                  <TerminalSquare className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <h2 className="font-display text-[15px] font-medium text-white">Technical &amp; Coding Interviews</h2>
                  <p className="text-xs text-[#A1A1AA] mt-1 font-light leading-relaxed">
                    Adaptive mock interviews with voice interaction, runnable coding exercises, and rubric breakdowns.
                  </p>
                </div>
              </div>

              <div className="p-4 rounded-2xl bg-white/[0.03] backdrop-blur-xl border border-white/[0.08] flex items-start gap-4 transition-all duration-300 hover:bg-white/[0.05] hover:border-white/[0.14]">
                <div className="w-9 h-9 rounded-lg bg-white/[0.05] border border-white/[0.1] flex items-center justify-center text-zinc-200 shrink-0 mt-0.5">
                  <BrainCircuit className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <h2 className="font-display text-[15px] font-medium text-white">Adaptive Placement Profiling</h2>
                  <p className="text-xs text-[#A1A1AA] mt-1 font-light leading-relaxed">
                    BKT mastery with forgetting decay, prerequisite gating, and Elo difficulty calibration across stages.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* RIGHT: Translucent Glass Auth Card (48%) */}
        <div className="w-full lg:w-[48%] flex items-center">
          <div className="w-full rounded-2xl bg-white/[0.03] backdrop-blur-2xl border border-white/[0.08] p-7 sm:p-9 shadow-[0_24px_80px_-20px_rgba(0,0,0,0.85)]">
            {/* Minimal Segmented Tab Switcher */}
            <div className="p-1 rounded-xl bg-[#08090C]/80 border border-white/[0.06] flex items-center mb-7">
              <Link
                to="/login"
                className={`w-1/2 py-2.5 rounded-lg text-xs font-medium text-center transition-all duration-200 ${
                  !isRegister
                    ? 'bg-white/[0.08] text-white border border-white/[0.08]'
                    : 'text-[#71717A] hover:text-zinc-200'
                }`}
              >
                Sign In
              </Link>
              <Link
                to="/register"
                className={`w-1/2 py-2.5 rounded-lg text-xs font-medium text-center transition-all duration-200 ${
                  isRegister
                    ? 'bg-white/[0.08] text-white border border-white/[0.08]'
                    : 'text-[#71717A] hover:text-zinc-200'
                }`}
              >
                Sign Up
              </Link>
            </div>

            {children}
          </div>
        </div>
      </div>
    </main>
  );
}
