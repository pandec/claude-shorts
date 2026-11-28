import { useEffect, useMemo, useState } from "react";
import { AbsoluteFill, Easing, interpolate, Sequence, useCurrentFrame, useDelayRender, useVideoConfig } from "remotion";
import { ProgressBar } from "../components/ProgressBar";
import { HEIGHT, WIDTH } from "../styles/layout";
import { BulletsScene, KineticScene, QuoteScene, StatScene, TitleScene } from "./scenes/TextScenes";
import { ImageScene, OutroScene, ScreenshotScene } from "./scenes/MediaScenes";
import { familyName, type FontRole } from "./text";
import { ComposeProvider, alpha } from "./theme";
import type { ComposeVideoProps, Scene, Theme } from "./types";

/**
 * A reel built from a storyboard: scenes in sequence over the theme's
 * background, each entering with its transition on top of the one before.
 * Silent: compose.mjs adds an empty audio track, music comes from add_music.sh.
 */
export const ComposeVideo: React.FC<ComposeVideoProps> = ({ theme, scenes, lang, assetBase, progressBar }) => {
  const asset = useMemo(() => (name: string) => `${assetBase}/${encodeURIComponent(name)}`, [assetBase]);
  const ready = useThemeFonts(theme, asset);
  const context = useMemo(() => ({ theme, lang, asset }), [theme, lang, asset]);
  return (
    <AbsoluteFill style={{ backgroundColor: theme.colors.background }}>
      {ready && (
        <ComposeProvider value={context}>
          {scenes.map((scene, i) => (
            <Sequence key={i} from={scene.from} durationInFrames={scene.frames} name={`${i + 1} ${scene.type}`}>
              <SceneFrame scene={scene} next={scenes[i + 1]} theme={theme}>
                <SceneBody scene={scene} />
              </SceneFrame>
            </Sequence>
          ))}
          {progressBar && <ProgressBar color={theme.colors.accent} />}
        </ComposeProvider>
      )}
    </AbsoluteFill>
  );
};

const SceneBody: React.FC<{ scene: Scene }> = ({ scene }) => {
  switch (scene.type) {
    case "title": return <TitleScene scene={scene} />;
    case "kinetic": return <KineticScene scene={scene} />;
    case "stat": return <StatScene scene={scene} />;
    case "bullets": return <BulletsScene scene={scene} />;
    case "screenshot": return <ScreenshotScene scene={scene} />;
    case "image": return <ImageScene scene={scene} />;
    case "quote": return <QuoteScene scene={scene} />;
    case "outro": return <OutroScene scene={scene} />;
  }
};

const ease = Easing.inOut(Easing.cubic);

/** Background, entrance (this scene's transition) and exit (the next one's). */
const SceneFrame: React.FC<{ scene: Scene; next?: Scene; theme: Theme; children: React.ReactNode }> = ({ scene, next, theme, children }) => {
  const frame = useCurrentFrame();
  const { type, frames } = scene.transition;
  const enter = frames > 0 ? interpolate(frame, [0, frames], [0, 1], { extrapolateRight: "clamp", easing: ease }) : 1;
  const nextFrames = next?.transition.frames ?? 0;
  const exit = nextFrames > 0
    ? interpolate(frame, [scene.length, scene.length + nextFrames], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease })
    : 0;
  const style: React.CSSProperties = {};
  // Fade dips through the background: the old content fades out, then the new scene fades in.
  const content: React.CSSProperties = next?.transition.type === "fade" ? { opacity: 1 - Math.min(1, exit * 2) } : {};
  if (enter < 1) {
    if (type === "fade") style.opacity = Math.max(0, enter * 2 - 1);
    if (type === "slide") style.transform = `translateX(${(1 - enter) * WIDTH}px)`;
    if (type === "wipe") style.clipPath = `inset(${(1 - enter) * 100}% 0 0 0)`;
  } else if (exit > 0 && next?.transition.type === "slide") {
    style.transform = `translateX(${-exit * WIDTH * 0.3}px)`;
  }
  return (
    <AbsoluteFill>
      <AbsoluteFill style={style}>
        <Background theme={theme} frame={scene.from + frame} />
        <AbsoluteFill style={content}>{children}</AbsoluteFill>
        {exit > 0 && next?.transition.type === "slide" && <AbsoluteFill style={{ background: `rgba(0,0,0,${0.5 * exit})` }} />}
      </AbsoluteFill>
      {type === "wipe" && enter > 0 && enter < 1 && (
        <div style={{ position: "absolute", left: 0, width: WIDTH, top: (1 - enter) * HEIGHT - 14, height: 28, background: theme.colors.accent }} />
      )}
    </AbsoluteFill>
  );
};

/** The theme's backdrop, drifting slowly on the reel's own clock so scenes join seamlessly. */
const Background: React.FC<{ theme: Theme; frame: number }> = ({ theme, frame }) => {
  const { fps } = useVideoConfig();
  const { background, accent, surface, muted } = theme.colors;
  if (theme.background === "plain") return <AbsoluteFill style={{ background }} />;
  const t = frame / fps;
  const glow = [
    `radial-gradient(900px 900px at ${78 + 8 * Math.sin(t * 0.35)}% ${18 + 5 * Math.cos(t * 0.3)}%, ${alpha(accent, 0.2)}, transparent 70%)`,
    `radial-gradient(1100px 1100px at ${15 + 6 * Math.cos(t * 0.25)}% ${88 + 4 * Math.sin(t * 0.3)}%, ${alpha(surface, 0.9)}, transparent 70%)`,
  ];
  const grid = theme.background === "grid"
    ? [`repeating-linear-gradient(0deg, ${alpha(muted, 0.07)} 0 2px, transparent 2px 120px)`,
       `repeating-linear-gradient(90deg, ${alpha(muted, 0.07)} 0 2px, transparent 2px 120px)`]
    : [];
  // The colour goes in the shorthand as its last layer: a separate backgroundColor
  // is reset by every per-frame update of `background`, which left the scene
  // see-through and let slide and wipe show both scenes' text at once.
  return <AbsoluteFill style={{ background: [...grid, ...glow, background].join(", ") }} />;
};

const registered = new Map<string, FontFace>();

/** Register the theme's font files and hold rendering until they are loaded. */
function useThemeFonts(theme: Theme, asset: (name: string) => string) {
  const [ready, setReady] = useState(false);
  const { delayRender, continueRender, cancelRender } = useDelayRender();
  useEffect(() => {
    const handle = delayRender("Load theme fonts");
    let active = true;
    const faces = (["heading", "body"] as FontRole[]).flatMap((role) =>
      theme.fonts[role].faces.map((face) => {
        const url = asset(face.src);
        const key = `${role}|${url}|${face.unicode_range ?? ""}`;
        let font = registered.get(key);
        if (!font) {
          font = new FontFace(familyName(role), `url("${url}")`, {
            weight: face.weight ?? String(theme.fonts[role].weight),
            stretch: face.stretch ?? "100%",
            style: face.style ?? "normal",
            ...(face.unicode_range ? { unicodeRange: face.unicode_range } : {}),
          });
          registered.set(key, font);
          document.fonts.add(font);
        }
        return font.load();
      })
    );
    Promise.all(faces).then(() => {
      if (!active) return;
      setReady(true);
      continueRender(handle);
    }).catch((error) => { if (active) cancelRender(error); });
    return () => { active = false; continueRender(handle); };
  }, [theme, asset, delayRender, continueRender, cancelRender]);
  return ready;
}
