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
  <div className="flex h-screen w-screen overflow-hidden bg-ink-950 text-ink-100">
    {sidebar}
    <div className="flex min-w-0 flex-1 flex-col">
      {topbar}
      <main className={`min-h-0 flex-1 sp-bg-ambient ${mainClassName}`}>{children}</main>
    </div>
  </div>
);
