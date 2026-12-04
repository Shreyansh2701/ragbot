/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        rag: {
          primary: '#17171c',
          black: '#000000',
          ink: '#212121',
          'deep-green': '#003c33',
          'dark-navy': '#071829',
          canvas: '#ffffff',
          'soft-stone': '#eeece7',
          'pale-green': '#edfce9',
          'pale-blue': '#f1f5ff',
          hairline: '#d9d9dd',
          'border-light': '#e5e7eb',
          'card-border': '#f2f2f2',
          muted: '#93939f',
          slate: '#75758a',
          'body-muted': '#616161',
          'action-blue': '#1863dc',
          'focus-blue': '#4c6ee6',
          coral: '#ff7759',
          'coral-soft': '#ffad9b',
          'form-focus': '#9b60aa',
          error: '#b30000',
        },
      },
      fontFamily: {
        display: ['CohereText', 'Space Grotesk', 'Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        sans: ['Unica77 Cohere Web', 'Inter', 'Arial', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['CohereMono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
      borderRadius: {
        'rag-xs': '4px',
        'rag-sm': '8px',
        'rag-md': '16px',
        'rag-lg': '22px',
        'rag-xl': '30px',
        'rag-pill': '32px',
      },
    },
  },
  plugins: [],
}
