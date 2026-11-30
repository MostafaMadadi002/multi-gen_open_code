/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Vazirmatn", "IBM Plex Sans", "system-ui", "sans-serif"],
        mono: ["IBM Plex Mono", "ui-monospace", "monospace"],
      },
      colors: {
        ink: {
          950: "#0b0f14",
          900: "#10161d",
          800: "#162029",
          700: "#1e2a36",
          600: "#2a3a48",
        },
        mist: "#9fb3c3",
        accent: "#3dba9a",
        warn: "#d4a017",
        danger: "#e35d6a",
      },
    },
  },
  plugins: [],
};
