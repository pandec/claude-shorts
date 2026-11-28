import { Composition } from "remotion";
import { ShortVideo } from "./ShortVideo";
import { ComposeVideo } from "./compose/ComposeVideo";
import { ComposeVideoPropsSchema, type ComposeVideoProps } from "./compose/types";
import { HEIGHT, WIDTH } from "./styles/layout";
import { ShortVideoPropsSchema } from "./types";

/** Studio placeholder; real props come from compose_storyboard.py prepare. */
const composeDefaults: ComposeVideoProps = {
  version: 1,
  id: 1,
  name: "Placeholder",
  lang: "pl",
  fps: 30,
  durationInFrames: 90,
  progressBar: true,
  assetBase: "",
  theme: {
    name: "Placeholder",
    colors: { background: "#101114", surface: "#1c1e24", text: "#f4f4f1", muted: "#a8abb4", accent: "#ffb000", accent_text: "#101114" },
    fonts: {
      heading: { family: "", faces: [], weight: 700, stretch: "100%", uppercase: false, letter_spacing: 0, line_height: 1.05 },
      body: { family: "", faces: [], weight: 400, stretch: "100%", uppercase: false, letter_spacing: 0, line_height: 1.3 },
    },
    logo: null,
    logo_reveal: null,
    background: "glow",
    radius: 28,
  },
  scenes: [{
    type: "title", title: "Zażółć *gęślą* jaźń", duration: 3, valign: "center",
    transition: { type: "none", duration: 0, frames: 0 }, from: 0, length: 90, frames: 90,
  }],
};

export const Root: React.FC = () => {
  return (
    <>
      <Composition
        id="ShortVideo"
        component={ShortVideo}
        width={WIDTH}
        height={HEIGHT}
        fps={30}
        durationInFrames={30 * 30}
        schema={ShortVideoPropsSchema}
        defaultProps={{
          clipSrc: "",
          sourceWidth: 1920,
          sourceHeight: 1080,
          layout: "fill" as const,
          crop: { x: 656, y: 0, w: 608, h: 1080 },
          cropKeyframes: [],
          cropMode: "pan" as const,
          punchIns: [],
          punchZoom: 1.08,
          broll: [],
          panels: [],
          background: "blur" as const,
          captions: [],
          captionStyle: "bold" as const,
          hookLine1: "",
          hookLine2: "",
          showProgressBar: true,
          durationInSeconds: 30,
          fps: 30,
        }}
        calculateMetadata={({ props }) => {
          const fps = props.fps ?? 30;
          return {
            durationInFrames: Math.max(1, Math.round(props.durationInSeconds * fps)),
            fps,
            width: WIDTH,
            height: HEIGHT,
          };
        }}
      />
      <Composition
        id="ComposeVideo"
        component={ComposeVideo}
        width={WIDTH}
        height={HEIGHT}
        fps={30}
        durationInFrames={90}
        schema={ComposeVideoPropsSchema}
        defaultProps={composeDefaults}
        calculateMetadata={({ props }) => ({
          durationInFrames: props.durationInFrames,
          fps: props.fps,
          width: WIDTH,
          height: HEIGHT,
        })}
      />
    </>
  );
};
