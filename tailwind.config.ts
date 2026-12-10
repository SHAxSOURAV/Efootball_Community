import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#FFFFFF",
        surface: "#F4F5F7",
        brand: {
          DEFAULT: "#D32F3F",
          hover: "#B71C2B",
          tint: "#FCECEF",
        },
        ink: {
          DEFAULT: "#111111",
          secondary: "#63666B",
          muted: "#8A8D91",
        },
        teal: {
          text: "#0F766E",
          bg: "#E6F4F1",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "Inter", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
