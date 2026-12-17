import React from 'react';

/**
 * Decorative AI core artwork for the dashboard hero. Pure inline SVG so the
 * application never depends on an external image host.
 */
export const AiCoreIllustration: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg
    viewBox="0 0 440 320"
    role="presentation"
    aria-hidden="true"
    className={`h-auto w-full max-w-md ${className}`}
  >
    <defs>
      <radialGradient id="core-ambient" cx="0" cy="0" r="1" gradientTransform="translate(220 160) rotate(90) scale(150)">
        <stop stopColor="#00D6A0" stopOpacity="0.22" />
        <stop offset="0.55" stopColor="#007F70" stopOpacity="0.08" />
        <stop offset="1" stopColor="#031513" stopOpacity="0" />
      </radialGradient>
      <linearGradient id="core-face-top" x1="160" y1="100" x2="280" y2="160" gradientUnits="userSpaceOnUse">
        <stop stopColor="#2EF2C5" stopOpacity="0.85" />
        <stop offset="1" stopColor="#007F70" stopOpacity="0.35" />
      </linearGradient>
      <linearGradient id="core-face-left" x1="150" y1="150" x2="220" y2="240" gradientUnits="userSpaceOnUse">
        <stop stopColor="#00D6A0" stopOpacity="0.4" />
        <stop offset="1" stopColor="#003B34" stopOpacity="0.6" />
      </linearGradient>
      <linearGradient id="core-face-right" x1="290" y1="150" x2="220" y2="240" gradientUnits="userSpaceOnUse">
        <stop stopColor="#19DCC4" stopOpacity="0.28" />
        <stop offset="1" stopColor="#005F54" stopOpacity="0.45" />
      </linearGradient>
      <linearGradient id="core-inner" x1="190" y1="130" x2="250" y2="200" gradientUnits="userSpaceOnUse">
        <stop stopColor="#A56BFF" />
        <stop offset="1" stopColor="#25C9E8" />
      </linearGradient>
      <linearGradient id="core-ring" x1="80" y1="160" x2="360" y2="160" gradientUnits="userSpaceOnUse">
        <stop stopColor="#00D6A0" stopOpacity="0" />
        <stop offset="0.35" stopColor="#00D6A0" stopOpacity="0.65" />
        <stop offset="0.65" stopColor="#A56BFF" stopOpacity="0.5" />
        <stop offset="1" stopColor="#25C9E8" stopOpacity="0" />
      </linearGradient>
      <filter id="core-blur" x="-50%" y="-50%" width="200%" height="200%">
        <feGaussianBlur stdDeviation="10" />
      </filter>
      <filter id="core-soft-glow" x="-80%" y="-80%" width="260%" height="260%">
        <feGaussianBlur stdDeviation="3" />
      </filter>
      <linearGradient id="core-beam" x1="100" y1="80" x2="340" y2="240" gradientUnits="userSpaceOnUse">
        <stop stopColor="#00D6A0" stopOpacity="0" />
        <stop offset="0.5" stopColor="#19DCC4" stopOpacity="0.5" />
        <stop offset="1" stopColor="#A56BFF" stopOpacity="0" />
      </linearGradient>
      <radialGradient id="core-node" cx="0" cy="0" r="1" gradientTransform="translate(0 0) scale(10)">
        <stop stopColor="#2EF2C5" stopOpacity="0.9" />
        <stop offset="1" stopColor="#00D6A0" stopOpacity="0" />
      </radialGradient>
    </defs>

    <rect width="440" height="320" fill="url(#core-ambient)" />

    {/* Orbital rings */}
    <g className="animate-spin-slow motion-reduce:animate-none" style={{ transformOrigin: '220px 160px' }}>
      <ellipse cx="220" cy="160" rx="170" ry="58" stroke="url(#core-ring)" strokeWidth="1" />
      <ellipse
        cx="220"
        cy="160"
        rx="170"
        ry="58"
        stroke="url(#core-ring)"
        strokeWidth="1"
        transform="rotate(58 220 160)"
      />
      <ellipse
        cx="220"
        cy="160"
        rx="170"
        ry="58"
        stroke="url(#core-ring)"
        strokeWidth="0.8"
        transform="rotate(-58 220 160)"
      />
    </g>

    {/* Faint dotted sphere */}
    <circle cx="220" cy="160" r="112" stroke="#0E332D" strokeDasharray="2 7" />
    <circle cx="220" cy="160" r="86" stroke="#153B34" strokeDasharray="1 9" />

    {/* Layered hexagonal containment field */}
    <g fill="none" stroke="#0E332D">
      <path d="M220 52 322 108v116L220 280 118 224V108Z" strokeDasharray="3 8" />
      <path d="M220 70 306 118v92L220 258 134 210v-92Z" strokeOpacity="0.65" />
    </g>

    {/* Perspective floor grid */}
    <g stroke="#0E332D" strokeOpacity="0.55" fill="none">
      <ellipse cx="220" cy="272" rx="140" ry="24" />
      <ellipse cx="220" cy="272" rx="96" ry="16" strokeOpacity="0.6" />
      <path d="M220 258 118 296M220 258 170 300M220 258v44M220 258l50 42M220 258l102 38" />
    </g>

    {/* Data links from the core to the outer field */}
    <g stroke="url(#core-beam)" strokeWidth="1">
      <path d="M220 160 86 84M220 160 352 96M220 160 376 218M220 160 72 214M220 160 318 46" />
    </g>
    <g>
      <circle cx="86" cy="84" r="7" fill="url(#core-node)" opacity="0.8" />
      <circle cx="352" cy="96" r="6" fill="url(#core-node)" opacity="0.7" />
      <circle cx="376" cy="218" r="7" fill="url(#core-node)" opacity="0.65" />
      <circle cx="72" cy="214" r="5" fill="url(#core-node)" opacity="0.55" />
      <circle cx="318" cy="46" r="4" fill="url(#core-node)" opacity="0.5" />
    </g>

    {/* Grounding arc */}
    <ellipse cx="220" cy="258" rx="104" ry="18" fill="#00D6A0" opacity="0.08" filter="url(#core-blur)" />
    <circle cx="220" cy="160" r="46" fill="#00D6A0" opacity="0.10" filter="url(#core-soft-glow)" />

    {/* Isometric AI cube */}
    <g className="animate-float motion-reduce:animate-none">
      <path
        d="M220 88 286 126v72l-66 38-66-38v-72l66-38Z"
        fill="#041411"
        fillOpacity="0.55"
        stroke="#19DCC4"
        strokeOpacity="0.35"
      />
      <path d="M220 88 286 126l-66 38-66-38 66-38Z" fill="url(#core-face-top)" />
      <path d="M154 126v72l66 38v-72l-66-38Z" fill="url(#core-face-left)" />
      <path d="M286 126v72l-66 38v-72l66-38Z" fill="url(#core-face-right)" />
      <path d="M220 88v76M154 126l66 38 66-38" stroke="#2EF2C5" strokeOpacity="0.55" strokeWidth="1.2" />

      {/* Inner layered core */}
      <path d="M220 128 248 144v32l-28 16-28-16v-32l28-16Z" fill="url(#core-inner)" fillOpacity="0.18" stroke="url(#core-inner)" strokeWidth="1.2" />
      <path d="M220 142 236 151v18l-16 9-16-9v-18l16-9Z" fill="url(#core-inner)" fillOpacity="0.32" />
      <circle cx="220" cy="160" r="7" fill="url(#core-inner)" />
      <circle cx="220" cy="160" r="2.8" fill="#031513" />
      <circle
        cx="220"
        cy="160"
        r="24"
        fill="none"
        stroke="url(#core-inner)"
        strokeOpacity="0.6"
        strokeDasharray="2 5"
        className="animate-spin-slow motion-reduce:animate-none"
        style={{ transformOrigin: '220px 160px' }}
      />
      <path d="M176 170 220 195 264 170" stroke="#A56BFF" strokeOpacity="0.3" strokeDasharray="2 4" />
      <path d="M220 118v84" stroke="#2EF2C5" strokeOpacity="0.12" />

      {/* Edge nodes */}
      <circle cx="220" cy="88" r="3.4" fill="#2EF2C5" />
      <circle cx="286" cy="126" r="2.6" fill="#A56BFF" />
      <circle cx="154" cy="126" r="2.6" fill="#25C9E8" />
      <circle cx="286" cy="198" r="2.2" fill="#00D6A0" />
      <circle cx="154" cy="198" r="2.2" fill="#00D6A0" />
      <circle cx="220" cy="236" r="3" fill="#19DCC4" />
    </g>

    {/* Particles */}
    <g fill="#2EF2C5">
      <circle cx="86" cy="84" r="1.6" opacity="0.8" />
      <circle cx="352" cy="96" r="1.2" opacity="0.55" />
      <circle cx="376" cy="218" r="1.8" opacity="0.6" />
      <circle cx="72" cy="214" r="1.1" opacity="0.5" />
      <circle cx="318" cy="46" r="1" opacity="0.45" />
      <circle cx="132" cy="270" r="1.4" opacity="0.4" />
    </g>
    <g fill="#A56BFF">
      <circle cx="326" cy="166" r="1.4" opacity="0.75" />
      <circle cx="106" cy="150" r="1.1" opacity="0.5" />
      <circle cx="252" cy="60" r="1" opacity="0.5" />
    </g>
    <g fill="#25C9E8">
      <circle cx="160" cy="58" r="1.2" opacity="0.6" />
      <circle cx="360" cy="140" r="1" opacity="0.5" />
      <circle cx="92" cy="250" r="1.5" opacity="0.45" />
    </g>
  </svg>
);
