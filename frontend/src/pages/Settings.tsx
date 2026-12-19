import { FormEvent, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { UploadCloud, FileText, Trash2, ExternalLink, CheckCircle2, AlertCircle } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';

export function Settings() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  // Basic Profile State
  const [form, setForm] = useState({
    branch: user?.branch || '',
    graduation_year: user?.graduation_year || 2025,
    bio: '',
    target_company: '',
  });
  const [profileLoading, setProfileLoading] = useState(true);
  const [saved, setSaved] = useState(false);

  // Resume State
  const [resumeData, setResumeData] = useState<{
    filename: string | null;
    signedUrl: string | null;
    skills: string[];
    projects: any[];
    education: any[];
  }>({
    filename: null,
    signedUrl: null,
    skills: [],
    projects: [],
    education: [],
  });

  const [uploading, setUploading] = useState(false);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  // Load existing profile from backend
  useEffect(() => {
    api.get('/api/candidate/profile')
      .then((res) => {
        const data = res.data;
        setForm({
          branch: data.branch || user?.branch || '',
          graduation_year: data.graduation_year || user?.graduation_year || 2025,
          bio: data.bio || '',
          target_company: data.target_company || '',
        });
        setResumeData({
          filename: data.resume_filename,
          signedUrl: data.resume_signed_url,
          skills: data.parsed_skills || [],
          projects: data.parsed_projects || [],
          education: data.parsed_education || [],
        });
      })
      .catch((err) => console.error('Failed to load profile', err))
      .finally(() => setProfileLoading(false));
  }, [user]);

  async function handleProfileSubmit(event: FormEvent) {
    event.preventDefault();
    try {
      await api.put('/api/candidate/profile', form);
      if (form.target_company) {
        await api.post('/api/candidate/target-company', {
          company_id: form.target_company.toLowerCase(),
          company_name: form.target_company,
          is_primary: true,
        });
      }
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch (err) {
      console.error('Failed to update profile', err);
    }
  }

  async function handleResumeUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setUploadError('Only PDF resume files are accepted.');
      return;
    }

    setUploading(true);
    setUploadError(null);
    setUploadMessage('Uploading resume & parsing with AI...');

    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await api.post('/api/candidate/resume/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const data = res.data;
      setResumeData({
        filename: data.filename,
        signedUrl: data.signed_url,
        skills: data.parsed.skills || [],
        projects: data.parsed.projects || [],
        education: data.parsed.education || [],
      });
      setUploadMessage('Resume successfully uploaded and parsed!');
      setTimeout(() => setUploadMessage(null), 4000);
    } catch (err: any) {
      setUploadError(err.response?.data?.detail || 'Failed to upload resume.');
    } finally {
      setUploading(false);
    }
  }

  async function handleDeleteResume() {
    if (!window.confirm('Are you sure you want to delete your resume and clear extracted data?')) return;
    try {
      await api.delete('/api/candidate/resume');
      setResumeData({
        filename: null,
        signedUrl: null,
        skills: [],
        projects: [],
        education: [],
      });
    } catch (err) {
      console.error('Failed to delete resume', err);
    }
  }

  function signOut() {
    logout();
    navigate('/login');
  }

  return (
    <div className="space-y-6 w-full min-w-0 pb-16">
      <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 relative overflow-hidden">
        <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none"></div>
        <div className="relative z-10">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono text-[11px] mb-3">
            <span className="w-1.5 h-1.5 rounded-full bg-[#8B5CF6]"></span>
            Profile Preferences &amp; IAM
          </div>
          <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">Candidate Settings &amp; Profile</h1>
          <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light">
            Manage your personal details, target companies, and upload your resume for automated skill extraction.
          </p>
        </div>
      </section>

      {/* Candidate Profile Details */}
      <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 space-y-6">
        <div className="border-b border-white/[0.06] pb-4">
          <h2 className="text-lg font-medium text-zinc-100 font-display">Academic &amp; Target Profile</h2>
          <p className="text-xs text-zinc-500 mt-0.5">Parameters used to calibrate recommendations and company OA simulations.</p>
        </div>
        <form className="space-y-5" onSubmit={handleProfileSubmit}>
          <div className="grid gap-4 md:grid-cols-2">
            <label className="block">
              <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">Email Address</span>
              <div className="mt-1.5 px-3.5 py-2.5 rounded-xl bg-white/[0.02] border border-white/[0.06] text-zinc-400 text-xs sm:text-sm font-mono cursor-not-allowed">
                {user?.email}
              </div>
            </label>
            <label className="block">
              <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">Full Name</span>
              <div className="mt-1.5 px-3.5 py-2.5 rounded-xl bg-white/[0.02] border border-white/[0.06] text-zinc-400 text-xs sm:text-sm font-mono cursor-not-allowed">
                {user?.name}
              </div>
            </label>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <label className="block">
              <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">Branch / Major</span>
              <input
                className="mt-1.5 w-full px-3.5 py-2.5 rounded-xl bg-white/[0.03] border border-white/[0.08] text-zinc-100 text-xs sm:text-sm placeholder:text-zinc-500 focus:outline-none focus:border-[#8B5CF6] transition-all"
                value={form.branch}
                onChange={(e) => setForm({ ...form, branch: e.target.value })}
                placeholder="Computer Science & Engineering"
              />
            </label>
            <label className="block">
              <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">Graduation Year</span>
              <input
                type="number"
                className="mt-1.5 w-full px-3.5 py-2.5 rounded-xl bg-white/[0.03] border border-white/[0.08] text-zinc-100 text-xs sm:text-sm placeholder:text-zinc-500 focus:outline-none focus:border-[#8B5CF6] transition-all font-mono"
                value={form.graduation_year}
                onChange={(e) => setForm({ ...form, graduation_year: Number(e.target.value) })}
              />
            </label>
          </div>

          <label className="block">
            <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">Primary Target Company</span>
            <input
              className="mt-1.5 w-full px-3.5 py-2.5 rounded-xl bg-white/[0.03] border border-white/[0.08] text-zinc-100 text-xs sm:text-sm placeholder:text-zinc-500 focus:outline-none focus:border-[#8B5CF6] transition-all"
              value={form.target_company}
              onChange={(e) => setForm({ ...form, target_company: e.target.value })}
              placeholder="Google, Amazon, Microsoft, Uber, Atlassian..."
            />
          </label>

          <label className="block">
            <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">Bio / Focus Statement</span>
            <textarea
              className="mt-1.5 w-full px-3.5 py-2.5 rounded-xl bg-white/[0.03] border border-white/[0.08] text-zinc-100 text-xs sm:text-sm placeholder:text-zinc-500 focus:outline-none focus:border-[#8B5CF6] transition-all resize-none h-24"
              value={form.bio}
              onChange={(e) => setForm({ ...form, bio: e.target.value })}
              placeholder="Aspiring software engineer focusing on high-performance distributed systems, algorithms, and system architecture..."
            />
          </label>

          {saved && (
            <div className="flex items-center gap-2 rounded-2xl bg-emerald-500/10 border border-emerald-500/25 p-3.5 text-emerald-300 text-xs sm:text-sm">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" /> Profile changes successfully persisted.
            </div>
          )}

          <div className="flex gap-3 pt-2">
            <button
              className="primary-btn py-2.5 px-5 text-xs sm:text-sm"
              type="submit"
            >
              Save Profile
            </button>
            <button
              className="secondary-btn py-2.5 px-5 text-xs sm:text-sm"
              type="button"
              onClick={signOut}
            >
              Logout
            </button>
          </div>
        </form>
      </div>

      {/* Resume Management & Parsing */}
      <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 space-y-6">
        <div className="border-b border-white/[0.06] pb-4">
          <h2 className="text-lg font-medium text-zinc-100 font-display">Resume Management (Private Object Storage)</h2>
          <p className="text-xs text-zinc-500 mt-0.5">
            Resumes are stored securely in Supabase Storage with expiring signed URLs. PII is redacted before AI parsing.
          </p>
        </div>

        {resumeData.filename ? (
          <div className="rounded-2xl border border-white/[0.08] p-5 bg-white/[0.03] space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#C4B5FD] rounded-xl">
                  <FileText className="h-6 w-6" />
                </div>
                <div>
                  <h4 className="font-medium text-sm text-zinc-100">{resumeData.filename}</h4>
                  <span className="text-xs text-emerald-400 font-medium flex items-center gap-1 mt-0.5">
                    <CheckCircle2 className="h-3.5 w-3.5" /> Encrypted &amp; Stored in Supabase
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-2">
                {resumeData.signedUrl && (
                  <a
                    href={resumeData.signedUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="secondary-btn py-1.5 px-3 text-xs flex items-center gap-1.5"
                  >
                    <ExternalLink className="h-3.5 w-3.5" /> View / Download
                  </a>
                )}
                <button
                  onClick={handleDeleteResume}
                  className="p-2 text-rose-400 hover:bg-rose-500/15 border border-transparent hover:border-rose-500/30 rounded-xl transition"
                  title="Delete Resume"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* Extracted Skills Preview */}
            {resumeData.skills.length > 0 && (
              <div className="border-t border-white/[0.06] pt-4 space-y-2">
                <h5 className="text-[11px] font-mono uppercase tracking-wider text-zinc-500">
                  AI Extracted Skills ({resumeData.skills.length})
                </h5>
                <div className="flex flex-wrap gap-1.5">
                  {resumeData.skills.map((skill) => (
                    <span
                      key={skill}
                      className="px-2.5 py-1 bg-white/[0.04] border border-white/[0.08] text-zinc-300 text-xs rounded-full font-medium"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="border-2 border-dashed border-white/[0.1] rounded-2xl p-8 text-center space-y-4 hover:border-[#8B5CF6]/40 bg-white/[0.02] transition-all">
            <div className="mx-auto w-12 h-12 rounded-2xl bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#C4B5FD] flex items-center justify-center">
              <UploadCloud className="h-6 w-6" />
            </div>
            <div>
              <p className="font-medium text-sm text-zinc-100">Upload your Technical Resume (PDF)</p>
              <p className="text-xs text-zinc-500 mt-1">Maximum file size: 10MB • Automatic skill &amp; experience extraction</p>
            </div>
            <div>
              <label className="primary-btn px-4 py-2.5 text-xs cursor-pointer inline-flex items-center gap-2">
                <UploadCloud className="h-4 w-4" />
                <span>{uploading ? 'Processing with AI...' : 'Select PDF File'}</span>
                <input
                  type="file"
                  accept="application/pdf"
                  className="hidden"
                  disabled={uploading}
                  onChange={handleResumeUpload}
                />
              </label>
            </div>
          </div>
        )}

        {uploadMessage && (
          <div className="flex items-center gap-2 rounded-2xl bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 p-3 text-[#C4B5FD] text-xs sm:text-sm">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-[#A78BFA]" /> {uploadMessage}
          </div>
        )}

        {uploadError && (
          <div className="flex items-center gap-2 rounded-2xl bg-rose-500/10 border border-rose-500/25 p-3 text-rose-300 text-xs sm:text-sm">
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" /> {uploadError}
          </div>
        )}
      </div>
    </div>
  );
}
