import React from 'react';

interface LogoProps {
  size?: number;
  showText?: boolean;
  subtitle?: boolean;
  className?: string;
}

/** SupportPilot geometric AI mark. Pure SVG: no external assets. */
export const LogoMark: React.FC<{ size?: number; className?: string }> = ({
  size = 40,
  className,
}) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 48 48"
    fill="none"
    role="img"
    aria-label="SupportPilot"
    className={className}
  >
    <defs>
      <linearGradient id="sp-logo-a" x1="10" y1="8" x2="40" y2="40" gradientUnits="userSpaceOnUse">
        <stop stopColor="#2EF2C5" />
        <stop offset="0.55" stopColor="#00D6A0" />
        <stop offset="1" stopColor="#007F70" />
      </linearGradient>
      <linearGradient id="sp-logo-b" x1="24" y1="10" x2="24" y2="38" gradientUnits="userSpaceOnUse">
        <stop stopColor="#A56BFF" />
        <stop offset="1" stopColor="#25C9E8" />
      </linearGradient>
      <radialGradient id="sp-logo-glow" cx="0" cy="0" r="1" gradientTransform="translate(24 24) rotate(90) scale(22)">
        <stop stopColor="#00D6A0" stopOpacity="0.22" />
        <stop offset="1" stopColor="#00D6A0" stopOpacity="0" />
      </radialGradient>
    </defs>
    <rect x="1.5" y="1.5" width="45" height="45" rx="14" fill="#041411" />
    <rect x="1.5" y="1.5" width="45" height="45" rx="14" stroke="#0E332D" />
    <rect x="5" y="5" width="38" height="38" rx="11" fill="url(#sp-logo-glow)" />
    <circle cx="24" cy="24" r="18" stroke="#0E332D" strokeDasharray="2 5" />
    <path
      d="M24 9.5 37 17v14L24 38.5 11 31V17L24 9.5Z"
      fill="#061C19"
      stroke="url(#sp-logo-a)"
      strokeWidth="1.6"
    />
    <path d="M24 9.5V24M24 24l13-7M24 24 11 17" stroke="url(#sp-logo-a)" strokeWidth="1.3" />
    <path
      d="M24 14.5 32 19v9l-8 4.5-8-4.5v-9l8-4.5Z"
      fill="url(#sp-logo-b)"
      fillOpacity="0.16"
      stroke="url(#sp-logo-b)"
      strokeWidth="1.2"
    />
    <circle cx="24" cy="23.5" r="3.4" fill="url(#sp-logo-a)" />
    <circle cx="24" cy="23.5" r="1.3" fill="#031513" />
    <circle cx="35.5" cy="13.5" r="1.6" fill="#A56BFF" />
    <circle cx="12.5" cy="34" r="1.2" fill="#19DCC4" />
  </svg>
);

export const SupportPilotLogo: React.FC<LogoProps> = ({
  size = 40,
  showText = true,
  subtitle = true,
  className = '',
}) => (
  <div className={`flex min-w-0 items-center gap-3 ${className}`}>
    <LogoMark size={size} className="shrink-0" />
    {showText && (
      <div className="min-w-0">
        <div className="truncate text-[15px] font-semibold tracking-tight text-ink-100">
          Support<span className="text-brand-400">Pilot</span>
        </div>
        {subtitle && (
          <div className="truncate text-[10px] font-medium uppercase tracking-[0.16em] text-ink-500">
            AI Support Operations
          </div>
        )}
      </div>
    )}
  </div>
);
