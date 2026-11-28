import { z } from "zod";

/**
 * Render props of the ComposeVideo composition. scripts/compose_storyboard.py
 * writes them from a storyboard and theme (formats in references/compose.md);
 * it validates the input and fills every default, so this schema only
 * describes the result. File fields hold names of files staged in
 * WORK/compose/assets/, served under `assetBase` by compose.mjs.
 */

const Transition = z.object({
  type: z.enum(["none", "fade", "slide", "wipe"]),
  duration: z.number(),
  frames: z.number().int(),
});

const Timing = {
  duration: z.number(),
  transition: Transition,
  /** First frame on the reel's timeline. */
  from: z.number().int(),
  /** Frames until the next scene starts. */
  length: z.number().int(),
  /** Frames on screen: length plus the next scene's transition. */
  frames: z.number().int(),
};

const Pair = z.tuple([z.number(), z.number()]);
/** Vertical placement of a text scene in the safe zone (see SafeBox). */
const VAlign = { valign: z.enum(["top", "center", "bottom"]) };

export const SceneSchema = z.discriminatedUnion("type", [
  z.object({ type: z.literal("title"), kicker: z.string().optional(), title: z.string(), subtitle: z.string().optional(), ...VAlign, ...Timing }),
  z.object({ type: z.literal("kinetic"), text: z.string(), ...VAlign, ...Timing }),
  z.object({
    type: z.literal("stat"), value: z.number(), count_from: z.number(), decimals: z.number().int(),
    prefix: z.string().optional(), suffix: z.string().optional(), label: z.string().optional(),
    caption: z.string().optional(), ...VAlign, ...Timing,
  }),
  z.object({ type: z.literal("bullets"), title: z.string().optional(), items: z.array(z.string()), ...VAlign, ...Timing }),
  z.object({
    type: z.literal("screenshot"), image: z.string(), frame: z.enum(["phone", "browser"]),
    url: z.string().optional(), caption: z.string().optional(), scroll: Pair, zoom: Pair, ...Timing,
  }),
  z.object({
    type: z.literal("image"), image: z.string(), caption: z.string().optional(),
    fit: z.enum(["cover", "contain"]), focus: Pair, zoom: Pair, ...Timing,
  }),
  z.object({ type: z.literal("quote"), text: z.string(), author: z.string(), source: z.string().optional(), ...VAlign, ...Timing }),
  z.object({
    type: z.literal("outro"), title: z.string().optional(), cta: z.string(), detail: z.string().optional(),
    logo: z.boolean(), ...VAlign, ...Timing,
  }),
]);
export type Scene = z.infer<typeof SceneSchema>;
export type SceneOf<T extends Scene["type"]> = Extract<Scene, { type: T }>;

const FontFaceSchema = z.object({
  src: z.string(),
  weight: z.string().optional(),
  stretch: z.string().optional(),
  style: z.string().optional(),
  unicode_range: z.string().optional(),
});

export const ThemeFontSchema = z.object({
  family: z.string(),
  faces: z.array(FontFaceSchema),
  weight: z.number(),
  stretch: z.string(),
  uppercase: z.boolean(),
  letter_spacing: z.number(),
  line_height: z.number(),
});
export type ThemeFont = z.infer<typeof ThemeFontSchema>;

/**
 * Pen strokes that write the logo on (theme `logo_reveal`, strokes file format
 * in references/compose.md). Coordinates are logo pixels; each point is
 * [x, y, radius]. Wipes are [x, y, width, height] boxes revealed left to right
 * after the strokes.
 */
export const LogoRevealSchema = z.object({
  type: z.literal("write"),
  duration: z.number(),
  size: Pair,
  strokes: z.array(z.array(z.tuple([z.number(), z.number(), z.number()]))),
  wipes: z.array(z.tuple([z.number(), z.number(), z.number(), z.number()])),
});
export type LogoReveal = z.infer<typeof LogoRevealSchema>;

export const ThemeSchema = z.object({
  name: z.string(),
  colors: z.object({
    background: z.string(),
    surface: z.string(),
    text: z.string(),
    muted: z.string(),
    accent: z.string(),
    accent_text: z.string(),
  }),
  fonts: z.object({ heading: ThemeFontSchema, body: ThemeFontSchema }),
  logo: z.string().nullable(),
  logo_reveal: LogoRevealSchema.nullable(),
  background: z.enum(["glow", "grid", "plain"]),
  radius: z.number(),
});
export type Theme = z.infer<typeof ThemeSchema>;

export const ComposeVideoPropsSchema = z.object({
  version: z.literal(1),
  id: z.number().int(),
  name: z.string(),
  /** Absolute path of the storyboard the props were prepared from. */
  storyboard: z.string().optional(),
  lang: z.string(),
  fps: z.number().int(),
  durationInFrames: z.number().int().positive(),
  progressBar: z.boolean(),
  /** Base URL of the asset server (no trailing slash). */
  assetBase: z.string(),
  theme: ThemeSchema,
  scenes: z.array(SceneSchema),
});
export type ComposeVideoProps = z.infer<typeof ComposeVideoPropsSchema>;
