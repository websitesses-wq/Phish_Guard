/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      colors: {
        pg: {
          canvas: '#CACCDD',
          surface: '#FFFFFF',
          card: '#FDFDFD',
          subtle: '#F6F7F9',
          border: '#D9D9D9',
          divider: '#ECEEF2',
          text: '#17191D',
          body: '#252A31',
          muted: '#686B72',
          bar: '#D7D7D7',
          'bar-active': '#1E1E1E',
          low: '#2F895B',
          'low-bg': '#EAF5EE',
          medium: '#B87924',
          'medium-bg': '#FFF3DF',
          high: '#BD4A4A',
          'high-bg': '#F9EAEA',
          info: '#477BC6',
          'info-bg': '#EEF3FC',
        },
      },
      borderRadius: {
        panel: '18px',
        row: '6px',
      },
    },
  },
  plugins: [],
};
