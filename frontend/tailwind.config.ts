import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          900: "#0b1f33",
          800: "#0f2942",
          700: "#173c60",
        },
        civic: {
          600: "#1d4ed8",
          500: "#2563eb",
          50: "#eff6ff",
        },
      },
    },
  },
  plugins: [],
};

export default config;
