import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useDelayRender } from "remotion";
import type { LogoReveal } from "./types";

/** Each stroke starts when the one before is this far from its end. */
const OVERLAP = 0.1;
/** Extra pen time per stroke, in px of path, so short strokes do not flash by. */
const PAD = 60;
/** Share of the reveal the wipes take, after the strokes. */
const WIPE_SHARE = 0.2;

type Point = [number, number, number];
const ease = (u: number) => 0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, u)));
const strokeLength = (points: Point[]) =>
  points.slice(1).reduce((sum, p, i) => sum + Math.hypot(p[0] - points[i][0], p[1] - points[i][1]), 0);

/**
 * Start and duration of every stroke as fractions of the reveal: pen time is
 * proportional to path length, and each stroke overlaps the next a little.
 */
function schedule(reveal: LogoReveal) {
  const lengths = reveal.strokes.map(strokeLength);
  const weights = lengths.map((l) => l + PAD);
  const starts: number[] = [];
  let t = 0;
  weights.forEach((w, i) => { starts.push(t); t += i < weights.length - 1 ? w * (1 - OVERLAP) : w; });
  const share = reveal.wipes.length ? 1 - WIPE_SHARE : 1;
  return lengths.map((length, i) => ({ length, start: (starts[i] / t) * share, span: (weights[i] / t) * share }));
}

/**
 * The theme logo written on by a pen: every stroke of `reveal` uncovers the
 * logo along its centreline (round discs of the point radius), in order and
 * eased like handwriting; then the wipes uncover the rest left to right. At
 * progress 1 the logo is drawn whole, so the end frame equals the logo file.
 * Drawn on a canvas, which paints synchronously once the image is decoded.
 */
export const WrittenLogo: React.FC<{ src: string; reveal: LogoReveal; progress: number; width: number; height: number }> = ({ src, reveal, progress, width, height }) => {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  const { delayRender, continueRender, cancelRender } = useDelayRender();
  const plan = useMemo(() => schedule(reveal), [reveal]);
  const [logoWidth, logoHeight] = reveal.size;

  useEffect(() => {
    const handle = delayRender(`Load logo ${src}`);
    let active = true;
    const img = new Image();
    img.src = src;
    img.decode().then(() => {
      if (!active) return;
      setImage(img);
      continueRender(handle);
    }).catch((error) => { if (active) cancelRender(error); });
    return () => { active = false; continueRender(handle); };
  }, [src, delayRender, continueRender, cancelRender]);

  useLayoutEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx || !image) return;
    // Drawn at display size in logo coordinates, smoothed like an <img>.
    ctx.setTransform(width / logoWidth, 0, 0, height / logoHeight, 0, 0);
    ctx.imageSmoothingQuality = "high";
    ctx.globalCompositeOperation = "source-over";
    ctx.clearRect(0, 0, logoWidth, logoHeight);
    if (progress >= 1) {
      ctx.drawImage(image, 0, 0, logoWidth, logoHeight);
      return;
    }
    if (progress <= 0) return;
    ctx.strokeStyle = ctx.fillStyle = "#fff";
    ctx.lineCap = "round";
    reveal.strokes.forEach((points, i) => {
      const { length, start, span } = plan[i];
      let left = ease((progress - start) / span) * length;
      for (let k = 1; k < points.length && left > 0; k++) {
        const [ax, ay, ar] = points[k - 1];
        let [bx, by] = points[k];
        const segment = Math.hypot(bx - ax, by - ay);
        if (left < segment) {
          bx = ax + ((bx - ax) * left) / segment;
          by = ay + ((by - ay) * left) / segment;
        }
        left -= segment;
        ctx.lineWidth = ar + points[k][2];
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(bx, by);
        ctx.stroke();
      }
    });
    const wipe = ease((progress - (1 - WIPE_SHARE)) / WIPE_SHARE);
    if (reveal.wipes.length && wipe > 0) reveal.wipes.forEach(([x, y, w, h]) => ctx.fillRect(x, y, w * wipe, h));
    ctx.globalCompositeOperation = "source-in";
    ctx.drawImage(image, 0, 0, logoWidth, logoHeight);
  }, [image, progress, reveal, plan, width, height, logoWidth, logoHeight]);

  return <canvas ref={canvas} width={width} height={height} />;
};
