import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        forest: { DEFAULT: "#102A27", 50: "#EAF1F0", 700: "#1A3B37", 900: "#0A1C1A" },
        jade: { DEFAULT: "#20B89A", 200: "#9CECDA", 300: "#6FE0C8", 400: "#3ED3B4", 600: "#189A81" },
        amber: { DEFAULT: "#E6B84A", 400: "#F0C86A", 600: "#C99A2E" },
        coral: { DEFAULT: "#E66B4E", 400: "#F08063", 600: "#C4523A" },
        offwhite: "#F5F3EA",
        charcoal: "#18211F",
      },
      fontFamily: {
        display: ["var(--font-display)", "ui-serif", "Georgia", "serif"],
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        panel: "0 1px 2px rgba(16,42,39,0.06), 0 8px 24px -12px rgba(16,42,39,0.18)",
        lift: "0 2px 4px rgba(16,42,39,0.08), 0 18px 40px -16px rgba(16,42,39,0.28)",
      },
      animation: {
        "pulse-slow": "pulse 4s cubic-bezier(0.4,0,0.6,1) infinite",
        "fade-up": "fadeUp 0.6s ease-out both",
        "contour": "contour 18s linear infinite",
      },
      keyframes: {
        drift: {
          "0%, 100%": { transform: "translate3d(0, 0, 0) rotate(3deg)" },
          "50%": { transform: "translate3d(0, -10px, 0) rotate(2.2deg)" },
        },
        fadeUp: {
          from: { opacity: "0", transform: "translateY(12px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        contour: {
          "0%": { backgroundPosition: "0 0" },
          "100%": { backgroundPosition: "400px 400px" },
        },
      },
    },
  },
  plugins: [],
};
export default config;
