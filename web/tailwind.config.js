/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#0b0e14",
          900: "#12171f",
          800: "#1a2130",
          700: "#243044",
          600: "#2f3d55",
        },
        mist: "#9aa7b8",
        accent: "#2a9d8f",
        warn: "#e9c46a",
      },
      fontFamily: {
        sans: ['"Vazirmatn"', '"IBM Plex Sans"', "system-ui", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "monospace"],
        display: ['"Syne"', '"Vazirmatn"', "sans-serif"],
      },
    },
  },
  plugins: [],
};
