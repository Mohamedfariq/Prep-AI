import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

interface ThemeToggleProps {
  className?: string;
  showLabel?: boolean;
}

export function ThemeToggle({ className = '', showLabel = false }: ThemeToggleProps) {
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === 'dark';

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      className={`group relative flex items-center gap-2 rounded-xl border p-2.5 transition-all duration-300 active:scale-95 border-white/[0.08] bg-white/[0.03] text-amber-300 shadow-sm hover:border-[#8B5CF6]/30 hover:bg-white/[0.04] ${className}`}
    >
      <div className="relative flex h-5 w-5 items-center justify-center">
        {isDark ? (
          <Moon className="h-5 w-5 fill-amber-300 text-amber-300 transition-transform duration-500 ease-out group-hover:-rotate-12 group-hover:scale-110" />
        ) : (
          <Sun className="h-5 w-5 text-amber-300 transition-transform duration-500 ease-out group-hover:rotate-45 group-hover:scale-110" />
        )}
      </div>

      {showLabel && (
        <span className="text-xs font-semibold tracking-wide text-zinc-200">
          {isDark ? 'Dark Mode' : 'Sleek Dark'}
        </span>
      )}
    </button>
  );
}
