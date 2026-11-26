/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Cores de proveniência: nunca reutilizar uma para a outra
        autora: { DEFAULT: "#1d4ed8", soft: "#dbeafe" },
        ia: { DEFAULT: "#7e22ce", soft: "#f3e8ff" },
      },
    },
  },
  plugins: [],
};
