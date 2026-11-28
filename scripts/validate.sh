#!/usr/bin/env bash
# Post-export validation for shorts.
# Usage: bash scripts/validate.sh --output-dir DIR [--max-duration SECONDS] [--report FILE] [--allow-silent]
#   --report        also write the JSON to FILE (read by review_page.py)
#   --allow-silent  a silent audio track is a warning, not a failure (composed
#                   reels without music; a track must still be present)
# Output: JSON with pass/fail per file, issues[] (fail), warnings[] (check by
# ear), loudness, and a summary.
set -uo pipefail
# Decimal points in ffmpeg/awk output and arithmetic, whatever the user's locale.
export LC_ALL=C

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib.sh
source "$SCRIPT_DIR/lib.sh"

OUTPUT_DIR=""
REPORT=""
ALLOW_SILENT="false"
MIN_DURATION=3
# 180 s is accepted by YouTube Shorts, Instagram Reels and TikTok alike.
MAX_DURATION=180

while [[ $# -gt 0 ]]; do
    case "$1" in
        --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
        --max-duration) MAX_DURATION="$2"; shift 2 ;;
        --report) REPORT="$2"; shift 2 ;;
        --allow-silent) ALLOW_SILENT="true"; shift ;;
        *) echo "Unknown option: $1" >&2; exit 1 ;;
    esac
done

if [ -z "$OUTPUT_DIR" ]; then
    jq -n '{pass:false, error:"Usage: validate.sh --output-dir DIR [--max-duration SECONDS] [--report FILE] [--allow-silent]"}'; exit 1
fi
if [ ! -d "$OUTPUT_DIR" ]; then
    jq -n --arg d "$OUTPUT_DIR" '{pass:false, error:("Output directory not found: " + $d)}'; exit 1
fi

# Loudness target of export.sh (-14 LUFS, -1 dBTP). AAC encoding moves the
# measured values a little, so only larger deviations are flagged.
TARGET_LUFS=-14
LUFS_TOLERANCE=1.5
MAX_TRUE_PEAK=-0.5
# Audio and video stream lengths may differ by AAC padding; more is a sync or
# truncation problem.
MAX_STREAM_GAP=0.3

# Upload size limits (bytes)
LIMIT_YT=$((256 * 1024 * 1024))
LIMIT_TT=$((287 * 1024 * 1024))
LIMIT_IG=$((250 * 1024 * 1024))

RESULTS='[]'
TOTAL=0
FAILED=0

for file in "$OUTPUT_DIR"/short_*.mp4; do
    [ -f "$file" ] || continue
    case "$file" in *.partial.mp4) continue ;; esac
    TOTAL=$((TOTAL + 1))
    ISSUES=()
    WARNINGS=()
    lufs=""; true_peak=""
    name="$(basename "$file")"

    probe="$(ffprobe -v error -print_format json -show_format -show_streams "$file" 2>/dev/null)" || probe='{}'
    jq -e 'type == "object"' >/dev/null 2>&1 <<<"$probe" || probe='{}'
    read -r width height vcodec acodec duration vdur adur < <(jq -r '
        ([.streams[]? | select(.codec_type=="video")][0] // {}) as $v
        | ([.streams[]? | select(.codec_type=="audio")][0] // {}) as $a
        | "\($v.width // 0) \($v.height // 0) \($v.codec_name // "none") \($a.codec_name // "none") \(.format.duration // 0) \($v.duration // "none") \($a.duration // "none")"
    ' <<<"$probe")

    if [ "$vcodec" = "none" ]; then
        ISSUES+=("File is not playable or has no video stream")
    else
        if [ "$width" != "1080" ] || [ "$height" != "1920" ]; then
            ISSUES+=("Resolution is ${width}x${height}, expected 1080x1920")
        fi
        if [ "$vcodec" != "h264" ]; then
            ISSUES+=("Video codec is ${vcodec}, expected h264")
        fi
    fi

    if [ "$acodec" = "none" ]; then
        ISSUES+=("No audio track found")
    else
        # EBU R128 summary: integrated loudness (I) and true peak.
        read -r lufs true_peak < <(ffmpeg -nostdin -hide_banner -nostats -i "$file" -vn \
            -af ebur128=peak=true -f null - 2>&1 \
            | awk '/Summary:/ {s = 1} s && $1 == "I:" {i = $2} s && $1 == "Peak:" {p = $2}
                   END {print (i == "" ? "none" : i), (p == "" ? "none" : p)}')
        if ! awk -v v="$lufs" 'BEGIN {exit !(v ~ /^-?[0-9.]+$/)}'; then
            ISSUES+=("Audio loudness could not be measured")
            lufs=""; true_peak=""
        elif awk -v v="$lufs" 'BEGIN {exit !(v <= -60)}'; then
            if [ "$ALLOW_SILENT" = "true" ]; then
                WARNINGS+=("Audio is silent (${lufs} LUFS); allowed by --allow-silent")
            else
                ISSUES+=("Audio appears silent (${lufs} LUFS)")
            fi
        else
            if awk -v v="$lufs" -v t="$TARGET_LUFS" -v tol="$LUFS_TOLERANCE" \
                'BEGIN {d = v - t; exit !(d > tol || d < -tol)}'; then
                WARNINGS+=("Loudness ${lufs} LUFS is off the ${TARGET_LUFS} LUFS target by more than ${LUFS_TOLERANCE} LU")
            fi
            if awk -v p="$true_peak" -v m="$MAX_TRUE_PEAK" 'BEGIN {exit !(p ~ /^-?[0-9.]+$/ && p > m)}'; then
                WARNINGS+=("True peak ${true_peak} dBTP is above ${MAX_TRUE_PEAK} dBTP (target -1): may clip after platform transcoding")
            fi
        fi
        awk -v p="$true_peak" 'BEGIN {exit !(p ~ /^-?[0-9.]+$/)}' || true_peak=""
    fi

    if [ "$vcodec" != "none" ] && [ "$acodec" != "none" ] && [ "$vdur" != "none" ] && [ "$adur" != "none" ] \
        && awk -v a="$adur" -v v="$vdur" -v m="$MAX_STREAM_GAP" 'BEGIN {d = a - v; exit !(d > m || d < -m)}'; then
        ISSUES+=("Audio is $(awk -v a="$adur" 'BEGIN {printf "%.2f", a}')s but video is $(awk -v v="$vdur" 'BEGIN {printf "%.2f", v}')s: out of sync or truncated")
    fi

    if awk -v d="$duration" -v lo="$MIN_DURATION" -v hi="$MAX_DURATION" 'BEGIN {exit !(d < lo || d > hi + 0.5)}'; then
        ISSUES+=("Duration $(awk -v d="$duration" 'BEGIN {printf "%.1f", d}')s is outside ${MIN_DURATION}-${MAX_DURATION}s")
    fi

    file_size="$(shorts_file_size "$file")"
    platform="unknown"; limit=0
    case "$name" in
        *_yt.mp4) platform="youtube"; limit=$LIMIT_YT ;;
        *_tt.mp4) platform="tiktok"; limit=$LIMIT_TT ;;
        *_ig.mp4) platform="instagram"; limit=$LIMIT_IG ;;
    esac
    if [ "$limit" -gt 0 ] && [ "$file_size" -gt "$limit" ]; then
        ISSUES+=("File size $((file_size / 1048576))MB exceeds ${platform} limit of $((limit / 1048576))MB")
    fi

    if [ ${#ISSUES[@]} -eq 0 ]; then
        issues_json='[]'
    else
        FAILED=$((FAILED + 1))
        issues_json="$(printf '%s\n' "${ISSUES[@]}" | jq -R . | jq -s .)"
    fi
    if [ ${#WARNINGS[@]} -eq 0 ]; then
        warnings_json='[]'
    else
        warnings_json="$(printf '%s\n' "${WARNINGS[@]}" | jq -R . | jq -s .)"
    fi

    RESULTS="$(jq -c --arg file "$name" --arg platform "$platform" --arg dur "$duration" \
        --arg size "$file_size" --arg lufs "$lufs" --arg tp "$true_peak" \
        --argjson issues "$issues_json" --argjson warnings "$warnings_json" \
        '. + [{file: $file, platform: $platform, pass: ($issues | length == 0),
               duration_sec: ($dur | tonumber | . * 10 | round / 10),
               size_mb: ($size | tonumber / 1048576 | . * 10 | round / 10),
               integrated_lufs: (if $lufs == "" then null else ($lufs | tonumber) end),
               true_peak_dbtp: (if $tp == "" then null else ($tp | tonumber) end),
               issues: $issues, warnings: $warnings}]' <<<"$RESULTS")"
done

if [ "$TOTAL" -eq 0 ]; then
    jq -n '{pass:false, error:"No short_*.mp4 files found in output directory"}'; exit 1
fi

SUMMARY="$(jq -n --argjson total "$TOTAL" --argjson failed "$FAILED" --argjson files "$RESULTS" \
    '{action: "validate", pass: ($failed == 0), total: $total, passed: ($total - $failed),
      failed: $failed, warned: ([$files[] | select(.warnings | length > 0)] | length), files: $files}')"
echo "$SUMMARY"
if [ -n "$REPORT" ]; then
    printf '%s\n' "$SUMMARY" > "$REPORT" || echo "validate: cannot write report $REPORT" >&2
fi

[ "$FAILED" -eq 0 ]
