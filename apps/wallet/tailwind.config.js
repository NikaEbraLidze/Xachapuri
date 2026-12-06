/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Stripe-inspired neutrals (kept as `tbc` so existing class names keep working).
        // 50  = mist page / soft surface (#F6F9FC)
        // 100 = hairline borders (#E5EDF5)
        // 200 = input borders (#D4DEE9)
        // 300 = quiet / placeholders
        // 400 = secondary body text
        // 500 = primary ink (Downriver)
        // 600 = heading navy
        // 700 = deepest ink
        tbc: {
          50: "#F6F9FC",
          100: "#E5EDF5",
          200: "#D4DEE9",
          300: "#7D8BA4",
          400: "#50617A",
          500: "#0A2540",
          600: "#061B31",
          700: "#041526",
        },
        cream: "#F6F9FC",
        // Stripe-inspired brand / action color (blurple family).
        accent: {
          50: "#F0F0FF",
          100: "#E0E1FF",
          200: "#C7C8FF",
          300: "#9B95FF",
          400: "#635BFF",
          500: "#533AFD",
          600: "#4032C8",
          700: "#2E2B8C",
        },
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
          "Noto Sans",
          "Noto Sans Georgian",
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
        card: "0 1px 1px rgba(10,37,64,0.04), 0 8px 24px -12px rgba(10,37,64,0.12)",
        "card-hover":
          "0 2px 4px rgba(10,37,64,0.05), 0 16px 32px -14px rgba(10,37,64,0.16)",
        "glow-tbc":
          "0 0 0 2px rgba(83,58,253,0.28), 0 10px 28px -10px rgba(83,58,253,0.35)",
        hero: "0 18px 48px -20px rgba(10,37,64,0.45)",
      },
      backgroundImage: {
        "hero-blue":
          "linear-gradient(135deg, #0A2540 0%, #533AFD 55%, #635BFF 115%)",
        "page-bg":
          "radial-gradient(1000px 420px at 100% -10%, rgba(99,91,255,0.10), transparent 55%), radial-gradient(800px 480px at -5% 100%, rgba(10,37,64,0.04), transparent 55%), #F6F9FC",
      },
    },
  },
  plugins: [],
};
