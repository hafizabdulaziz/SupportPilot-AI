import React from 'react';

interface AppShellProps {
  sidebar: React.ReactNode;
  topbar: React.ReactNode;
  children: React.ReactNode;
  /** Views that manage their own scrolling (chat) pass overflow-hidden. */
  mainClassName?: string;
}

export const AppShell: React.FC<AppShellProps> = ({
  sidebar,
  topbar,
  children,
  mainClassName = 'overflow-y-auto',
}) => (
  <div className="flex h-dvh w-full max-w-full overflow-hidden bg-ink-950 text-ink-100">
    <a
      href="#main-content"
      className="sr-only z-[80] rounded-xl bg-brand-500 px-3 py-2 text-xs font-semibold text-onbrand focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
    >
      Skip to main content
    </a>
    {sidebar}
    <div className="flex min-w-0 flex-1 flex-col">
      {topbar}
      <main
        id="main-content"
        tabIndex={-1}
        className={`min-h-0 flex-1 sp-bg-ambient ${mainClassName}`}
      >
        {children}
      </main>
    </div>
  </div>
);
