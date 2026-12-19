import {
  BarChart3,
  Bell,
  BookOpen,
  Bot,
  Building2,
  CalendarRange,
  ChevronDown,
  ClipboardCheck,
  FileText,
  Gauge,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  TrendingUp,
  UserRound,
  X,
  Zap,
} from 'lucide-react';
import { useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const navGroups = [
  {
    label: 'OVERVIEW',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/settings', label: 'Resume & Profile', icon: FileText, badge: 'AI' },
      { to: '/companies', label: 'Companies', icon: Building2, badge: '100' },
      { to: '/planner', label: 'Preparation Plan', icon: CalendarRange, badge: 'Plan' },
      { to: '/personalized-oa', label: 'Personalized OA', icon: ClipboardCheck, dot: true },
      { to: '/interview', label: 'Interview Preparation', icon: Bot, badge: '100+' },
    ],
  },
  {
    label: 'INTELLIGENCE',
    items: [
      { to: '/skill-profile', label: 'My Skill Profile', icon: UserRound },
      { to: '/performance', label: 'Performance History', icon: Gauge },
      { to: '/recommendations', label: 'Recommendations', icon: TrendingUp, badge: 'New' },
    ],
  },
  {
    label: 'WORKSPACE',
    items: [
      { to: '/question-bank', label: 'Question Bank', icon: BookOpen },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
];

function getWorkspaceTitle(pathname: string): string {
  if (pathname.startsWith('/companies/')) return 'Company Intelligence';
  if (pathname.startsWith('/companies')) return 'Companies';
  if (pathname.startsWith('/planner')) return 'Preparation Plan';
  if (pathname.startsWith('/personalized-oa')) return 'Personalized OA';
  if (pathname.startsWith('/interview')) return 'Interview Preparation';
  if (pathname.startsWith('/skill-profile')) return 'My Skill Profile';
  if (pathname.startsWith('/performance')) return 'Performance History';
  if (pathname.startsWith('/recommendations')) return 'Recommendations';
  if (pathname.startsWith('/question-bank')) return 'Question Bank';
  if (pathname.startsWith('/settings')) return 'Resume & Settings';
  return 'Dashboard';
}

export function AppLayout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  // Hide platform navigation sidebar & generic header during an active OA or Interview session
  const isInterviewRoute = location.pathname.includes('/interview/');
  const isOARoute =
    location.pathname.includes('/oa/') ||
    isInterviewRoute ||
    (location.pathname.startsWith('/personalized-oa/') && location.pathname !== '/personalized-oa');
  const workspaceTitle = getWorkspaceTitle(location.pathname);

  function signOut() {
    logout();
    navigate('/login');
  }

  return (
    <div className="relative min-h-screen w-full bg-[#08090C] text-zinc-100 flex overflow-x-hidden selection:bg-[#8B5CF6]/25 selection:text-zinc-100">
      {/* Ambient Glacial Radial Glows */}
      <div className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
        <div className="absolute -top-40 -left-40 w-[620px] h-[620px] rounded-full bg-[radial-gradient(circle,_rgba(139,92,246,0.09)_0%,_transparent_70%)] blur-3xl" />
        <div className="absolute top-1/4 right-0 w-[520px] h-[520px] rounded-full bg-[radial-gradient(circle,_rgba(56,189,248,0.05)_0%,_transparent_70%)] blur-3xl" />
        <div className="absolute bottom-0 left-1/3 w-[480px] h-[480px] rounded-full bg-[radial-gradient(circle,_rgba(167,139,250,0.05)_0%,_transparent_70%)] blur-3xl" />
      </div>

      {/* Mobile Menu Button (hidden during OA) */}
      {!isOARoute && (
        <button
          className="fixed left-4 top-3.5 z-50 rounded-xl bg-white/[0.04] backdrop-blur-xl border border-white/[0.08] p-2.5 text-zinc-100 shadow-xl lg:hidden"
          onClick={() => setOpen(true)}
          aria-label="Open navigation"
        >
          <Menu className="h-5 w-5" />
        </button>
      )}

      {/* Seamless Glacial Sidebar Navigation (hidden during OA) */}
      {!isOARoute && (
        <aside
          className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-white/[0.06] bg-[#08090C]/95 lg:bg-transparent backdrop-blur-xl transition-transform duration-200 lg:translate-x-0 ${
            open ? 'translate-x-0' : '-translate-x-full'
          }`}
        >
        {/* Brand Header */}
        <div className="flex h-16 items-center justify-between px-6">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-xl bg-white/[0.04] border border-white/[0.08] backdrop-blur-xl flex items-center justify-center">
              <Zap className="h-4 w-4 text-zinc-100" />
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <span className="text-sm font-medium text-zinc-100 tracking-tight font-display">PrepAI</span>
              </div>
              <p className="text-[10px] font-mono tracking-wider text-zinc-500 uppercase leading-none mt-0.5">
                Placement Intelligence
              </p>
            </div>
          </div>
          <button
            className="text-zinc-400 hover:text-zinc-100 lg:hidden"
            onClick={() => setOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Nav Items */}
        <nav className="flex-1 overflow-y-auto px-4 py-4 space-y-6">
          {navGroups.map((group) => (
            <div key={group.label}>
              <p className="mb-2 px-3 text-[10px] font-medium font-mono uppercase tracking-widest text-zinc-500">
                {group.label}
              </p>
              <div className="space-y-1">
                {group.items.map((item) => (
                  <NavLink
                    key={`${group.label}-${item.label}`}
                    to={item.to}
                    onClick={() => setOpen(false)}
                    className={({ isActive }) =>
                      `group relative flex items-center gap-3 rounded-xl px-3 py-2 text-[13px] transition-all duration-150 ${
                        isActive
                          ? 'bg-white/[0.06] text-zinc-100 font-medium'
                          : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04]'
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && (
                          <span className="absolute left-0 top-1/2 -translate-y-1/2 w-0.5 h-4 bg-[#8B5CF6] rounded-r-full" />
                        )}
                        <item.icon
                          className={`h-4 w-4 shrink-0 transition-colors ${
                            isActive ? 'text-zinc-100' : 'text-zinc-500 group-hover:text-zinc-300'
                          }`}
                        />
                        <span className="flex-1 truncate">{item.label}</span>
                        {item.badge && (
                          <span className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
                            {item.badge}
                          </span>
                        )}
                        {item.dot && <span className="h-1.5 w-1.5 rounded-full bg-emerald-400/80" />}
                        {isActive && !item.badge && !item.dot && (
                          <span className="h-1.5 w-1.5 rounded-full bg-[#8B5CF6]/80" />
                        )}
                      </>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>

        {/* Bottom Profile Footer */}
        <div className="border-t border-white/[0.06] p-4">
          <div className="flex items-center gap-3 rounded-2xl border border-white/[0.06] bg-white/[0.03] backdrop-blur-xl p-2.5">
            <div className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-white/[0.06] border border-white/[0.1] text-[11px] font-medium text-zinc-100">
              {user?.name?.slice(0, 2).toUpperCase() || 'CA'}
              <span className="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-emerald-400 ring-2 ring-[#08090C]" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-medium text-zinc-100">{user?.name || 'Candidate'}</p>
              <p className="truncate text-[10px] font-mono text-zinc-500">
                {user?.branch
                  ? `${user.branch}${user?.graduation_year ? ` '${String(user.graduation_year).slice(-2)}` : ''}`
                  : user?.email || ''}
              </p>
            </div>
            <button
              onClick={signOut}
              aria-label="Logout"
              className="p-1.5 rounded-lg text-zinc-500 hover:text-zinc-200 hover:bg-white/[0.06] transition-colors"
              title="Sign Out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>
      )}

      {/* Main Workspace Area (full width when OA is active, otherwise indented by sidebar) */}
      <div className={`${isOARoute ? 'w-full' : 'lg:pl-64'} flex flex-col flex-1 w-full min-h-screen min-w-0 transition-all`}>
        {/* Minimalist Translucent Header (hidden during OA to maximize assessment workspace) */}
        {!isOARoute && (
          <header className="sticky top-0 z-30 flex h-16 w-full items-center justify-between border-b border-white/[0.06] bg-[#08090C]/70 px-4 sm:px-6 lg:px-10 backdrop-blur-xl">
            <div className="ml-12 flex items-center gap-2 lg:ml-0 text-xs">
              <span className="text-zinc-500">Workspace</span>
              <span className="text-zinc-700">/</span>
              <h1 className="text-zinc-100 font-medium tracking-tight">{workspaceTitle}</h1>
            </div>

            <div className="flex items-center gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-white/[0.06] border border-white/[0.1] text-xs font-medium text-zinc-100">
                {user?.name?.slice(0, 2).toUpperCase() || 'CA'}
              </div>
              <span className="hidden text-xs font-medium text-zinc-300 md:inline">
                {user?.name || 'Candidate'}
              </span>
            </div>
          </header>
        )}

        {/* Content Outlet - Full Width Fits Properly */}
        <main className={`w-full flex-1 ${isInterviewRoute ? 'p-0' : isOARoute ? 'p-3 sm:p-5' : 'p-4 sm:p-6 lg:p-10'} min-w-0`}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
