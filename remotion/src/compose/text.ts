import type { CSSProperties } from "react";
import type { ThemeFont } from "./types";

/**
 * Text layout for composed reels: font sizes that fit the safe zone, with
 * whole words only (long Polish compounds shrink the size, never break).
 *
 * Words are measured in the DOM rather than on a canvas (as the caption
 * styles do with fittedSize): canvas fonts cannot express a percentage
 * font-stretch or letter-spacing, which brand fonts use. Width scales
 * linearly with font size, so each word is measured once.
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

export type Word = { text: string; accent: boolean; index: number };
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

/** Words of a text with *accent* markup; "\n" forces a line break. */
export function parseWords(text: string, upper: boolean, lang: string): (Word | "\n")[] {
  const out: (Word | "\n")[] = [];
  let accent = false;
  let index = 0;
  for (const part of text.split(/(\*|\n)/)) {
    if (part === "*") accent = !accent;
    else if (part === "\n") out.push("\n");
    else {
      for (const raw of part.split(/\s+/).filter(Boolean)) {
        out.push({ text: upper ? raw.toLocaleUpperCase(lang) : raw, accent, index: index++ });
      }
    }
  }
  return out;
}

function wrap(tokens: (Word | "\n")[], widths: Map<Word, number>, space: number, scale: number, width: number) {
  const lines: Word[][] = [[]];
  let used = 0;
  for (const token of tokens) {
    if (token === "\n") {
      lines.push([]);
      used = 0;
      continue;
    }
    const w = (widths.get(token) ?? 0) * scale;
    const line = lines[lines.length - 1];
    if (line.length && used + space * scale + w > width) {
      lines.push([token]);
      used = w;
    } else {
      used += (line.length ? space * scale : 0) + w;
      line.push(token);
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
  const widest = Math.max(1, ...widths.values());
  // A little slack: the browser's line box can be a pixel wider than the sum of words.
  const width = o.width - 4;

  let size = Math.min(o.maxSize, (width / widest) * REFERENCE);
  let lines = wrap(tokens, widths, space, size / REFERENCE, width);
  while (lines.length > o.maxLines && size > 12) {
    size *= 0.96;
    lines = wrap(tokens, widths, space, size / REFERENCE, width);
  }
  if (o.balance && lines.length > 1) {
    const count = lines.length;
    let narrow = width;
    for (let w = width * 0.96; w >= width * 0.5; w *= 0.96) {
      if (wrap(tokens, widths, space, size / REFERENCE, w).length > count) break;
      narrow = w;
    }
    lines = wrap(tokens, widths, space, size / REFERENCE, narrow);
  }
  return { size: Math.floor(size * 10) / 10, lines, lineHeight: o.font.line_height, words: words.length };
}

/** Plain text (no markup) laid out on one line: the size that fits the width. */
export function fitLine(text: string, o: Omit<FitOptions, "maxLines" | "balance">): number {
  return fitText(text.replace(/\*/g, ""), { ...o, maxLines: 1 }).size;
}
