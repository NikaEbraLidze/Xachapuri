/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // The provided blue grid — all UI blues come from here.
        // 50  = cream background
        // 100 = very light periwinkle (subtle surfaces, borders)
        // 200 = soft blue (borders, dividers)
        // 300 = medium periwinkle (secondary text, icons)
        // 400 = vibrant blue (accent text, hovers)
        // 500 = deep royal (primary text, primary buttons)
        // 600 = darker hover for 500
        // 700 = darkest for pressed / headings
        tbc: {
          50: "#FCFBF9",
          100: "#D7DCEA",
          200: "#A1B3D7",
          300: "#6581BF",
          400: "#2F57AB",
          500: "#0B389D",
          600: "#092E82",
          700: "#07235F",
        },
        // Preserved cream as a semantic alias for the page bg.
        cream: "#FCFBF9",
        // Reserved strictly for Solana-specific states (devnet route).
        solana: {
          purple: "#9945FF",
          "purple-50": "#F6F0FF",
          "purple-100": "#EADFFF",
          "purple-200": "#D4BDFF",
          "purple-300": "#B587FF",
          "purple-400": "#A266FF",
          "purple-500": "#9945FF",
          "purple-600": "#7A2DE0",
          "purple-700": "#5E22B0",
          "purple-800": "#471888",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "sans-serif",
        ],
        mono: [
          "ui-monospace",
          "SFMono-Regular",
          "JetBrains Mono",
          "Menlo",
          "monospace",
        ],
      },
      boxShadow: {
        card: "0 2px 4px rgba(11,56,157,0.04), 0 10px 30px -12px rgba(11,56,157,0.12)",
        "card-hover":
          "0 4px 8px rgba(11,56,157,0.06), 0 20px 40px -12px rgba(11,56,157,0.18)",
        "glow-tbc":
          "0 0 0 2px rgba(47,87,171,0.35), 0 10px 30px -8px rgba(11,56,157,0.25)",
        hero: "0 20px 60px -20px rgba(11,56,157,0.55)",
      },
      backgroundImage: {
        "hero-blue":
          "linear-gradient(135deg, #0B389D 0%, #2F57AB 55%, #6581BF 115%)",
        "page-bg":
          "radial-gradient(1200px 500px at 110% -10%, rgba(11,56,157,0.08), transparent 55%), radial-gradient(900px 500px at -10% 110%, rgba(47,87,171,0.06), transparent 55%), #FCFBF9",
      },
    },
  },
  plugins: [],
};
