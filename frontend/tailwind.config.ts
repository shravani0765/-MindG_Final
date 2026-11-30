import type { Config } from "tailwindcss";

// Every colour is a CSS variable set per theme on <html data-theme="calm|focus|night">
// (see src/index.css), so components never hard-code a palette.
const v = (name: string) => `var(--${name})`;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        shell: v("bg-shell"),
        card: v("bg-card"),
        inset: v("bg-inset"),
        soft: v("bg-soft"),
        navbg: v("bg-nav"),
        ink: v("ink"),
        muted: v("ink-muted"),
        line: v("line"),
        field: v("line-strong"),
        accent: v("accent"),
        "on-accent": v("on-accent"),
        positive: v("positive"),
        "on-positive": v("on-positive"),
        highlight: v("highlight"),
        "on-highlight": v("on-highlight"),
        crisis: v("crisis"),
        "on-crisis": v("on-crisis"),
      },
      fontFamily: {
        sans: [
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Noto Sans",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
        serif: ["Iowan Old Style", "Palatino Linotype", "Palatino", "Book Antiqua", "Georgia", "Noto Serif", "serif"],
      },
      borderRadius: {
        card: "1.25rem",
      },
      maxWidth: {
        content: "44rem",
        wide: "64rem",
      },
    },
  },
  plugins: [],
} satisfies Config;
