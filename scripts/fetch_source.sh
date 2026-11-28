#!/usr/bin/env bash
# Download a source video from a URL with yt-dlp, to a safe file name.
#
# The file is named after the video ID (yt-<id>.mp4), never the title: titles
# are chosen by whoever uploaded the video and can contain shell syntax. The
# title, channel and URL are returned as metadata instead (for WORK/source.json
# and the source credit in the upload copy).
#
# Usage: bash scripts/fetch_source.sh URL [--dir DIR]
#   --dir  download directory (default: <work root>/downloads)
# Output: JSON {pass, input, source: {url, title, channel, video_id, duration, extractor}}
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib.sh
source "$SCRIPT_DIR/lib.sh"

fail() {
    jq -n --arg e "$1" '{pass:false, error:$e}'
    exit 1
}

URL=""
DIR=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dir) DIR="${2:-}"; shift 2 ;;
        http://*|https://*) URL="$1"; shift ;;
        *) fail "Unknown argument (the URL must start with http:// or https://): $1" ;;
    esac
done
[ -n "$URL" ] || fail "Usage: fetch_source.sh URL [--dir DIR]"
command -v yt-dlp &>/dev/null || fail "yt-dlp not found — $(shorts_install_hint yt-dlp)"
[ -n "$DIR" ] || DIR="$(shorts_tmp_root)/downloads"
mkdir -p "$DIR" || fail "Cannot create download directory: $DIR"

# -S prefers H.264 up to 1080p: AV1/VP9 in MP4 is slower to decode and less
# portable for the stream-copied clips. --no-playlist keeps a watch?v=…&list=…
# URL to the one video.
info="$(yt-dlp --no-playlist --restrict-filenames --no-progress \
    -f "bv*[height<=1080]+ba/b" -S "vcodec:h264,res:1080,acodec:aac" \
    --merge-output-format mp4 -P "$DIR" -o "yt-%(id)s.%(ext)s" \
    --print "after_move:%(.{id,title,channel,uploader,webpage_url,duration,extractor_key,filepath})j" \
    -- "$URL" 2>"$DIR/.fetch.log" | tail -1)"

if ! jq -e '.filepath' >/dev/null 2>&1 <<<"$info"; then
    fail "Download failed: $(tail -3 "$DIR/.fetch.log" 2>/dev/null | tr '\n' ' ')"
fi

jq --arg url "$URL" '{
    pass: (.filepath | length > 0),
    input: .filepath,
    source: {
      url: (.webpage_url // $url),
      title: (.title // null),
      channel: (.channel // .uploader // null),
      video_id: (.id // null),
      duration: (.duration // null),
      extractor: (.extractor_key // null)
    }
  }' <<<"$info"
