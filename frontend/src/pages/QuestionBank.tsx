import { ArrowLeft, ArrowRight, ExternalLink, Filter, Search, SlidersHorizontal } from 'lucide-react';
import { useEffect, useState } from 'react';
import { LoadingState } from '../components/State';
import { api } from '../services/api';
import type { Question } from '../types/api';

const ALPHABETS = ['ALL', '#', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'T', 'U', 'V', 'W', 'X', 'Y', 'Z'];

export function QuestionBank() {
  const [questions, setQuestions] = useState<Question[]>([]);
  const [search, setSearch] = useState('');
  const [difficulty, setDifficulty] = useState('');
  const [selectedLetter, setSelectedLetter] = useState('ALL');
  const [sortBy, setSortBy] = useState('title');
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(50);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  // Reset to page 1 whenever search, difficulty, letter or sortBy changes
  useEffect(() => {
    setPage(1);
  }, [search, difficulty, selectedLetter, sortBy]);

  useEffect(() => {
    setLoading(true);
    const handle = setTimeout(() => {
      api.get('/api/questions', {
        params: {
          search: search || undefined,
          difficulty: difficulty || undefined,
          letter: selectedLetter !== 'ALL' ? selectedLetter : undefined,
          sort_by: sortBy,
          page,
          limit,
        },
      })
        .then((response) => {
          setQuestions(response.data.items || []);
          setTotal(response.data.total || 0);
        })
        .catch((err) => console.error('Failed to load questions', err))
        .finally(() => setLoading(false));
    }, 200);

    return () => clearTimeout(handle);
  }, [search, difficulty, selectedLetter, sortBy, page, limit]);

  const totalPages = Math.ceil(total / limit) || 1;
  const startItem = total === 0 ? 0 : (page - 1) * limit + 1;
  const endItem = Math.min(page * limit, total);

  return (
    <div className="space-y-4 w-full min-w-0 pb-16">
      <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 relative overflow-hidden">
        <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none"></div>
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 relative z-10">
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono text-[11px] mb-3">
              <span className="w-1.5 h-1.5 rounded-full bg-[#8B5CF6]"></span>
              Comprehensive Question Index
            </div>
            <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">Question Bank</h1>
            <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light">
              Explore and practice across all <b className="text-zinc-200 font-medium">{total.toLocaleString()}</b> company-specific interview coding questions.
            </p>
          </div>
          <div className="flex items-center gap-2 self-start md:self-auto relative z-10">
            <span className="text-xs font-medium px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-[#C4B5FD] font-mono">
              {total.toLocaleString()} Problems Indexed
            </span>
          </div>
        </div>

        {/* Filter Controls Row */}
        <div className="mt-5 grid gap-3 md:grid-cols-[1fr_160px_180px_120px] relative z-10">
          <div className="input-shell py-2">
            <Search className="h-4 w-4 text-zinc-500 shrink-0" />
            <input
              className="bg-transparent border-none outline-none w-full text-xs sm:text-sm text-zinc-100 placeholder:text-zinc-500"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search questions by title or keyword..."
            />
          </div>

          <select
            className="px-3 py-2 rounded-xl bg-white/[0.03] border border-white/[0.08] text-xs sm:text-sm text-zinc-200 cursor-pointer focus:outline-none focus:border-[#8B5CF6] transition-all"
            value={difficulty}
            onChange={(e) => setDifficulty(e.target.value)}
          >
            <option value="" className="bg-[#0E1015] text-white">All Difficulties</option>
            <option value="Easy" className="bg-[#0E1015] text-white">Easy</option>
            <option value="Medium" className="bg-[#0E1015] text-white">Medium</option>
            <option value="Hard" className="bg-[#0E1015] text-white">Hard</option>
          </select>

          <select
            className="px-3 py-2 rounded-xl bg-white/[0.03] border border-white/[0.08] text-xs sm:text-sm text-zinc-200 cursor-pointer focus:outline-none focus:border-[#8B5CF6] transition-all"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
          >
            <option value="title" className="bg-[#0E1015] text-white">Alphabetical (A - Z)</option>
            <option value="frequency" className="bg-[#0E1015] text-white">Most Frequent in OAs</option>
            <option value="difficulty" className="bg-[#0E1015] text-white">By Difficulty</option>
          </select>

          <select
            className="px-3 py-2 rounded-xl bg-white/[0.03] border border-white/[0.08] text-xs sm:text-sm text-zinc-200 cursor-pointer focus:outline-none focus:border-[#8B5CF6] transition-all"
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
          >
            <option value={25} className="bg-[#0E1015] text-white">25 / page</option>
            <option value={50} className="bg-[#0E1015] text-white">50 / page</option>
            <option value={100} className="bg-[#0E1015] text-white">100 / page</option>
          </select>
        </div>

        {/* A-Z Alphabet Quick Bar */}
        <div className="mt-5 pt-4 border-t border-white/[0.06] relative z-10">
          <div className="text-[11px] font-medium text-zinc-500 mb-2.5 uppercase tracking-widest flex items-center gap-1.5 font-mono">
            <Filter className="h-3 w-3 text-[#A78BFA]" /> Jump to Letter:
          </div>
          <div className="flex flex-wrap gap-1">
            {ALPHABETS.map((letter) => (
              <button
                key={letter}
                onClick={() => setSelectedLetter(letter)}
                className={`px-2 py-0.5 text-xs rounded-lg font-medium transition-all ${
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

      {/* Questions Table */}
      {loading ? (
        <LoadingState label="Loading questions from PostgreSQL..." />
      ) : (
        <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] overflow-hidden">
          <div className="px-6 py-3.5 border-b border-white/[0.06] flex items-center justify-between text-xs text-zinc-500 bg-white/[0.02]">
            <span>
              Showing <b className="text-zinc-200">{startItem}</b> to <b className="text-zinc-200">{endItem}</b> of <b className="text-zinc-200">{total.toLocaleString()}</b> questions
            </span>
            <span>
              Page <b className="text-zinc-200">{page}</b> of <b className="text-zinc-200">{totalPages}</b>
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[850px] text-left">
              <thead className="bg-white/[0.02] text-[10px] font-mono uppercase tracking-widest text-zinc-500 border-b border-white/[0.06]">
                <tr>
                  <th className="p-3.5 w-12">#</th>
                  <th className="p-3.5">Question Title</th>
                  <th className="p-3.5">Topics</th>
                  <th className="p-3.5">Difficulty</th>
                  <th className="p-3.5">OA Frequency</th>
                  <th className="p-3.5">Companies</th>
                  <th className="p-3.5 text-center">Solve</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05] text-xs sm:text-sm">
                {questions.map((q, idx) => {
                  const diffColor =
                    q.difficulty === 'Easy'
                      ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                      : q.difficulty === 'Medium'
                      ? 'border-amber-500/25 bg-amber-500/10 text-amber-300'
                      : 'border-rose-500/25 bg-rose-500/10 text-rose-300';

                  return (
                    <tr className="hover:bg-white/[0.03] transition-colors" key={q.question_id || q.id}>
                      <td className="p-3.5 text-xs text-zinc-500 font-mono">
                        {startItem + idx}
                      </td>
                      <td className="p-3.5 font-medium text-zinc-100">
                        {q.title}
                      </td>
                      <td className="p-3.5 text-xs text-zinc-400 max-w-xs">
                        <div className="flex flex-wrap gap-1">
                          {q.topics?.slice(0, 3).map((t) => (
                            <span key={t} className="px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-zinc-300 text-[11px]">
                              {t}
                            </span>
                          ))}
                          {(q.topics?.length || 0) > 3 && (
                            <span className="text-zinc-500 text-[11px]">+{q.topics!.length - 3}</span>
                          )}
                        </div>
                      </td>
                      <td className="p-3.5">
                        <span className={`inline-block px-2.5 py-0.5 text-[11px] rounded-full border font-mono ${diffColor}`}>
                          {q.difficulty}
                        </span>
                      </td>
                      <td className="p-3.5 text-zinc-300 font-medium text-xs font-mono">
                        {q.frequency_percent ? `${Math.round(q.frequency_percent)}%` : '—'}
                      </td>
                      <td className="p-3.5 text-xs text-zinc-400">
                        <span className="capitalize">
                          {q.companies?.slice(0, 3).join(', ')}
                          {(q.companies?.length || 0) > 3 ? ` +${q.companies!.length - 3}` : ''}
                        </span>
                      </td>
                      <td className="p-3.5 text-center">
                        {q.leetcode_url ? (
                          <a
                            href={q.leetcode_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex p-1.5 text-[#C4B5FD] hover:text-white hover:bg-white/[0.08] rounded-lg transition"
                            title="Open problem on LeetCode"
                          >
                            <ExternalLink className="h-4 w-4" />
                          </a>
                        ) : (
                          <span className="text-zinc-600">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {!questions.length && (
            <div className="py-12 text-center text-zinc-500 space-y-1.5">
              <p className="font-medium text-sm text-zinc-100">No questions match your filter.</p>
              <p className="text-xs">Try selecting a different letter or clearing your search query.</p>
            </div>
          )}

          {/* Pagination Footer */}
          <div className="p-4 border-t border-white/[0.06] bg-white/[0.02] flex flex-col sm:flex-row items-center justify-between gap-3">
            <div className="text-xs text-zinc-500">
              Showing <b className="text-zinc-200">{startItem}</b> to <b className="text-zinc-200">{endItem}</b> of <b className="text-zinc-200">{total.toLocaleString()}</b>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="secondary-btn text-xs py-1.5 px-3 flex items-center gap-1 disabled:opacity-30 disabled:pointer-events-none"
              >
                <ArrowLeft className="h-3 w-3" /> Previous
              </button>

              <div className="flex items-center gap-1 text-xs">
                {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                  let pageNum = page;
                  if (page <= 3) {
                    pageNum = i + 1;
                  } else if (page >= totalPages - 2) {
                    pageNum = totalPages - 4 + i;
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
                className="secondary-btn text-xs py-1.5 px-3 flex items-center gap-1 disabled:opacity-30 disabled:pointer-events-none"
              >
                Next <ArrowRight className="h-3 w-3" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
