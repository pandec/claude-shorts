# Remotion Patterns and Best Practices

Key patterns used in claude-shorts, verified against Remotion v4.0.542. All `remotion` and `@remotion/*` packages are pinned to the same exact version; upgrade them together.

## Bundle-Once-Render-Many

For batch rendering multiple shorts, bundle the project once and reuse the Chrome instance:

```js
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition, openBrowser } from "@remotion/renderer";

// Bundle once
const serveUrl = await bundle({ entryPoint: "src/index.ts" });

// Open shared browser
const browser = await openBrowser("chrome");

try {
  for (const segment of segments) {
    // selectComposition resolves calculateMetadata for dynamic duration
    const composition = await selectComposition({
      serveUrl,
      id: "ShortVideo",
      inputProps: segment.props,
      puppeteerInstance: browser,
    });

    await renderMedia({
      composition,
      serveUrl,
      codec: "h264",
      crf: 16,
      jpegQuality: 92,
      colorSpace: "bt709",
      outputLocation: segment.outputPath,
      inputProps: segment.props,
      puppeteerInstance: browser,
    });
  }
} finally {
  await browser.close();
}
```

**Critical**: Always use `selectComposition()` before `renderMedia()`. Never pass inline composition objects. `selectComposition()` evaluates `calculateMetadata` to resolve dynamic duration per segment.

## OffthreadVideo + CSS Reframing

Reframing is done via CSS transforms on OffthreadVideo, not FFmpeg pre-processing:

```tsx
const scale = outputWidth / crop.w;
const translateX = -crop.x * scale;
const translateY = -crop.y * scale;

<div style={{ width: 1080, height: 1920, overflow: "hidden" }}>
  <OffthreadVideo
    src={clipPath}
    style={{
      width: sourceWidth * scale,
      height: sourceHeight * scale,
      transform: `translate(${translateX}px, ${translateY}px)`,
    }}
  />
</div>
```

This avoids double-encoding. Remotion handles the crop during render.

## Spring Animations

Spring configs for each caption style:

```ts
// Bold: Snappy pop-in, slight overshoot
spring({ frame, fps, config: { mass: 1, damping: 12, stiffness: 200 } });
// ~0.4s settle, overshoots to ~1.05

// Bounce: Very bouncy, visible overshoot
spring({ frame, fps, config: { mass: 1, damping: 8, stiffness: 180 } });
// ~0.6s settle, overshoots to ~1.2

// Clean style uses interpolate(), not spring
interpolate(pageFrame, [0, fps / 5], [0, 1], { extrapolateRight: "clamp" });
```

Spring values guide:
- `damping < 10`: Visible bounce
- `damping 10-15`: Slight overshoot, professional feel
- `damping > 20`: No overshoot, smooth ease
- `stiffness > 150`: Fast, snappy
- `stiffness < 100`: Slow, gentle

## Caption pages

`src/hooks/useCaptionPages.ts` groups the word captions (`{text, startMs, endMs,
emphasis?}`, clip-local ms) into pages; every caption style uses it:

- A word joins the current page while it starts within the style's combine window
  of the page start (Bold 800 ms, Bounce 600 ms, Clean 1500 ms).
- A pause of 400 ms or more after the page's last word always starts a new page.
- A page stays on screen 120 ms after its last word ends, but never overlaps the
  next page.

Each token's font size comes from `fittedSize()` in `styles/fonts.ts`: the word is
measured with the real font and shrinks only if it is wider than the safe area.

## calculateMetadata for Dynamic Duration

Each segment has a different duration. Use `calculateMetadata` in the Composition:

```tsx
<Composition
  id="ShortVideo"
  component={ShortVideo}
  width={1080}
  height={1920}
  fps={30}
  durationInFrames={30 * 30} // default, overridden by calculateMetadata
  schema={ShortVideoPropsSchema}
  defaultProps={defaultProps}
  calculateMetadata={({ props }) => ({
    // fps follows the source clip (render.mjs passes it in), capped at 60
    durationInFrames: Math.max(1, Math.round(props.durationInSeconds * props.fps)),
    fps: props.fps,
    width: 1080,
    height: 1920,
  })}
/>
```

## Zod Schema Validation

Always define inputProps with Zod schemas for type safety:

```ts
import { z } from "zod";

const ShortVideoPropsSchema = z.object({
  clipSrc: z.string(),
  sourceWidth: z.number(),
  sourceHeight: z.number(),
  layout: z.enum(["fill", "framed", "split"]).optional().default("fill"),
  crop: CropSchema,
  panels: z.array(PanelSchema).optional().default([]),   // split layout
  captions: z.array(CaptionSchema),                      // {text, startMs, endMs, emphasis?}
  captionStyle: z.enum(["bold", "bounce", "clean"]),
  hookLine1: z.string().optional().default(""),
  hookLine2: z.string().optional().default(""),
  showProgressBar: z.boolean().optional().default(true),
  durationInSeconds: z.number(),
  fps: z.number().optional().default(30),
});
```

## File Paths in Render

When rendering headless, `clipSrc` must be an `http://` URL. Remotion's renderer proxy does not support `file://` URLs. The render script starts a local HTTP server on a random port (e.g., `http://127.0.0.1:PORT/clip_01.mp4`) to serve clip files. Do NOT use `staticFile()` for dynamic clip sources — that's for bundled assets only.

## Performance Tips

- Use `OffthreadVideo` (not `Video`) — decodes frames in a separate thread
- Pre-extract segments before rendering (don't seek through long files)
- The render is an intermediate that `export.sh` re-encodes, so it uses high quality settings (`crf: 16`, `jpegQuality: 92`) and `colorSpace: "bt709"`
- `--fps 30` halves render time for 60 fps sources; `--concurrency` controls parallel browser tabs
- Share browser instance across renders (`openBrowser` + `puppeteerInstance`)
- Bundle once, render many

## Layouts

`VideoFrame.tsx` supports three layouts, chosen by `compute_reframe.py`:

- `fill` — one crop covers the frame; `cropKeyframes` pans it (face or cursor tracking)
- `framed` — zoomed crop inset near the top over a blurred copy of the video (or black); a crop too tall for the space below the inset top (a tall screen recording) is scaled down whole and centred
- `split` — two stacked crops from the same source, one per speaker; only the first is unmuted

Safe-zone constants shared by captions and the hook overlay live in `styles/layout.ts`.

## Browser

Remotion downloads Chrome Headless Shell on first use; `setup.sh` pre-downloads it
(`./node_modules/.bin/remotion browser ensure` in `remotion/`).
Set `SHORTS_CHROME` to render with an already-installed Chrome/Chromium instead.
