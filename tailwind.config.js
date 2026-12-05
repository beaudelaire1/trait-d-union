/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './templates/**/*.html',
    './apps/**/templates/**/*.html',
    './static/**/*.js',
    // Form widgets carry their classes in Python (attrs={'class': ...}).
    './apps/**/forms.py',
    './apps/**/widgets.py',
    './apps/**/templatetags/*.py',
    './core/**/forms.py',
  ],
  darkMode: 'class',
  theme: {
    extend: {
      // Steps used by the templates (/3, /8, /12) that the default scale lacks:
      // without them those colour modifiers silently generate no CSS.
      opacity: {
        '3': '0.03',
        '8': '0.08',
        '12': '0.12',
      },
      colors: {
        'tus-black': 'rgb(var(--tus-black-rgb) / <alpha-value>)',
        'tus-white': 'rgb(var(--tus-white-rgb) / <alpha-value>)',
        'tus-blue': '#0B2DFF',
        'tus-blue-a11y': '#6B8AFF', /* WCAG AA sur fond noir (> 4.5:1) */
        'tus-green': '#22C55E',
        'tus-green-light': '#4ADE80',
        'surface-dark': 'rgb(var(--surface-dark-rgb) / <alpha-value>)',
        'stroke-dark': 'rgb(var(--stroke-dark-rgb) / <alpha-value>)',
      },
      fontFamily: {
        'display': ['Plus Jakarta Sans', 'system-ui', 'sans-serif'],
        'body': ['DM Sans', 'system-ui', 'sans-serif'],
        'mono': ['JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      transitionDuration: {
        'micro': '150ms',
        'reveal': '800ms',
        'modal': '220ms',
      },
      transitionTimingFunction: {
        'standard': 'cubic-bezier(0.4, 0, 0.2, 1)',
        'enter': 'cubic-bezier(0.16, 1, 0.3, 1)',
      },
      animation: {
        'fade-in': 'fadeIn 0.7s cubic-bezier(0.16,1,0.3,1) forwards',
        'slide-up': 'slideUp 0.8s cubic-bezier(0.16,1,0.3,1) forwards',
        'slide-in-right': 'slideInRight 0.7s cubic-bezier(0.16,1,0.3,1) forwards',
        'pulse-glow': 'pulseGlow 2s ease-in-out infinite',
        'marquee': 'marquee 20s linear infinite',
        'gradient-shift': 'gradientShift 3s ease-in-out infinite',
        'text-scroll': 'textScroll 18s linear infinite',
        'tv-ticker': 'tvTicker 12s linear infinite',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0', filter: 'blur(8px)' },
          '100%': { opacity: '1', filter: 'blur(0)' },
        },
        slideUp: {
          '0%': { opacity: '0', transform: 'translateY(40px)', filter: 'blur(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)', filter: 'blur(0)' },
        },
        slideInRight: {
          '0%': { opacity: '0', transform: 'translateX(-30px)', filter: 'blur(6px)' },
          '100%': { opacity: '1', transform: 'translateX(0)', filter: 'blur(0)' },
        },
        pulseGlow: {
          '0%, 100%': { boxShadow: '0 0 20px rgba(11,45,255,0.3)' },
          '50%': { boxShadow: '0 0 40px rgba(11,45,255,0.6)' },
        },
        marquee: {
          '0%': { transform: 'translateX(0%)' },
          '100%': { transform: 'translateX(-50%)' },
        },
        gradientShift: {
          '0%, 100%': { backgroundPosition: '0% 50%' },
          '50%': { backgroundPosition: '100% 50%' },
        },
        textScroll: {
          '0%': { transform: 'translateX(100%)' },
          '100%': { transform: 'translateX(-100%)' },
        },
        tvTicker: {
          '0%': { transform: 'translateX(0)' },
          '100%': { transform: 'translateX(-50%)' },
        },
      },
    },
  },
  plugins: [],
}
