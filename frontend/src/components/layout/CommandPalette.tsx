import React, { useEffect, useMemo, useRef, useState } from 'react';
import { CornerDownLeft, Search } from 'lucide-react';

export interface CommandItem {
  id: string;
  label: string;
  group: string;
  hint?: string;
  icon?: React.ComponentType<{ className?: string }>;
  onSelect: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  items: CommandItem[];
  onClose: () => void;
  placeholder?: string;
}

/** Keyboard-first command palette used by the global header search. */
export const CommandPalette: React.FC<CommandPaletteProps> = ({
  open,
  items,
  onClose,
  placeholder = 'Search pages, agents and actions…',
}) => {
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActiveIndex(0);
      // Focus after the dialog is painted.
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const filtered = useMemo(() => {
    const value = query.trim().toLowerCase();
    if (!value) return items;
    return items.filter((item) =>
      `${item.label} ${item.group} ${item.hint ?? ''}`.toLowerCase().includes(value),
    );
  }, [items, query]);

  useEffect(() => {
    setActiveIndex((current) => Math.min(current, Math.max(0, filtered.length - 1)));
  }, [filtered.length]);

  useEffect(() => {
    if (!open) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      } else if (event.key === 'ArrowDown') {
        event.preventDefault();
        setActiveIndex((index) =>
          filtered.length === 0 ? 0 : (index + 1) % filtered.length,
        );
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        setActiveIndex((index) =>
          filtered.length === 0 ? 0 : (index - 1 + filtered.length) % filtered.length,
        );
      } else if (event.key === 'Enter') {
        const item = filtered[activeIndex];
        if (item) {
          event.preventDefault();
          item.onSelect();
          onClose();
        }
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [activeIndex, filtered, onClose, open]);

  useEffect(() => {
    const active = listRef.current?.querySelector('[data-active="true"]');
    active?.scrollIntoView({ block: 'nearest' });
  }, [activeIndex]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center bg-ink-950/70 px-4 pt-[12vh] backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Global search"
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-ink-700 bg-surface shadow-2xl shadow-black/60 animate-fade-in"
      >
        <div className="flex items-center gap-2 border-b border-ink-800 px-3">
          <Search className="h-4 w-4 shrink-0 text-ink-500" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={placeholder}
            aria-label="Search"
            className="min-w-0 flex-1 bg-transparent py-3 text-sm text-ink-100 outline-none placeholder:text-ink-500"
          />
          <span className="sp-kbd">esc</span>
        </div>

        <ul ref={listRef} role="listbox" aria-label="Search results" className="max-h-[52vh] overflow-y-auto p-1.5 sp-scroll">
          {filtered.length === 0 ? (
            <li className="px-3 py-8 text-center text-xs text-ink-500">
              No matching pages or actions.
            </li>
          ) : (
            filtered.map((item, index) => {
              const Icon = item.icon;
              const active = index === activeIndex;
              const showGroup = index === 0 || filtered[index - 1].group !== item.group;
              return (
                <React.Fragment key={item.id}>
                  {showGroup && (
                    <li className="px-2.5 pb-1 pt-2 text-[9px] font-semibold uppercase tracking-[0.16em] text-ink-500" aria-hidden="true">
                      {item.group}
                    </li>
                  )}
                  <li
                    role="option"
                    aria-selected={active}
                    data-active={active}
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => {
                      item.onSelect();
                      onClose();
                    }}
                    className={`flex cursor-pointer items-center gap-2.5 rounded-xl px-2.5 py-2 text-xs ${
                      active
                        ? 'bg-brand-500/12 text-ink-100'
                        : 'text-ink-300 hover:bg-ink-800/60'
                    }`}
                  >
                    <span
                      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border ${
                        active
                          ? 'border-brand-500/30 bg-brand-500/10 text-brand-300'
                          : 'border-ink-800 bg-ink-900 text-ink-500'
                      }`}
                    >
                      {Icon ? <Icon className="h-3.5 w-3.5" /> : <Search className="h-3.5 w-3.5" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{item.label}</span>
                      {item.hint && (
                        <span className="block truncate text-[10px] text-ink-500">
                          {item.hint}
                        </span>
                      )}
                    </span>
                    {active && <CornerDownLeft className="h-3 w-3 shrink-0 text-ink-500" />}
                  </li>
                </React.Fragment>
              );
            })
          )}
        </ul>

        <div className="flex items-center gap-3 border-t border-ink-800 px-3 py-2 text-[10px] text-ink-500">
          <span className="inline-flex items-center gap-1">
            <span className="sp-kbd">↑</span>
            <span className="sp-kbd">↓</span> navigate
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="sp-kbd">↵</span> open
          </span>
          <span className="ml-auto">Scoped to your current company session</span>
        </div>
      </div>
    </div>
  );
};
