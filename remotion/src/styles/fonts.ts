import { staticFile } from "remotion";

/**
 * Font declarations for caption styles.
 *
 * Fonts are loaded from public/fonts/ directory:
 * - Montserrat Bold (Bold style) — Google Fonts, OFL
 * - Bangers (Bounce style) — Google Fonts, OFL
 * - Inter Bold (Clean style) — Google Fonts, OFL
 *
 * For preview mode, fonts are loaded via @font-face in the browser.
 * For rendering, Remotion handles font loading automatically.
 */
export const FONTS = {
  montserrat: {
    family: "Montserrat",
    src: staticFile("fonts/Montserrat-Bold.ttf"),
    weight: "800",
  },
  bangers: {
    family: "Bangers",
    src: staticFile("fonts/Bangers-Regular.ttf"),
    weight: "400",
  },
  inter: {
    family: "Inter",
    src: staticFile("fonts/Inter-Bold.ttf"),
    weight: "700",
  },
} as const;

/**
 * CSS @font-face declarations for all caption fonts.
 * Inject into document head for preview mode.
 */
export const fontFaceCSS = Object.values(FONTS)
  .map(
    (f) => `
@font-face {
  font-family: '${f.family}';
  src: url('${f.src}') format('truetype');
  font-weight: ${f.weight};
  font-display: block;
}
`
  )
  .join("\n");

let measureContext: CanvasRenderingContext2D | null = null;

/** Measure the displayed case and weight after the bundled font has loaded. */
export function fittedSize(text: string, family: keyof typeof FONTS, size: number, width: number) {
  measureContext ??= document.createElement("canvas").getContext("2d");
  if (!measureContext) throw new Error("Caption font measurement unavailable");
  const font = FONTS[family];
  measureContext.font = `${font.weight} ${size}px "${font.family}"`;
  const measured = measureContext.measureText(text).width;
  return measured > width ? Math.floor(size * width / measured * 100) / 100 : size;
}
