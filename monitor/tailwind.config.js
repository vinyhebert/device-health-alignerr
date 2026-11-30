module.exports = {
  content: ['./app/static/**/*.{html,js}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'Segoe UI', 'sans-serif'],
      },
      colors: {
        brand: {
          50:  '#fff1f6',
          100: '#ffe3ee',
          500: '#ff4f88',
          600: '#d92f72',
          700: '#a91f59',
        },
        navy: {
          700: '#123f8c',
          800: '#0f2e67',
          900: '#0a1f47',
        },
      },
      boxShadow: {
        card: '0 1px 2px rgba(15, 46, 103, 0.04), 0 8px 24px rgba(15, 46, 103, 0.06)',
      },
    },
  },
  plugins: [],
};

