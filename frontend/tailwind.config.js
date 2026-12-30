/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  darkMode: "class", // html.dark (theme/theme.js); the app's colours are mapped in src/styles/dark-theme.css
  theme: {
    extend: {
      colors: {
        // ink: DEFAULT unchanged; the shades are for the AI এজেন্ট (Omni Agent) pages in src/omni
        ink: { DEFAULT: "#21242A", body: "#344054", sub: "#475467", muted: "#667085", faint: "#98A2B3", nav: "#1D2939" },
        // AI এজেন্ট (src/omni) design tokens — same colours this app already uses as raw hex values
        brand: { DEFAULT: "#2554C7", dark: "#17368F", deep: "#1D3FA8", soft: "#EEF4FF", tint: "#F5F8FF", line: "#D1E0FF", focus: "#84ADFF" },
        line: { DEFAULT: "#E4E7EC", shell: "#E9EDF2", input: "#D0D5DD", row: "#F2F4F7" },
        surface: { app: "#F8FAFC", subtle: "#F9FAFB", chip: "#F2F4F7" },
        ok: { DEFAULT: "#067647", soft: "#ECFDF3", line: "#ABEFC6" },
        warn: { DEFAULT: "#B54708", soft: "#FFF6E5" },
        bad: { DEFAULT: "#D92D20", soft: "#FEF3F2", line: "#FDA29B", text: "#B42318" },
        teal: { DEFAULT: "#0E9384", dark: "#107569", soft: "#E6F7F5", text: "#0B6E63" },
        ai: "#7A5AF8",
        "ink-soft": "#364152",
        muted: "#4B5563",
        faint: "#5B6472",
        border: "#D5DCE3",
        bg: "#F8FAFC",
        bg2: "#EEF2FF",
        accent: "#2563EB",
        "accent-hover": "#1D4ED8",
        "accent-soft": "#DBEAFE",
        success: "#16A34A",
        "success-soft": "#ECFDF3",
        danger: "#DC2626",
        "danger-soft": "#FEF2F2",
        warning: "#B45309",
        "warning-soft": "#FFFBEB",
      },
      fontFamily: {
        display: ["'Playfair Display'", "'Noto Sans Bengali'", "serif"],
        sans: ["'DM Sans'", "'Noto Sans Bengali'", "sans-serif"],
        kalpurush: ["Kalpurush", "'Noto Sans Bengali'", "sans-serif"],
      },
      borderRadius: {
        xl: "20px",
        "2xl": "24px",
      },
    },
  },
  plugins: [],
};
