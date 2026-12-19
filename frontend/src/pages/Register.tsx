import { ArrowRight, CheckCircle2, Eye, EyeOff, Lock, Mail, User } from 'lucide-react';
import { FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AuthShell } from '../components/AuthShell';
import { useAuth } from '../context/AuthContext';

export function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: '',
    email: '',
    branch: 'Computer Science Engineering',
    graduation_year: 2025,
    password: '',
  });
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError('');
    if (!/^(?=.*\d).{8,}$/.test(form.password)) {
      setError('Password must contain at least 8 characters and 1 number.');
      return;
    }
    setLoading(true);
    try {
      await register(form);
      navigate('/dashboard');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to create account.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell>
      <div className="mb-6">
        <h3 className="font-display text-xl sm:text-2xl font-normal text-white tracking-tight">Create your Candidate Account</h3>
        <p className="text-xs sm:text-sm text-[#A1A1AA] font-light mt-1">
          Register with your email to begin personalized placement preparation
        </p>
      </div>

      <form className="space-y-3.5" onSubmit={submit}>
        <div>
          <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5" htmlFor="signup-name">
            Full Name
          </label>
          <div className="relative flex items-center">
            <User className="absolute left-3.5 text-[#71717A] h-4 w-4 pointer-events-none" />
            <input
              id="signup-name"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              required
              type="text"
              placeholder="Full Name"
              className="w-full h-11 pl-10 pr-3 rounded-xl bg-white/[0.03] border border-white/[0.08] text-white text-sm placeholder:text-[#71717A] focus:outline-none focus:border-[#8B5CF6] focus:bg-white/[0.05] transition-all"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5" htmlFor="signup-email">
            College or Personal Email
          </label>
          <div className="relative flex items-center">
            <Mail className="absolute left-3.5 text-[#71717A] h-4 w-4 pointer-events-none" />
            <input
              id="signup-email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              required
              type="email"
              placeholder="candidate@campus.edu"
              className="w-full h-11 pl-10 pr-3 rounded-xl bg-white/[0.03] border border-white/[0.08] text-white text-sm placeholder:text-[#71717A] focus:outline-none focus:border-[#8B5CF6] focus:bg-white/[0.05] transition-all"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5">Graduation Year</label>
            <select
              value={form.graduation_year}
              onChange={(e) => setForm({ ...form, graduation_year: Number(e.target.value) })}
              className="w-full h-11 px-3 rounded-xl bg-white/[0.03] border border-white/[0.08] text-white text-sm focus:outline-none focus:border-[#8B5CF6] focus:bg-white/[0.05] transition-all"
            >
              {[2024, 2025, 2026, 2027, 2028].map((year) => (
                <option key={year} value={year} className="bg-[#0E1015] text-white">
                  {year}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5">Branch</label>
            <input
              value={form.branch}
              onChange={(e) => setForm({ ...form, branch: e.target.value })}
              required
              placeholder="CSE / IT"
              className="w-full h-11 px-3 rounded-xl bg-white/[0.03] border border-white/[0.08] text-white text-sm placeholder:text-[#71717A] focus:outline-none focus:border-[#8B5CF6] focus:bg-white/[0.05] transition-all"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-[#A1A1AA] mb-1.5" htmlFor="signup-password">
            Create Password
          </label>
          <div className="relative flex items-center">
            <Lock className="absolute left-3.5 text-[#71717A] h-4 w-4 pointer-events-none" />
            <input
              id="signup-password"
              type={showPassword ? 'text' : 'password'}
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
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
          <div className="flex items-center gap-1.5 mt-1.5 text-xs text-[#71717A]">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400/80 shrink-0" />
            <span>At least 8 characters and 1 number</span>
          </div>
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
          <span>{loading ? 'Creating Account...' : 'Create Account'}</span>
          <ArrowRight className="h-4 w-4" />
        </button>

        <div className="text-center pt-2">
          <p className="text-xs text-[#71717A]">
            Already have an account?{' '}
            <Link className="text-[#A78BFA] hover:text-white font-medium transition-colors" to="/login">
              Sign in
            </Link>
          </p>
        </div>
      </form>
    </AuthShell>
  );
}
