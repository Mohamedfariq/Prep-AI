/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      colors: {
        background: '#0a0d14',
        surface: '#111520',
        'surface-container-lowest': '#0b0e15',
        'surface-container-low': '#101626',
        'surface-container': '#131826',
        'surface-container-high': '#161e31',
        'surface-container-highest': '#1e2638',
        'surface-variant': '#151c2e',
        ink: '#f8fafc',
        muted: '#94a3b8',
        brand: '#6366f1',
        brandDark: '#4f46e5',
        soft: '#151c2e',
        line: '#1e2638',
        darkBg: '#0a0d14',
        darkCard: '#111520',
        darkBorder: '#1e2638',
        darkMuted: '#94a3b8',
      },
      boxShadow: {
        card: '0 14px 35px rgba(0, 0, 0, 0.45)',
        subtle: '0 6px 20px rgba(0, 0, 0, 0.35)',
        glow: '0 0 25px rgba(99, 102, 241, 0.35)',
      },
    },
  },
  plugins: [],
};

