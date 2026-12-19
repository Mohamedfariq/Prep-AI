import { ArrowRight, Eye, EyeOff, Lock, Mail } from 'lucide-react';
import { FormEvent, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AuthShell } from '../components/AuthShell';
import { useAuth } from '../context/AuthContext';

export function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError('');
    setLoading(true);
    try {
      await login(email, password, remember);
      navigate('/dashboard');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to sign in. Check your credentials.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell>
      <div className="mb-6">
        <h3 className="font-display text-xl sm:text-2xl font-normal text-white tracking-tight">Welcome back, Candidate</h3>
        <p className="text-xs sm:text-sm text-[#A1A1AA] font-light mt-1">
          Sign in with your email and password to access your workspace
        </p>
      </div>

      <form className="space-y-4" onSubmit={submit}>
        <div>
          <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5" htmlFor="login-email">
            College or Personal Email
          </label>
          <div className="relative flex items-center">
            <Mail className="absolute left-3.5 text-[#71717A] h-4 w-4 pointer-events-none" />
            <input
              id="login-email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              type="email"
              placeholder="candidate@campus.edu"
              className="w-full h-11 pl-10 pr-3 rounded-xl bg-white/[0.03] border border-white/[0.08] text-white text-sm placeholder:text-[#71717A] focus:outline-none focus:border-[#8B5CF6] focus:bg-white/[0.05] transition-all"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5" htmlFor="login-password">
            Password
          </label>
          <div className="relative flex items-center">
            <Lock className="absolute left-3.5 text-[#71717A] h-4 w-4 pointer-events-none" />
            <input
              id="login-password"
              autoComplete="current-password"
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              placeholder="••••••••••••"
              className="w-full h-11 pl-10 pr-10 rounded-xl bg-white/[0.03] border border-white/[0.08] text-white text-sm placeholder:text-[#71717A] focus:outline-none focus:border-[#8B5CF6] focus:bg-white/[0.05] transition-all"
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              className="absolute right-3.5 text-[#71717A] hover:text-zinc-200 flex items-center justify-center transition-colors"
              tabIndex={-1}
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between pt-1">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              className="w-4 h-4 rounded bg-white/[0.04] border-white/[0.12] text-[#8B5CF6] focus:ring-[#8B5CF6]/20 accent-[#8B5CF6]"
            />
            <span className="text-xs text-[#A1A1AA]">Remember device for 30 days</span>
          </label>
          <a href="#forgot" className="text-xs text-[#A78BFA] hover:text-white font-medium transition-colors">
            Forgot password?
          </a>
        </div>

        {error && (
          <p className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
            {error}
          </p>
        )}

        <button
          className="w-full h-11 mt-2 rounded-xl bg-zinc-100 hover:bg-white text-[#08090C] font-semibold flex items-center justify-center gap-2 shadow-sm transition-all duration-150 active:scale-[0.99] disabled:opacity-50"
          type="submit"
          disabled={loading}
        >
          <span>{loading ? 'Authenticating...' : 'Sign In to PrepAI'}</span>
          <ArrowRight className="h-4 w-4" />
        </button>
      </form>
    </AuthShell>
  );
}
