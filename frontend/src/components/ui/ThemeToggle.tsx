import React from 'react';
import { Moon, Sun } from 'lucide-react';
import { useTheme, type Theme } from '../../theme/ThemeProvider.tsx';

export const ThemeQuickToggle: React.FC<{ className?: string }> = ({ className = '' }) => {
  const { theme, toggleTheme } = useTheme();
  const nextLabel = theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme';
  return (
    <button
      type="button"
      onClick={toggleTheme}
      className={`inline-flex h-10 w-10 items-center justify-center rounded-xl text-ink-400 transition-colors hover:bg-ink-800 hover:text-ink-100 ${className}`}
      aria-label={nextLabel}
      title={nextLabel}
    >
      {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  );
};

const OPTIONS: { value: Theme; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'light', label: 'Light', icon: Sun },
];

export const ThemeSegmentedControl: React.FC = () => {
  const { theme, setTheme } = useTheme();
  return (
    <div
      role="group"
      aria-label="Theme"
      className="inline-flex shrink-0 items-center gap-0.5 rounded-xl border border-ink-700 bg-ink-950/70 p-0.5"
    >
      {OPTIONS.map((option) => {
        const Icon = option.icon;
        const active = theme === option.value;
        return (
          <button
            key={option.value}
            type="button"
            onClick={() => setTheme(option.value)}
            aria-pressed={active}
            className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2.5 text-[11px] font-medium transition-colors ${
              active
                ? 'bg-brand-500/15 text-brand-200'
                : 'text-ink-400 hover:bg-ink-800/60 hover:text-ink-100'
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {option.label}
          </button>
        );
      })}
    </div>
  );
};
