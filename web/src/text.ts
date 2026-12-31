// Quotes are validated after Arabic + French normalisation (case, spaces, no-break spaces,
// Arabic-Indic digits, tashkeel, tatweel, bidi controls, and Alef/Ya/Ta-marbuta variants),
// then mapped back to the original character offsets for highlighting.

const STRIP_RE = /[\u0640\u064B-\u065F\u0670\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF]/;

const CHAR_MAP: Record<string, string> = {
  "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
  "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
  "٫": ".", "٬": ",",
  "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
  "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
};

function normalizeChar(ch: string): string {
  if (STRIP_RE.test(ch)) return "";
  if (/\s/.test(ch) || ch === "\u00a0" || ch === "\u202f") return " ";
  return CHAR_MAP[ch] ?? ch.toLowerCase();
}

export function findQuote(text: string, quote: string): [number, number] | null {
  const norm: string[] = [];
  const index: number[] = [];
  for (let i = 0; i < text.length; i++) {
    const ch = normalizeChar(text[i]);
    if (!ch) continue;
    if (ch === " " && (norm.length === 0 || norm[norm.length - 1] === " ")) continue;
    norm.push(ch);
    index.push(i);
  }
  const needle = quote.split("").map(normalizeChar).join("").replace(/ +/g, " ").trim();
  if (!needle) return null;
  const at = norm.join("").indexOf(needle);
  if (at < 0) return null;
  let end = index[at + needle.length - 1] + 1;
  // Include trailing Arabic combining diacritics attached to the final matched base letter.
  while (end < text.length && STRIP_RE.test(text[end]) && text[end] !== "\u0640") end++;
  return [index[at], end];
}

/** Text split into plain and highlighted parts, one highlight per quote found (earliest first). */
export function highlight(text: string, quotes: { id: string; quote: string }[]) {
  const spans = quotes
    .map((q) => ({ id: q.id, at: findQuote(text, q.quote) }))
    .filter((s): s is { id: string; at: [number, number] } => s.at !== null)
    .sort((a, b) => a.at[0] - b.at[0]);
  const parts: { text: string; id?: string }[] = [];
  let pos = 0;
  for (const s of spans) {
    if (s.at[0] < pos) continue; // overlapping quotes: the first one wins
    if (s.at[0] > pos) parts.push({ text: text.slice(pos, s.at[0]) });
    parts.push({ text: text.slice(s.at[0], s.at[1]), id: s.id });
    pos = s.at[1];
  }
  if (pos < text.length) parts.push({ text: text.slice(pos) });
  return parts;
}
