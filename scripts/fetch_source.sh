#!/usr/bin/env bash
# Download a source video from a URL with yt-dlp, to a safe file name.
#
# The file is named after the video ID (yt-<id>.mp4), never the title: titles
# are chosen by whoever uploaded the video and can contain shell syntax. The
# title, channel and URL are returned as metadata instead (for WORK/source.json
# and the source credit in the upload copy).
#
# A playlist or channel URL downloads only its first video; `note` then says so.
#
# Usage: bash scripts/fetch_source.sh URL [--dir DIR]
#   --dir  download directory (default: <work root>/downloads)
# Output: JSON {pass, input, source: {url, title, channel, video_id, duration, extractor}, note?}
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
        --dir) [ $# -ge 2 ] || fail "--dir needs a directory"; DIR="$2"; shift 2 ;;
        http://*|https://*) URL="$1"; shift ;;
        *) fail "Unknown argument (the URL must start with http:// or https://): $1" ;;
    esac
done
[ -n "$URL" ] || fail "Usage: fetch_source.sh URL [--dir DIR]"
command -v yt-dlp &>/dev/null || fail "yt-dlp not found — $(shorts_install_hint yt-dlp)"
if [ -n "$DIR" ]; then
    mkdir -p "$DIR" || fail "Cannot create download directory: $DIR"
else
    # The default directory carries the work marker so `uninstall.sh --all`
    # also removes it under a custom SHORTS_TMP.
    DIR="$(shorts_tmp_root)/downloads"
    mkdir -p "$DIR" && touch "$DIR/$SHORTS_WORK_MARKER" || fail "Cannot create download directory: $DIR"
fi

# -S prefers H.264 up to 1080p: AV1/VP9 in MP4 is slower to decode and less
# portable for the stream-copied clips. --no-playlist keeps a watch?v=…&list=…
# URL to the one video; --playlist-items 1 and --max-downloads 1 stop a
# playlist or channel URL after its first video.
info="$(yt-dlp --no-playlist --playlist-items 1 --max-downloads 1 \
    --restrict-filenames --no-progress \
    -f "bv*[height<=1080]+ba/b" -S "vcodec:h264,res:1080,acodec:aac" \
    --merge-output-format mp4 -P "$DIR" -o "yt-%(id)s.%(ext)s" \
    --print "after_move:%(.{id,title,channel,uploader,webpage_url,duration,extractor_key,playlist_id,filepath})j" \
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
  } + if .playlist_id then
    {note: "The URL is a playlist or channel; downloaded only its first video"}
  else {} end' <<<"$info"
