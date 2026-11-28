import { useMemo } from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import type { Caption } from "../types";

type CaptionPage = {
  text: string;
  startMs: number;
  endMs: number;
  tokens: {text: string; fromMs: number; toMs: number}[];
};

export function captionPages(captions: Caption[], combineMs: number) {
  const pages: CaptionPage[] = [];
  for (const c of captions) {
    let page = pages[pages.length - 1];
    if (!page || c.startMs - page.startMs >= combineMs || c.startMs - page.endMs >= 400) {
      page = {text: "", startMs: c.startMs, endMs: c.endMs, tokens: []};
      pages.push(page);
    }
    page.text += c.text;
    page.tokens.push({text: c.text, fromMs: c.startMs, toMs: c.endMs});
    page.endMs = Math.max(page.endMs, c.endMs);
  }
  return pages.map((page, index) => ({
    ...page,
    endMs: Math.min(page.endMs + 120, pages[index + 1]?.startMs ?? Infinity),
  }));
}

export const useCaptionPages = (captions: Caption[], combineMs = 800) =>
  useMemo(() => ({
    pages: captionPages(captions, combineMs),
    emphasised: new Set(captions.filter((c) => c.emphasis).map((c) => c.startMs)),
  }), [captions, combineMs]);

/**
 * The caption page visible on the current frame, plus timing helpers shared by
 * every caption style.
 */
export const useCurrentCaptionPage = (captions: Caption[], combineMs: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentTimeMs = (frame / fps) * 1000;
  const { pages, emphasised } = useCaptionPages(captions, combineMs);

  const pageIndex = pages.findIndex(
    (p) => currentTimeMs >= p.startMs && currentTimeMs < p.endMs
  );
  const page = pageIndex === -1 ? null : pages[pageIndex];
  const pageFrame = page ? frame - Math.floor((page.startMs / 1000) * fps) : 0;

  return { page, pageIndex, pageFrame, currentTimeMs, emphasised, fps };
};
