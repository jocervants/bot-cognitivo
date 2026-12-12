import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Paleta "cognitive": verde-teal sobre grises casi negros.
        cog: {
          50: "#ecfdf5", 400: "#34d399", 500: "#10b981",
          600: "#059669", 700: "#047857",
        },
        ink: {
          950: "#08090b", 900: "#111214", 850: "#17181b",
          800: "#1c1e22", 700: "#26282d", 600: "#33363c",
        },
      },
      animation: {
        "pulse-dot": "pulseDot 1.2s ease-in-out infinite",
        "fade-up": "fadeUp .18s ease-out",
      },
      keyframes: {
        pulseDot: { "0%,100%": { opacity: ".3" }, "50%": { opacity: "1" } },
        fadeUp: { from: { opacity: "0", transform: "translateY(4px)" },
                  to: { opacity: "1", transform: "none" } },
      },
    },
  },
  plugins: [],
};
export default config;
