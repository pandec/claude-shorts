# Platform Export Specifications

Encoding specs for each target platform, optimized for quality and upload compatibility.

## YouTube Shorts

| Property | Value |
|----------|-------|
| Resolution | 1080x1920 |
| Aspect Ratio | 9:16 |
| Max Duration | 3 minutes |
| Video Codec | H.264 (AVC) |
| Profile | High |
| Level | 4.2 |
| Bitrate | 12 Mbps (target) |
| Max Bitrate | 14 Mbps |
| Buffer Size | 24 Mbps |
| Audio Codec | AAC |
| Audio Bitrate | 192 kbps |
| Sample Rate | 48 kHz |
| Container | MP4 |
| Pixel Format | yuv420p |
| Max File Size | 256 MB |

**FFmpeg (CPU)**:
```bash
ffmpeg -y -i input.mp4 \
    -c:v libx264 -preset slow \
    -b:v 12M -maxrate 14M -bufsize 24M \
    -profile:v high -level 4.2 \
    -af loudnorm=I=-14:TP=-1:LRA=11 \
    -c:a aac -b:a 192k -ar 48000 \
    -pix_fmt yuv420p -movflags +faststart \
    output_yt.mp4
```

**FFmpeg (NVENC)**:
```bash
ffmpeg -y -i input.mp4 \
    -c:v h264_nvenc -preset p5 -tune hq \
    -b:v 12M -maxrate 14M -bufsize 24M \
    -profile:v high -level 4.2 \
    -af loudnorm=I=-14:TP=-1:LRA=11 \
    -c:a aac -b:a 192k -ar 48000 \
    -pix_fmt yuv420p -movflags +faststart \
    output_yt.mp4
```

## TikTok

| Property | Value |
|----------|-------|
| Resolution | 1080x1920 |
| Aspect Ratio | 9:16 |
| Max Duration | 10 minutes (varies by account and region) |
| Video Codec | H.264 (AVC) |
| Bitrate Mode | CRF 18 (quality-based) |
| Max Bitrate | 10 Mbps |
| Buffer Size | 20 Mbps |
| Audio Codec | AAC |
| Audio Bitrate | 128 kbps |
| Sample Rate | 44.1 kHz |
| Container | MP4 |
| Pixel Format | yuv420p |
| Max File Size | 287 MB |

**FFmpeg (CPU)**:
```bash
ffmpeg -y -i input.mp4 \
    -c:v libx264 -preset slow -crf 18 \
    -maxrate 10M -bufsize 20M \
    -af loudnorm=I=-14:TP=-1:LRA=11 \
    -c:a aac -b:a 128k -ar 44100 \
    -pix_fmt yuv420p -movflags +faststart \
    output_tt.mp4
```

**FFmpeg (NVENC)**:
```bash
ffmpeg -y -i input.mp4 \
    -c:v h264_nvenc -preset p5 -tune hq \
    -cq 18 -maxrate 10M -bufsize 20M \
    -af loudnorm=I=-14:TP=-1:LRA=11 \
    -c:a aac -b:a 128k -ar 44100 \
    -pix_fmt yuv420p -movflags +faststart \
    output_tt.mp4
```

## Instagram Reels

| Property | Value |
|----------|-------|
| Resolution | 1080x1920 |
| Aspect Ratio | 9:16 |
| Max Duration | 3 minutes or more (varies by account) |
| Video Codec | H.264 (AVC) |
| Profile | High |
| Level | 4.2 |
| Bitrate | 4.5 Mbps (target) |
| Max Bitrate | 5 Mbps |
| Buffer Size | 10 Mbps |
| Audio Codec | AAC |
| Audio Bitrate | 128 kbps |
| Sample Rate | 44.1 kHz |
| Container | MP4 |
| Pixel Format | yuv420p |
| Max File Size | 250 MB |

**FFmpeg (CPU)**:
```bash
ffmpeg -y -i input.mp4 \
    -c:v libx264 -preset slow \
    -b:v 4500k -maxrate 5000k -bufsize 10M \
    -profile:v high -level 4.2 \
    -af loudnorm=I=-14:TP=-1:LRA=11 \
    -c:a aac -b:a 128k -ar 44100 \
    -pix_fmt yuv420p -movflags +faststart \
    output_ig.mp4
```

## Safe Zones

All platforms have UI overlays that consume screen space. Values below are the median of 10+ community-measured sources at 1080x1920 (no platform publishes official pixel specs). Bottom margins vary with caption/description length — values reflect typical organic content.

| Zone | TikTok | YouTube Shorts | Instagram Reels | Universal |
|------|--------|----------------|-----------------|-----------|
| Top | 150px | 150px | 210px | 210px |
| Bottom | 320px | 350px | 340px | 450px |
| Left | 60px | 60px | 40px | 60px |
| Right | 120px | 150px | 100px | 150px |
| Safe Area | 900x1450px | 870x1420px | 940x1370px | 870x1260px |

The renderer uses a single universal layout (`remotion/src/styles/layout.ts`): hook text starts 220px from the top, captions sit 440px above the bottom edge and stay 110px clear of the right-hand button column.

## Clip Length

All three platforms accept vertical clips of at least 3 minutes, so the pipeline allows up to 180 seconds (`snap_boundaries.py --max-duration`, `validate.sh --max-duration`). Limits change and vary by account; check the app if a longer upload is rejected. Shorter still tends to perform better: the default candidate length is 20-60 seconds, and `15-35` is a preset for one-idea clips. Both apply to the final length, after jump cuts.

## Audio Normalization

All exports normalize audio to -14 LUFS (EBU R128) using FFmpeg's `loudnorm` filter in two passes:

1. **Measure** the rendered short: `loudnorm=I=-14:TP=-1:LRA=11:print_format=json`
2. **Apply** with the measured values and `linear=true`, so the whole clip gets one constant gain instead of the pumping that single-pass (dynamic) mode can cause. (loudnorm itself falls back to dynamic mode when the clip's loudness range is wider than `LRA` or the gain would break the true-peak limit.)
3. **Limit** the peaks at -1.5 dBFS at the delivery sample rate: `aresample=48000,alimiter=limit=0.8414:attack=10:release=200:level=0` (44.1 kHz for TikTok and Instagram). AAC encoding adds up to about 1 dB of overshoot; without the limiter, music beds reached -0.3 dBTP. Limiting at loudnorm's 192 kHz output does not work: the resampler rebuilds the peaks.

- `I=-14` — integrated loudness target (-14 LUFS, YouTube/streaming standard)
- `TP=-1` — true peak max (-1 dBFS headroom, prevents clipping)
- `LRA=11` — loudness range (dynamic variation allowed)

The FFmpeg commands above show the single-pass form for brevity; `export.sh` substitutes the measured two-pass filter and adds the limiter.

`validate.sh` measures every export again (EBU R128 integrated loudness and true peak, `ebur128=peak=true`). AAC encoding moves the values slightly, so it warns only when loudness is more than 1.5 LU from -14 LUFS or the true peak is above -0.5 dBTP. It fails a file whose audio is silent (a warning with `--allow-silent`, for composed reels without music) or whose audio and video streams differ in length by more than 0.3 s.

## NVENC Encoding Notes

For NVIDIA GPUs with NVENC support (GTX 1650+, RTX series):
- `h264_nvenc -preset p5 -tune hq` provides best quality
- 5-10x faster than CPU `-preset slow`
- Quality is comparable to CPU at same bitrate
- `-preset p7` for maximum quality (slower but still faster than CPU)
- `export.sh` runs a tiny test encode to confirm NVENC really works (an encoder being listed is not enough) and falls back to libx264 if a GPU encode fails; `--cpu` forces CPU encoding
