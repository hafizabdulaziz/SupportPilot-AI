/** @type {import('tailwindcss').Config} */
const token = (name) => `rgb(var(--sp-${name}) / <alpha-value>)`;

module.exports = {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        // Semantic SupportPilot tokens. Values are supplied by CSS variables in
        // index.css so every component follows the active dark/light theme.
        ink: {
          50: token('ink-50'),
          100: token('ink-100'),
          200: token('ink-200'),
          300: token('ink-300'),
          400: token('ink-400'),
          500: token('ink-500'),
          600: token('ink-600'),
          700: token('ink-700'),
          750: token('ink-750'),
          800: token('ink-800'),
          850: token('ink-850'),
          900: token('ink-900'),
          950: token('ink-950'),
        },
        surface: {
          DEFAULT: token('surface'),
          raised: token('surface-raised'),
          sunken: token('surface-sunken'),
          overlay: token('surface-overlay'),
        },
        line: {
          DEFAULT: token('line'),
          strong: token('line-strong'),
          soft: token('line-soft'),
        },
        brand: {
          50: token('brand-50'),
          100: token('brand-100'),
          200: token('brand-200'),
          300: token('brand-300'),
          400: token('brand-400'),
          500: token('brand-500'),
          600: token('brand-600'),
          700: token('brand-700'),
          800: token('brand-800'),
          900: token('brand-900'),
        },
        violet: {
          200: token('violet-200'),
          300: token('violet-300'),
          400: token('violet-400'),
          500: token('violet-500'),
          600: token('violet-600'),
        },
        cyan: {
          200: token('cyan-200'),
          300: token('cyan-300'),
          400: token('cyan-400'),
          500: token('cyan-500'),
        },
        gold: {
          200: token('gold-200'),
          300: token('gold-300'),
          400: token('gold-400'),
          500: token('gold-500'),
        },
        pink: {
          200: token('pink-200'),
          300: token('pink-300'),
          400: token('pink-400'),
          500: token('pink-500'),
        },
        success: token('success'),
        danger: token('danger'),
        // Text/icons placed on a bright brand fill must stay dark in both themes.
        onbrand: token('on-brand'),
        // Modal/drawer scrim stays dark in both themes.
        scrim: token('scrim'),
        // Status accents used with standard Tailwind class names are themed too.
        rose: {
          100: token('rose-100'),
          200: token('rose-200'),
          300: token('rose-300'),
          400: token('rose-400'),
          500: token('rose-500'),
          600: token('rose-600'),
        },
        emerald: {
          100: token('emerald-100'),
          200: token('emerald-200'),
          300: token('emerald-300'),
          400: token('emerald-400'),
          500: token('emerald-500'),
          600: token('emerald-600'),
        },
        amber: {
          100: token('amber-100'),
          200: token('amber-200'),
          300: token('amber-300'),
          400: token('amber-400'),
          500: token('amber-500'),
        },
        sky: {
          200: token('sky-200'),
          500: token('sky-500'),
        },
      },
      fontFamily: {
        sans: [
          'Inter',
          'Manrope',
          'Segoe UI Variable Text',
          'Segoe UI',
          'system-ui',
          'sans-serif',
        ],
        mono: ['Cascadia Code', 'JetBrains Mono', 'Consolas', 'monospace'],
      },
      boxShadow: {
        card: 'var(--sp-shadow-card)',
        glow: 'var(--sp-shadow-glow)',
        'glow-violet': 'var(--sp-shadow-glow-violet)',
        inset: 'var(--sp-shadow-inset)',
      },
      backgroundImage: {
        'grid-fade':
          'linear-gradient(rgb(var(--sp-brand-500) / 0.06) 1px, transparent 1px), linear-gradient(90deg, rgb(var(--sp-brand-500) / 0.06) 1px, transparent 1px)',
      },
      backgroundSize: {
        grid: '32px 32px',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(6px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        float: {
          '0%, 100%': { transform: 'translateY(0)' },
          '50%': { transform: 'translateY(-8px)' },
        },
        'spin-slow': {
          from: { transform: 'rotate(0deg)' },
          to: { transform: 'rotate(360deg)' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
        'pulse-soft': {
          '0%, 100%': { opacity: '0.55' },
          '50%': { opacity: '1' },
        },
      },
      animation: {
        'fade-in': 'fade-in 240ms ease-out both',
        float: 'float 7s ease-in-out infinite',
        'spin-slow': 'spin-slow 28s linear infinite',
        shimmer: 'shimmer 2s infinite',
        'pulse-soft': 'pulse-soft 4s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};
