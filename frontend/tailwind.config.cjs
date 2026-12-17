/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        // SupportPilot dark emerald surfaces.
        ink: {
          50: '#FFFFFF',
          100: '#F4FAF8',
          200: '#E3EFEC',
          300: '#C8DAD5',
          400: '#A9C0BB',
          500: '#718B84',
          600: '#1E4A41',
          700: '#153B34',
          750: '#0E312B',
          800: '#0B2A25',
          850: '#041411',
          900: '#061C19',
          950: '#031513',
        },
        surface: {
          DEFAULT: '#09221F',
          raised: '#0B2925',
          sunken: '#041411',
          overlay: '#031513',
        },
        line: {
          DEFAULT: '#0E332D',
          strong: '#1A443C',
          soft: '#0A241F',
        },
        brand: {
          50: '#E6FFF8',
          100: '#B8FFEC',
          200: '#7DFFDC',
          300: '#2EF2C5',
          400: '#19DCC4',
          500: '#00D6A0',
          600: '#00B98A',
          700: '#007F70',
          800: '#005F54',
          900: '#003B34',
        },
        violet: {
          200: '#DCCBFF',
          300: '#C4A9FF',
          400: '#A56BFF',
          500: '#9065FF',
          600: '#7448E0',
        },
        cyan: {
          200: '#C3F4FB',
          300: '#7BE8F4',
          400: '#25C9E8',
          500: '#12AECB',
        },
        gold: {
          200: '#FFE9B8',
          300: '#FFD87A',
          400: '#FFBE32',
          500: '#E5A413',
        },
        pink: {
          200: '#FFC8DE',
          300: '#F89BC1',
          400: '#F04F9B',
          500: '#D63380',
        },
        success: '#00D99A',
        danger: '#FF5570',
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
        card: '0 18px 40px -28px rgba(0, 0, 0, 0.9)',
        glow: '0 0 42px -12px rgba(0, 214, 160, 0.45)',
        'glow-violet': '0 0 42px -12px rgba(144, 101, 255, 0.4)',
        inset: 'inset 0 1px 0 0 rgba(255, 255, 255, 0.03)',
      },
      backgroundImage: {
        'grid-fade':
          'linear-gradient(rgba(0, 214, 160, 0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(0, 214, 160, 0.06) 1px, transparent 1px)',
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
