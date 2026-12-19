import { ArrowLeft, ArrowRight, ArrowUpRight, Building2, CheckCircle2, Filter, Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { LoadingState } from '../components/State';
import { api } from '../services/api';
import type { Company } from '../types/api';

const ALPHABETS = ['ALL', '#', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'T', 'U', 'V', 'W', 'X', 'Y', 'Z'];

export function Companies() {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [target, setTarget] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [selectedLetter, setSelectedLetter] = useState('ALL');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const pageSize = 36;

  // Reset page when search or letter changes
  useEffect(() => {
    setPage(1);
  }, [search, selectedLetter]);

  useEffect(() => {
    setLoading(true);
    const handle = setTimeout(() => {
      api.get('/api/companies', {
        params: {
          search: search || undefined,
          letter: selectedLetter !== 'ALL' ? selectedLetter : undefined,
          limit: 1000,
        },
      })
        .then((response) => {
          setCompanies(response.data.companies || []);
          setTarget(response.data.target_company);
        })
        .catch((err) => console.error('Failed to load companies', err))
        .finally(() => setLoading(false));
    }, 200);

    return () => clearTimeout(handle);
  }, [search, selectedLetter]);

  async function selectTarget(companyId: string, companyName: string) {
    try {
      await api.post('/api/candidate/target-company', {
        company_id: companyId,
        company_name: companyName,
        is_primary: true,
      });
      setTarget(companyId);
    } catch (err) {
      console.error('Failed to set target company', err);
    }
  }

  const totalPages = Math.ceil(companies.length / pageSize) || 1;
  const paginatedCompanies = companies.slice((page - 1) * pageSize, page * pageSize);
    const startItem = companies.length === 0 ? 0 : (page - 1) * pageSize + 1;
  const endItem = Math.min(page * pageSize, companies.length);

  return (
    <div className="w-full space-y-5 pb-16">
      <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">Company Intelligence &amp; OA Profiles</h1>
            <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light">
              Explore hiring patterns, assessment frequency, and interview question banks across all <b className="text-zinc-200 font-medium">{companies.length}</b> recruiters.
            </p>
          </div>
          <div className="flex items-center gap-2 self-start md:self-auto">
            <span className="text-xs font-medium px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono">
              {companies.length} Companies Indexed
            </span>
          </div>
        </div>

        {/* Search Bar */}
        <div className="mt-5 input-shell max-w-xl">
          <Search className="h-4 w-4 text-zinc-500" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search companies by name (e.g. Google, Amazon, Microsoft, Uber)..."
          />
        </div>

        {/* A-Z Alphabet Quick Bar */}
        <div className="mt-5 pt-4 border-t border-white/[0.06]">
          <div className="text-[11px] font-medium text-zinc-500 mb-2.5 uppercase tracking-widest flex items-center gap-1.5 font-mono">
            <Filter className="h-3 w-3 text-[#A78BFA]" /> Filter by Letter (A - Z):
          </div>
          <div className="flex flex-wrap gap-1.5">
            {ALPHABETS.map((letter) => (
              <button
                key={letter}
                onClick={() => setSelectedLetter(letter)}
                className={`px-2.5 py-1 text-xs rounded-lg font-medium transition-all duration-150 ${
                  selectedLetter === letter
                    ? 'bg-zinc-100 text-[#08090C]'
                    : 'bg-white/[0.03] border border-white/[0.08] text-zinc-300 hover:bg-white/[0.06]'
                }`}
              >
                {letter}
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Companies Results */}
      {loading ? (
        <LoadingState label="Loading all companies from PostgreSQL..." />
      ) : (
        <div className="space-y-4">
          <div className="flex items-center justify-between text-xs text-zinc-500 px-1">
            <span>
              Showing <b className="text-zinc-200">{startItem}</b> to <b className="text-zinc-200">{endItem}</b> of <b className="text-zinc-200">{companies.length}</b> companies
            </span>
            <span>
              Page <b className="text-zinc-200">{page}</b> of <b className="text-zinc-200">{totalPages}</b>
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 w-full">
            {paginatedCompanies.map((company) => {
              const isTarget = target === company.company_id;
              return (
                <article
                  key={company.company_id}
                  className={`p-5 rounded-3xl flex flex-col justify-between transition-all duration-150 border bg-white/[0.02] backdrop-blur-xl hover:bg-white/[0.04] hover:border-white/[0.12] ${
                    isTarget ? 'border-[#8B5CF6]/60 ring-1 ring-[#8B5CF6]/30' : 'border-white/[0.06]'
                  }`}
                >
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between gap-2.5">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="grid h-10 w-10 place-items-center rounded-xl bg-white/[0.05] border border-white/[0.08] font-medium text-[#C4B5FD] text-xs shrink-0 font-mono">
                          {company.logo || company.name.slice(0, 2).toUpperCase()}
                        </div>
                        <div className="min-w-0">
                          <h2 className="text-sm font-medium text-zinc-100 truncate font-display" title={company.name}>
                            {company.name}
                          </h2>
                          <span className="text-[11px] text-zinc-500 font-mono">
                            {company.total_questions ? `${company.total_questions} OA Questions` : 'Curated Bank'}
                          </span>
                        </div>
                      </div>
                      {isTarget && (
                        <span className="shrink-0 p-1 bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 rounded-full" title="Current Primary Target">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        </span>
                      )}
                    </div>

                    <div className="space-y-1">
                      <span className="text-[11px] font-medium text-[#C4B5FD] truncate block" title={company.role}>
                        Role: {company.role || 'Software Development Engineer'}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono">
                        {company.total_rounds || 4} Evaluation Rounds
                      </span>
                    </div>

                    <p className="line-clamp-2 text-xs text-zinc-500 leading-relaxed">
                      {company.description || `Company-specific OA and interview preparation profile for ${company.name}.`}
                    </p>
                  </div>

                  <div className="mt-4 pt-3 border-t border-white/[0.06] flex flex-wrap items-center gap-2">
                    <button
                      className={`text-xs flex-1 py-1.5 px-2 rounded-xl font-medium transition-all ${
                        isTarget
                          ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                          : 'bg-white/[0.04] hover:bg-white/[0.08] text-zinc-200 border border-white/[0.08]'
                      }`}
                      onClick={() => selectTarget(company.company_id, company.name)}
                    >
                      {isTarget ? 'Targeted' : 'Set Target'}
                    </button>
                    <Link
                      className="primary-btn text-xs py-1.5 px-3 flex items-center gap-1 shrink-0"
                      to={`/companies/${company.company_id}`}
                    >
                      Process &amp; Rounds <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>
                </article>
              );
            })}
          </div>

          {!companies.length && (
            <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] p-8 text-center text-zinc-400 space-y-1.5">
              <p className="font-medium text-sm text-zinc-100">No companies found.</p>
              <p className="text-xs">Try selecting a different letter filter or clearing your search term.</p>
            </div>
          )}

          {/* Pagination Controls */}
          {totalPages > 1 && (
            <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-4 flex flex-col sm:flex-row items-center justify-between gap-3">
              <div className="text-xs text-zinc-500">
                Showing <b className="text-zinc-200">{startItem}</b> to <b className="text-zinc-200">{endItem}</b> of <b className="text-zinc-200">{companies.length}</b> recruiters
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="secondary-btn text-xs py-1 px-2.5 flex items-center gap-1 disabled:opacity-40"
                >
                  <ArrowLeft className="h-3 w-3" /> Previous
                </button>

                <div className="flex items-center gap-1 text-xs">
                  {Array.from({ length: Math.min(6, totalPages) }, (_, i) => {
                    let pageNum = page;
                    if (page <= 3) {
                      pageNum = i + 1;
                    } else if (page >= totalPages - 3) {
                      pageNum = totalPages - 5 + i;
                    } else {
                      pageNum = page - 2 + i;
                    }
                    if (pageNum < 1 || pageNum > totalPages) return null;

                    return (
                      <button
                        key={pageNum}
                        onClick={() => setPage(pageNum)}
                        className={`w-7 h-7 rounded-lg font-medium font-mono transition-all ${
                          page === pageNum
                            ? 'bg-zinc-100 text-[#08090C]'
                            : 'bg-white/[0.04] border border-white/[0.08] text-zinc-300 hover:bg-white/[0.08]'
                        }`}
                      >
                        {pageNum}
                      </button>
                    );
                  })}
                </div>

                <button
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="secondary-btn text-xs py-1 px-2.5 flex items-center gap-1 disabled:opacity-40"
                >
                  Next <ArrowRight className="h-3 w-3" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
