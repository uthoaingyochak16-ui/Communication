// Fixed fonts for the whole software, bundled with the app (no Google Fonts CDN, no
// browser / OS default font): every browser, phone and offline PC shows the same letters.
//   Bangla  → Noto Sans Bengali        English / numbers → DM Sans
//   headings (font-display) → Playfair Display, login title → Cormorant Garamond
// Only the weights the UI uses are loaded; the browser downloads a file only when a
// character of that script + weight is on screen (unicode-range).
import "@fontsource/dm-sans/latin-300.css";
import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-500.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/dm-sans/latin-700.css";
import "@fontsource/dm-sans/latin-800.css";
import "@fontsource/dm-sans/latin-900.css";
import "@fontsource/noto-sans-bengali/bengali-400.css";
import "@fontsource/noto-sans-bengali/bengali-500.css";
import "@fontsource/noto-sans-bengali/bengali-600.css";
import "@fontsource/noto-sans-bengali/bengali-700.css";
import "@fontsource/noto-sans-bengali/bengali-800.css";
import "@fontsource/noto-sans-bengali/bengali-900.css";
import "@fontsource/playfair-display/latin-700.css";
import "@fontsource/playfair-display/latin-900.css";
import "@fontsource/cormorant-garamond/latin-600.css";
import "@fontsource/cormorant-garamond/latin-700.css";
