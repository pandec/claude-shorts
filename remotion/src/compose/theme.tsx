import { createContext, useContext, type CSSProperties } from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HEIGHT, SAFE, WIDTH } from "../styles/layout";
import { fitText, fontStyle, type FitOptions, type FontRole, type TextLayout, type Word } from "./text";
import type { Theme, ThemeFont } from "./types";

/**
 * The box text must stay inside: below the platform header, above the
 * caption/description area, and clear of the action-button column (the same
 * margins the captions use). Backgrounds and pictures may run full-bleed.
 */
export const BOX = {
  left: SAFE.left + 20,
  top: SAFE.top,
  width: WIDTH - SAFE.left - 20 - SAFE.buttonColumn,
  height: HEIGHT - SAFE.top - SAFE.bottom,
};

type ComposeContext = { theme: Theme; lang: string; asset: (name: string) => string };
const Ctx = createContext<ComposeContext | null>(null);
export const ComposeProvider = Ctx.Provider;

export const useCompose = () => {
  const value = useContext(Ctx);
  if (!value) throw new Error("useCompose outside ComposeVideo");
  return value;
};

/** A theme font with per-use changes, e.g. wider letter-spacing for a kicker. */
export type FontPatch = Partial<Pick<ThemeFont, "weight" | "letter_spacing" | "line_height" | "uppercase">>;

/** Text layout for this theme; FitOptions without the theme-derived fields. */
export const useFit = () => {
  const { theme, lang } = useCompose();
  return (text: string, role: FontRole, o: Omit<FitOptions, "role" | "font" | "lang">, patch?: FontPatch) =>
    fitText(text, { role, font: { ...theme.fonts[role], ...patch }, lang, ...o });
};

export type VAlign = "top" | "center" | "bottom";

/**
 * The safe box with its content placed vertically. "center" centres the
 * block on the frame, not on the safe box (whose bottom margin is twice its
 * top one), and moves it up only as far as it must to stay above the bottom
 * margin: the top spacer starts SAFE.bottom - SAFE.top px taller than the
 * bottom one, and only it shrinks.
 */
export const SafeBox: React.FC<{ children: React.ReactNode; style?: CSSProperties; valign?: VAlign }> = ({ children, style, valign = "center" }) => (
  <div style={{ position: "absolute", ...BOX, display: "flex", flexDirection: "column" }}>
    {valign !== "top" && <div style={{ flex: valign === "center" ? `1 1 ${SAFE.bottom - SAFE.top}px` : "1 1 0px", minHeight: 0 }} />}
    <div style={{ display: "flex", flexDirection: "column", ...style }}>{children}</div>
    {valign !== "bottom" && <div style={{ flex: "1 0 0px" }} />}
  </div>
);

/** Spring from 0 to 1 starting at `delay` frames (smaller damping overshoots). */
export const enterAt = (frame: number, fps: number, delay = 0, damping = 200) =>
  spring({ frame: frame - delay, fps, config: { damping, mass: 0.8, stiffness: 140 } });

export const useEnter = (delay = 0, damping = 200) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return enterAt(frame, fps, delay, damping);
};

/** #rgb / #rrggbb / #rrggbbaa with its alpha multiplied by `a`. */
export function alpha(hex: string, a: number) {
  let h = hex.slice(1);
  if (h.length === 3) h = h.split("").map((c) => c + c).join("");
  const n = (i: number) => parseInt(h.slice(i, i + 2), 16);
  const base = h.length === 8 ? n(6) / 255 : 1;
  return `rgba(${n(0)}, ${n(2)}, ${n(4)}, ${Math.round(base * a * 1000) / 1000})`;
}

export const rise = (p: number, distance = 60): CSSProperties => ({
  opacity: interpolate(p, [0, 0.6], [0, 1], { extrapolateRight: "clamp" }),
  transform: `translateY(${(1 - p) * distance}px)`,
});

type LinesProps = {
  layout: TextLayout;
  role: FontRole;
  color: string;
  align?: "left" | "center";
  /** Must match the patch the layout was fitted with. */
  patch?: FontPatch;
  /** Per-word style, e.g. a staggered reveal. */
  wordStyle?: (word: Word) => CSSProperties;
  style?: CSSProperties;
};

/** Renders a fitted layout line by line, accent words in the accent colour. */
export const Lines: React.FC<LinesProps> = ({ layout, role, color, align = "left", patch, wordStyle, style }) => {
  const { theme } = useCompose();
  return (
    <div style={{ ...fontStyle(role, { ...theme.fonts[role], ...patch }), fontSize: layout.size, color, textAlign: align, ...style }}>
      {layout.lines.map((line, i) => (
        <div key={i} style={{ whiteSpace: "nowrap" }}>
          {line.map((word, j) => (
            <span key={j}>
              {j > 0 && word.join !== "none" && (word.join === "nbsp" ? "\u00a0" : " ")}
              <span style={{ display: "inline-block", color: word.accent ? theme.colors.accent : undefined, ...wordStyle?.(word) }}>
                {word.text}
              </span>
            </span>
          ))}
        </div>
      ))}
    </div>
  );
};
