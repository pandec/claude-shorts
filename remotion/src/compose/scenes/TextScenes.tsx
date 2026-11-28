import { Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { BOX, Lines, SafeBox, enterAt, rise, useCompose, useEnter, useFit } from "../theme";
import type { SceneOf } from "../types";

const KICKER = { letter_spacing: 0.14, uppercase: true };

export const TitleScene: React.FC<{ scene: SceneOf<"title"> }> = ({ scene }) => {
  const { theme } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { accent, text, muted } = theme.colors;
  const title = fit(scene.title, "heading", { width: BOX.width, maxSize: 150, maxLines: 5, balance: true });
  const kicker = scene.kicker && fit(scene.kicker, "body", { width: BOX.width - 100, maxSize: 40, maxLines: 2 }, KICKER);
  const subtitle = scene.subtitle && fit(scene.subtitle, "body", { width: BOX.width, maxSize: 52, maxLines: 4 });
  const bar = useEnter(0);
  const sub = useEnter(8 + title.words * 2);
  return (
    <SafeBox valign={scene.valign} style={{ gap: 48 }}>
      {kicker && (
        <div style={{ display: "flex", alignItems: "center", gap: 28, ...rise(bar, 24) }}>
          <div style={{ width: 72 * bar, height: 8, background: accent, flexShrink: 0 }} />
          <Lines layout={kicker} role="body" color={accent} patch={KICKER} />
        </div>
      )}
      <Lines layout={title} role="heading" color={text}
        wordStyle={(w) => rise(enterAt(frame, fps, 4 + w.index * 2), 90)} />
      {subtitle && <Lines layout={subtitle} role="body" color={muted} style={rise(sub, 40)} />}
    </SafeBox>
  );
};

/** Word-by-word reveal over the first two thirds of the scene. */
export const KineticScene: React.FC<{ scene: SceneOf<"kinetic"> }> = ({ scene }) => {
  const { theme } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const layout = fit(scene.text, "heading", { width: BOX.width, maxSize: 132, maxLines: 7, balance: true });
  const step = Math.max(3, Math.min(10, Math.floor((scene.length * 0.65) / Math.max(1, layout.words))));
  return (
    <SafeBox valign={scene.valign}>
      <Lines layout={layout} role="heading" color={theme.colors.text}
        wordStyle={(w) => {
          const p = enterAt(frame, fps, 2 + w.index * step, 14);
          return {
            opacity: interpolate(p, [0, 0.3], [0, 1], { extrapolateRight: "clamp" }),
            transform: `translateY(${(1 - p) * 50}px) scale(${0.7 + 0.3 * p})`,
            transformOrigin: "left bottom",
          };
        }} />
    </SafeBox>
  );
};

export const StatScene: React.FC<{ scene: SceneOf<"stat"> }> = ({ scene }) => {
  const { theme, lang } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { accent, text, muted } = theme.colors;
  const format = new Intl.NumberFormat(lang, { minimumFractionDigits: scene.decimals, maximumFractionDigits: scene.decimals });
  const show = (n: number) => `${scene.prefix ?? ""}${format.format(n)}${scene.suffix ?? ""}`;
  // Fit the widest string the counter will show, so its size never changes.
  const widest = [show(scene.value), show(scene.count_from)].sort((a, b) => b.length - a.length)[0];
  const number = fit(widest, "heading", { width: BOX.width, maxSize: 300, maxLines: 1 }, { uppercase: false });
  const label = scene.label && fit(scene.label, "heading", { width: BOX.width, maxSize: 76, maxLines: 3 });
  const caption = scene.caption && fit(scene.caption, "body", { width: BOX.width, maxSize: 44, maxLines: 4 });
  const countEnd = Math.max(12, Math.round(scene.length * 0.55));
  const value = interpolate(frame, [4, countEnd], [scene.count_from, scene.value], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic),
  });
  const appear = useEnter(0);
  const after = useEnter(countEnd - 6);
  const rounded = Math.round(value * 10 ** scene.decimals) / 10 ** scene.decimals;
  // The suffix is often a noun whose form fits only the final number
  // ("15 lat", but "1 rok", "2 lata"), so it appears when the count lands.
  const counts = scene.count_from !== scene.value;
  const tail = counts ? enterAt(frame, fps, countEnd) : 1;
  return (
    <SafeBox valign={scene.valign} style={{ gap: 36 }}>
      <div style={{ ...rise(appear, 60) }}>
        <Lines layout={{ ...number, lines: [[
          { text: `${scene.prefix ?? ""}${format.format(rounded)}`, accent: false, index: 0, join: "space" },
          ...(scene.suffix ? [{ text: scene.suffix, accent: false, index: 1, join: "none" as const }] : []),
        ]] }}
          role="heading" color={accent} patch={{ uppercase: false }} style={{ lineHeight: 1, whiteSpace: "pre" }}
          wordStyle={(w) => (w.index === 1 ? { opacity: tail, whiteSpace: "pre" } : { whiteSpace: "pre" })} />
      </div>
      <div style={{ height: 10, width: BOX.width * 0.4 * after, background: accent, borderRadius: 5 }} />
      {label && <Lines layout={label} role="heading" color={text} style={rise(after, 40)} />}
      {caption && <Lines layout={caption} role="body" color={muted} style={rise(enterAt(frame, fps, countEnd), 30)} />}
    </SafeBox>
  );
};

export const BulletsScene: React.FC<{ scene: SceneOf<"bullets"> }> = ({ scene }) => {
  const { theme } = useCompose();
  const fit = useFit();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { accent, text } = theme.colors;
  const title = scene.title && fit(scene.title, "heading", { width: BOX.width, maxSize: 100, maxLines: 3, balance: true });
  const itemWidth = BOX.width - 64;
  const maxSize = scene.items.length > 4 ? 52 : 60;
  // One size for every item: the smallest any of them needs.
  const size = Math.min(...scene.items.map((item) => fit(item, "body", { width: itemWidth, maxSize, maxLines: 3 }).size));
  const items = scene.items.map((item) => fit(item, "body", { width: itemWidth, maxSize: size, maxLines: 3 }));
  const start = title ? 10 : 2;
  const step = Math.max(6, Math.min(20, Math.floor((scene.length * 0.5) / scene.items.length)));
  const head = useEnter(0);
  return (
    <SafeBox valign={scene.valign} style={{ gap: 44 }}>
      {title && <Lines layout={title} role="heading" color={text} style={rise(head, 50)} />}
      <div style={{ display: "flex", flexDirection: "column", gap: size * 0.75 }}>
        {items.map((layout, i) => {
          const p = enterAt(frame, fps, start + i * step);
          return (
            <div key={i} style={{ display: "flex", gap: 34, alignItems: "flex-start", opacity: p, transform: `translateX(${(1 - p) * 80}px)` }}>
              <div style={{ width: 30, height: 30, marginTop: size * layout.lineHeight / 2 - 15, flexShrink: 0, background: accent, borderRadius: 6, transform: `scale(${p})` }} />
              <Lines layout={layout} role="body" color={text} />
            </div>
          );
        })}
      </div>
    </SafeBox>
  );
};

export const QuoteScene: React.FC<{ scene: SceneOf<"quote"> }> = ({ scene }) => {
  const { theme } = useCompose();
  const fit = useFit();
  const { accent, text, muted } = theme.colors;
  const quote = fit(scene.text, "body", { width: BOX.width, maxSize: 76, maxLines: 8 }, { uppercase: false });
  const author = fit(`— ${scene.author}`, "heading", { width: BOX.width, maxSize: 48, maxLines: 2 });
  const source = scene.source && fit(scene.source, "body", { width: BOX.width, maxSize: 36, maxLines: 2 });
  const mark = useEnter(0, 14);
  const body = useEnter(6);
  const sign = useEnter(18);
  return (
    <SafeBox valign={scene.valign} style={{ gap: 32 }}>
      <div style={{ ...rise(mark, 20), fontFamily: '"compose-heading", serif', fontWeight: 800, fontSize: 280, lineHeight: 0.7, height: 150, color: accent }}>
        “
      </div>
      <Lines layout={quote} role="body" color={text} patch={{ uppercase: false }} style={rise(body, 40)} />
      <div style={{ display: "flex", flexDirection: "column", gap: 8, ...rise(sign, 30) }}>
        <Lines layout={author} role="heading" color={accent} />
        {source && <Lines layout={source} role="body" color={muted} />}
      </div>
    </SafeBox>
  );
};
