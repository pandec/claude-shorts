import type { CSSProperties } from "react";
import type { ThemeFont } from "./types";

/**
 * Text layout for composed reels: font sizes that fit the safe zone, with
 * whole words only (long Polish compounds shrink the size, never break).
 *
 * Words are measured in the DOM rather than on a canvas (as the caption
 * styles do with fittedSize): canvas fonts cannot express a percentage
 * font-stretch or letter-spacing, which brand fonts use. Width scales
 * linearly with font size, so each word is measured once. A word never
 * breaks; words joined by a non-breaking space never part.
 */

export type FontRole = "heading" | "body";

/** CSS family name a theme font is registered under (see ComposeVideo). */
export const familyName = (role: FontRole) => `compose-${role}`;

export const fontStyle = (role: FontRole, font: ThemeFont): CSSProperties => ({
  fontFamily: `"${familyName(role)}", sans-serif`,
  fontWeight: font.weight,
  fontStretch: font.stretch,
  letterSpacing: `${font.letter_spacing}em`,
  lineHeight: font.line_height,
  fontKerning: "normal",
  // Equal-width digits: a counting number keeps its width.
  fontVariantNumeric: "tabular-nums",
  fontSynthesis: "none",
});

/**
 * One run of text between separators. `join` is what comes before it on its
 * line: a breakable space, a non-breaking space (U+00A0, U+202F, U+2007), or
 * nothing (punctuation right after *accent* markup, as in "*rata*?"). Pieces
 * joined by "none" are one visual word and share its `index`.
 */
export type Word = { text: string; accent: boolean; index: number; join: "space" | "nbsp" | "none" };
export type TextLayout = { size: number; lines: Word[][]; lineHeight: number; words: number };

const REFERENCE = 100;
const widthCache = new Map<string, number>();
let probe: HTMLSpanElement | null = null;

function measure(text: string, role: FontRole, font: ThemeFont): number {
  const key = `${role}|${font.weight}|${font.stretch}|${font.letter_spacing}|${text}`;
  const cached = widthCache.get(key);
  if (cached !== undefined) return cached;
  if (!probe) {
    probe = document.createElement("span");
    Object.assign(probe.style, { position: "absolute", left: "-20000px", top: "0", visibility: "hidden", whiteSpace: "pre" });
    document.body.appendChild(probe);
  }
  const style = fontStyle(role, font);
  probe.style.fontFamily = String(style.fontFamily);
  probe.style.fontWeight = String(style.fontWeight);
  probe.style.fontStretch = String(style.fontStretch);
  probe.style.letterSpacing = String(style.letterSpacing);
  probe.style.fontVariantNumeric = String(style.fontVariantNumeric);
  probe.style.fontSize = `${REFERENCE}px`;
  probe.textContent = text;
  const width = probe.getBoundingClientRect().width;
  widthCache.set(key, width);
  return width;
}

const NO_BREAK = /[\u00a0\u202f\u2007]/;
/** Languages whose typography keeps a one-letter word off the end of a line. */
const BIND_SINGLE_LETTERS = new Set(["pl"]);

/**
 * Words of a text with *accent* markup; "\n" forces a line break. Non-breaking
 * spaces keep their words together; in Polish ("pl") a one-letter word such
 * as "z", "w", "i" or "a" is bound to the next word automatically.
 */
export function parseWords(text: string, upper: boolean, lang: string): (Word | "\n")[] {
  const out: (Word | "\n")[] = [];
  const bind = BIND_SINGLE_LETTERS.has(lang.toLowerCase().split("-")[0]);
  let accent = false;
  let index = -1;
  // Separator since the last piece; "start" at the beginning of a line.
  let sep: Word["join"] | "start" = "start";
  let visual = ""; // the visual word the last piece belongs to
  for (const part of text.split(/(\*|\n)/)) {
    if (part === "*") {
      accent = !accent;
      continue;
    }
    if (part === "\n") {
      out.push("\n");
      sep = "start";
      continue;
    }
    for (const token of part.split(/(\s+)/)) {
      if (!token) continue;
      if (/^\s+$/.test(token)) {
        if (sep !== "start") sep = NO_BREAK.test(token) ? "nbsp" : "space";
        continue;
      }
      let join: Word["join"] = sep === "start" ? "space" : sep;
      if (join === "space" && bind && sep !== "start" && /^\p{L}$/u.test(visual)) join = "nbsp";
      if (join !== "none") index++;
      visual = join === "none" ? visual + token : token;
      out.push({ text: upper ? token.toLocaleUpperCase(lang) : token, accent, index: Math.max(0, index), join });
      sep = "none";
    }
  }
  return out;
}

/** Pieces that may not be split across lines, with their width at REFERENCE size. */
type Unit = { words: Word[]; width: number };

function units(tokens: (Word | "\n")[], widths: Map<Word, number>, space: number): (Unit | "\n")[] {
  const out: (Unit | "\n")[] = [];
  let current: Unit | null = null;
  for (const token of tokens) {
    if (token === "\n") {
      out.push("\n");
      current = null;
      continue;
    }
    const w = widths.get(token) ?? 0;
    if (current && token.join !== "space") {
      current.words.push(token);
      current.width += w + (token.join === "nbsp" ? space : 0);
    } else {
      current = { words: [token], width: w };
      out.push(current);
    }
  }
  return out;
}

function wrap(items: (Unit | "\n")[], space: number, scale: number, width: number) {
  const lines: Word[][] = [[]];
  let used = 0;
  for (const item of items) {
    if (item === "\n") {
      lines.push([]);
      used = 0;
      continue;
    }
    const w = item.width * scale;
    const line = lines[lines.length - 1];
    if (line.length && used + space * scale + w > width) {
      lines.push([...item.words]);
      used = w;
    } else {
      used += (line.length ? space * scale : 0) + w;
      line.push(...item.words);
    }
  }
  return lines.filter((line, i) => line.length || i < lines.length - 1);
}

export type FitOptions = {
  role: FontRole;
  font: ThemeFont;
  lang: string;
  width: number;
  maxSize: number;
  maxLines: number;
  /** Even out line lengths (headings), like CSS text-wrap: balance. */
  balance?: boolean;
  /** Uppercase regardless of the theme font setting. */
  upper?: boolean;
};

/** The largest size up to maxSize at which the text fits in maxLines lines. */
export function fitText(text: string, o: FitOptions): TextLayout {
  const upper = o.upper ?? o.font.uppercase;
  const tokens = parseWords(text, upper, o.lang);
  const words = tokens.filter((t): t is Word => t !== "\n");
  const widths = new Map(words.map((w) => [w, measure(w.text, o.role, o.font)]));
  const space = measure(" ", o.role, o.font);
  const items = units(tokens, widths, space);
  const widest = Math.max(1, ...items.map((u) => (u === "\n" ? 0 : u.width)));
  // A little slack: the browser's line box can be a pixel wider than the sum of words.
  const width = o.width - 4;

  let size = Math.min(o.maxSize, (width / widest) * REFERENCE);
  let lines = wrap(items, space, size / REFERENCE, width);
  while (lines.length > o.maxLines && size > 12) {
    size *= 0.96;
    lines = wrap(items, space, size / REFERENCE, width);
  }
  if (o.balance && lines.length > 1) {
    // Each paragraph (text between forced breaks) on its own: the narrowest
    // width that keeps its line count, so no line ends with a lone word.
    const scale = size / REFERENCE;
    const paragraphs: Unit[][] = [[]];
    for (const item of items) {
      if (item === "\n") paragraphs.push([]);
      else paragraphs[paragraphs.length - 1].push(item);
    }
    lines = paragraphs.flatMap((units, i) => {
      const base = wrap(units, space, scale, width);
      if (base.length < 2) return units.length || i === paragraphs.length - 1 ? base : [[]];
      let narrow = width;
      for (let w = width * 0.96; w >= width * 0.3; w *= 0.96) {
        if (wrap(units, space, scale, w).length > base.length) break;
        narrow = w;
      }
      return wrap(units, space, scale, narrow);
    });
  }
  return { size: Math.floor(size * 10) / 10, lines, lineHeight: o.font.line_height, words: new Set(words.map((w) => w.index)).size };
}

/** Plain text (no markup) laid out on one line: the size that fits the width. */
export function fitLine(text: string, o: Omit<FitOptions, "maxLines" | "balance">): number {
  return fitText(text.replace(/\*/g, ""), { ...o, maxLines: 1 }).size;
}
