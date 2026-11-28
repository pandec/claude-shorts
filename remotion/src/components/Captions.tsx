import { useEffect, useState } from "react";
import { useDelayRender } from "remotion";
import { FONTS } from "../styles/fonts";
import type { Caption, CaptionStyleType, LayoutType } from "../types";
import { captionPlacement, SAFE } from "../styles/layout";
import { BoldCaptions } from "./BoldCaptions";
import { BounceCaptions } from "./BounceCaptions";
import { CleanCaptions } from "./CleanCaptions";

interface CaptionsProps {
  captions: Caption[];
  style: CaptionStyleType;
  layout: LayoutType;
}

/**
 * Positions the caption block inside the platform safe zone for the current
 * layout, then routes to the selected caption style.
 */
export const Captions: React.FC<CaptionsProps> = ({ captions, style, layout }) => {
  const font = style === "bold" ? FONTS.montserrat : style === "bounce" ? FONTS.bangers : FONTS.inter;
  const [loaded, setLoaded] = useState("");
  const {delayRender, continueRender, cancelRender} = useDelayRender();
  useEffect(() => {
    const handle = delayRender("Load caption font");
    let active = true;
    document.fonts.load(`${font.weight} 72px "${font.family}"`).then((faces) => {
      if (!active) return;
      if (!faces.length) throw new Error(`Missing caption font ${font.family}`);
      setLoaded(font.family);
      continueRender(handle);
    }).catch((error) => { if (active) cancelRender(error); });
    return () => { active = false; continueRender(handle); };
  }, [font, delayRender, continueRender, cancelRender]);
  if (!captions?.length || loaded !== font.family) return null;

  const Style =
    style === "bounce" ? BounceCaptions : style === "clean" ? CleanCaptions : BoldCaptions;

  return (
    <div
      style={{
        position: "absolute",
        left: SAFE.left + 20,
        right: SAFE.buttonColumn,
        display: "flex",
        justifyContent: "center",
        ...captionPlacement(layout),
      }}
    >
      <Style captions={captions} />
    </div>
  );
};
