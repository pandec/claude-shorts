import { AbsoluteFill, Easing, Img, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { HEIGHT, WIDTH } from "../../styles/layout";
import { fitLine } from "../text";
import { BOX, Lines, SafeBox, alpha, rise, useCompose, useEnter, useFit } from "../theme";
import type { SceneOf } from "../types";
import { WrittenLogo } from "../WrittenLogo";

const ease = Easing.inOut(Easing.cubic);

/** Value moving from pair[0] to pair[1] between two frames. */
const along = (frame: number, range: [number, number], pair: [number, number]) =>
  interpolate(frame, range, pair, { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease });

/** status: the band above the page that holds the dynamic island. */
const PHONE = { width: 620, bezel: 16, radius: 92, status: 84 };
const BROWSER = { width: BOX.width, bar: 84 };

/**
 * A website capture inside a phone or browser frame. The capture scrolls
 * through `scroll` (fractions of how far it can scroll) while the frame eases
 * through `zoom`.
 */
export const ScreenshotScene: React.FC<{ scene: SceneOf<"screenshot"> }> = ({ scene }) => {
  const { theme, asset, lang } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { text, muted, surface, background } = theme.colors;
  const caption = scene.caption && fit(scene.caption, "heading", { width: BOX.width, maxSize: 76, maxLines: 2, balance: true });
  const captionHeight = caption ? caption.lines.length * caption.size * caption.lineHeight + 48 : 0;
  const top = BOX.top + captionHeight;
  const phone = scene.frame === "phone";
  const width = phone ? PHONE.width : BROWSER.width;
  // The phone may run past the bottom safe line: only the top of a page matters.
  const height = phone ? Math.round(PHONE.width * 2.05) : Math.min(1150, HEIGHT - 300 - top);
  const screenHeight = phone ? height - 2 * PHONE.bezel : height - BROWSER.bar;
  // The page starts below the status band, so the island never covers it.
  const viewport = screenHeight - (phone ? PHONE.status : 0);
  const enter = useEnter(0);
  const words = useEnter(4);
  const motion: [number, number] = [Math.round(scene.length * 0.15), scene.length];
  const scroll = along(frame, motion, scene.scroll);
  const zoom = along(frame, [0, scene.length], scene.zoom);
  const urlSize = scene.url ? fitLine(scene.url, { role: "body", font: theme.fonts.body, lang, width: width - 300, maxSize: 30 }) : 0;

  const screen = (
    <div style={{ position: "relative", height: screenHeight, overflow: "hidden", background: phone ? "#0b0b0f" : "white",
      borderRadius: phone ? PHONE.radius - PHONE.bezel : `0 0 ${theme.radius}px ${theme.radius}px` }}>
      {phone && (
        <div style={{ position: "relative", height: PHONE.status }}>
          <div style={{ position: "absolute", top: 18, left: "50%", width: 170, height: 48, marginLeft: -85, borderRadius: 24, background: "#000" }} />
        </div>
      )}
      <div style={{ height: viewport, overflow: "hidden", background: "white" }}>
        {/* translateY percentages refer to the image's own height. */}
        <Img src={asset(scene.image)} style={{ display: "block", width: "100%",
          transform: `translateY(calc(${-scroll} * (100% - ${viewport}px)))` }} />
      </div>
    </div>
  );

  return (
    <AbsoluteFill>
      {caption && (
        <SafeBox valign="top" style={rise(words, 30)}>
          <Lines layout={caption} role="heading" color={text} align="center" />
        </SafeBox>
      )}
      <div style={{
        position: "absolute", top, left: (WIDTH - width) / 2, width, height,
        transform: `translateY(${(1 - enter) * 260}px) scale(${zoom})`, transformOrigin: "50% 20%", opacity: enter,
        borderRadius: phone ? PHONE.radius : theme.radius, background: phone ? "#0b0b0f" : surface,
        padding: phone ? PHONE.bezel : 0,
        boxShadow: `0 40px 120px ${alpha(background, 0.9)}, 0 0 0 3px ${alpha(muted, 0.35)}`,
      }}>
        {!phone && (
          <div style={{ height: BROWSER.bar, display: "flex", alignItems: "center", gap: 14, padding: "0 30px" }}>
            {["#ff5f57", "#febc2e", "#28c840"].map((c) => <div key={c} style={{ width: 20, height: 20, borderRadius: 10, background: c }} />)}
            {scene.url && (
              <div style={{ marginLeft: 40, padding: "8px 28px", borderRadius: 999, background: alpha(muted, 0.16), color: muted,
                fontFamily: '"compose-body", sans-serif', fontSize: urlSize, whiteSpace: "nowrap" }}>
                {scene.url}
              </div>
            )}
          </div>
        )}
        {screen}
      </div>
    </AbsoluteFill>
  );
};

/** A picture full-bleed with a slow push-in, or as a card ("contain"). */
export const ImageScene: React.FC<{ scene: SceneOf<"image"> }> = ({ scene }) => {
  const { theme, asset } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { text, background } = theme.colors;
  const caption = scene.caption && fit(scene.caption, "heading", { width: BOX.width, maxSize: 96, maxLines: 4, balance: true });
  const zoom = along(frame, [0, scene.frames], scene.zoom);
  const words = useEnter(6);
  const appear = useEnter(0);
  const origin = `${scene.focus[0] * 100}% ${scene.focus[1] * 100}%`;

  if (scene.fit === "contain") {
    return (
      <SafeBox style={{ gap: 56, alignItems: "center" }}>
        <Img src={asset(scene.image)} style={{
          maxWidth: BOX.width, maxHeight: caption ? 820 : BOX.height, objectFit: "contain", borderRadius: theme.radius,
          transform: `scale(${zoom * (0.92 + 0.08 * appear)})`, opacity: appear,
        }} />
        {caption && <Lines layout={caption} role="heading" color={text} align="center" style={rise(words, 40)} />}
      </SafeBox>
    );
  }
  return (
    <AbsoluteFill>
      <Img src={asset(scene.image)} style={{
        width: WIDTH, height: HEIGHT, objectFit: "cover", objectPosition: origin,
        transform: `scale(${zoom})`, transformOrigin: origin,
      }} />
      {caption && (
        <>
          <AbsoluteFill style={{ background: `linear-gradient(to top, ${alpha(background, 0.95)} 0%, ${alpha(background, 0.75)} 35%, ${alpha(background, 0)} 65%)` }} />
          <SafeBox valign="bottom">
            <Lines layout={caption} role="heading" color={text} style={rise(words, 50)} />
          </SafeBox>
        </>
      )}
    </AbsoluteFill>
  );
};

/** The largest box the outro logo may fill. */
const LOGO = { width: 640, height: 340 };
const logoBox = ([w, h]: [number, number]) => {
  const scale = Math.min(LOGO.width / w, LOGO.height / h);
  return { width: Math.round(w * scale), height: Math.round(h * scale) };
};

export const OutroScene: React.FC<{ scene: SceneOf<"outro"> }> = ({ scene }) => {
  const { theme, asset, lang } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { accent, accent_text, text, muted } = theme.colors;
  const title = scene.title && fit(scene.title, "heading", { width: BOX.width, maxSize: 96, maxLines: 3, balance: true });
  const detail = scene.detail && fit(scene.detail, "body", { width: BOX.width, maxSize: 44, maxLines: 2 });
  const ctaSize = fitLine(scene.cta, { role: "heading", font: theme.fonts.heading, lang, width: BOX.width - 120, maxSize: 64 });
  const { fps } = useVideoConfig();
  const reveal = scene.logo && theme.logo ? theme.logo_reveal : null;
  // A written logo starts once the scene is in; the rest enters near its end.
  const write = reveal ? { from: scene.transition.frames, frames: Math.round(reveal.duration * fps) } : null;
  const after = write ? write.from + Math.round(write.frames * 0.85) - 6 : 0;
  const logo = useEnter(0);
  const head = useEnter(after + 6);
  const cta = useEnter(after + 14, 12);
  const tail = useEnter(after + 22);
  const pulse = 1 + 0.025 * Math.max(0, Math.sin(((frame - after - 30) / 30) * Math.PI));
  const cased = theme.fonts.heading.uppercase ? scene.cta.toLocaleUpperCase(lang) : scene.cta;
  return (
    <SafeBox valign={scene.valign} style={{ alignItems: "center", gap: 56 }}>
      {scene.logo && theme.logo && (reveal && write ? (
        <WrittenLogo src={asset(theme.logo)} reveal={reveal} progress={(frame - write.from) / write.frames} {...logoBox(reveal.size)} />
      ) : (
        <Img src={asset(theme.logo)} style={{ maxWidth: LOGO.width, maxHeight: LOGO.height, objectFit: "contain", opacity: logo, transform: `scale(${0.85 + 0.15 * logo})` }} />
      ))}
      {title && <Lines layout={title} role="heading" color={text} align="center" style={rise(head, 40)} />}
      <div style={{
        padding: `${Math.round(ctaSize * 0.5)}px ${Math.round(ctaSize * 0.9)}px`, borderRadius: 999, background: accent, color: accent_text,
        fontFamily: '"compose-heading", sans-serif', fontWeight: theme.fonts.heading.weight, fontStretch: theme.fonts.heading.stretch,
        letterSpacing: `${theme.fonts.heading.letter_spacing}em`, fontSize: ctaSize, lineHeight: 1.1, whiteSpace: "nowrap",
        opacity: Math.min(1, cta * 2), transform: `scale(${(0.6 + 0.4 * cta) * pulse})`,
        boxShadow: `0 20px 60px ${alpha(accent, 0.35)}`,
      }}>
        {cased}
      </div>
      {detail && <Lines layout={detail} role="body" color={muted} align="center" style={rise(tail, 30)} />}
    </SafeBox>
  );
};
