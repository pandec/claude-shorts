#!/usr/bin/env bash
# Install dependencies for claude-shorts (Python venv + Remotion).
# Usage: bash setup.sh
#
# Environment:
#   SHORTS_VENV   Use/create the venv at this path (default: ~/.shorts-skill).
#                 Set it to ~/.video-skill to share claude-video's venv.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib.sh
source "$SCRIPT_DIR/scripts/lib.sh"

echo "=== claude-shorts dependency setup ==="
echo ""

# --- System dependencies -------------------------------------------------------

MISSING=()
command -v ffmpeg &>/dev/null || MISSING+=("ffmpeg")
command -v jq &>/dev/null || MISSING+=("jq")
command -v node &>/dev/null || MISSING+=("nodejs")
command -v bun &>/dev/null || MISSING+=("bun")

HAVE_UV=false
command -v uv &>/dev/null && HAVE_UV=true

# Python the venv is built from. With uv: 3.13, the version CI tests (uv
# downloads its own build if needed, which a Homebrew upgrade cannot remove).
# Without uv: the first Python >= 3.10, known-good versions first. The
# `python3` that ships with macOS (3.9) is too old.
UV_PYTHON="3.13"
PYTHON_BIN=""
for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" &>/dev/null \
        && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        PYTHON_BIN="$(command -v "$candidate")"
        break
    fi
done
# uv can download a suitable Python by itself, so it is enough on its own.
if [ -z "$PYTHON_BIN" ] && [ "$HAVE_UV" = false ]; then
    MISSING+=("python")
fi

if [ ${#MISSING[@]} -gt 0 ]; then
    echo "[System] Missing: ${MISSING[*]} (Python must be 3.10 or newer)"
    echo "[System] Install with: $(shorts_install_hint "${MISSING[@]}")"
    exit 1
fi
if [ "$HAVE_UV" = true ]; then
    PYTHON_DESC="$UV_PYTHON via uv"
else
    PYTHON_DESC="$PYTHON_BIN"
fi
echo "[System] ffmpeg, jq, node, bun present; Python: $PYTHON_DESC"

# --- Python virtual environment --------------------------------------------------

VENV="${SHORTS_VENV:-$HOME/.shorts-skill}"
[ "$VENV" = "$HOME/.video-skill" ] && echo "[Python] Using the shared venv at ~/.video-skill"

if [ ! -x "$VENV/bin/python3" ]; then
    CLEAR=()
    if [ -e "$VENV" ]; then
        # A venv whose interpreter is gone, e.g. after Homebrew removed the
        # Python it was built from. Rebuild it, but never clear a directory
        # that is not a venv.
        if [ ! -f "$VENV/pyvenv.cfg" ]; then
            echo "[Python] ERROR: $VENV exists but is not a Python venv; move it or set SHORTS_VENV"
            exit 1
        fi
        echo "[Python] The venv at $VENV is broken (no working python3); rebuilding it"
        CLEAR=(--clear)
    fi
    echo "[Python] Creating venv at $VENV..."
    if [ "$HAVE_UV" = true ]; then
        uv venv --quiet ${CLEAR[@]+"${CLEAR[@]}"} --python "$UV_PYTHON" "$VENV" \
            || { [ -n "$PYTHON_BIN" ] && uv venv --quiet --clear --python "$PYTHON_BIN" "$VENV"; }
    else
        "$PYTHON_BIN" -m venv ${CLEAR[@]+"${CLEAR[@]}"} "$VENV"
    fi
fi

pip_install() {
    if [ "$HAVE_UV" = true ]; then
        uv pip install --quiet --python "$VENV/bin/python3" "$@"
    else
        "$VENV/bin/python3" -m pip install --quiet "$@"
    fi
}

echo "[Python] Installing packages (faster-whisper, numpy, opencv)..."
if "$VENV/bin/python3" -c "import cv2; assert hasattr(cv2, 'FaceDetectorYN')" 2>/dev/null; then
    # An OpenCV build is already present (e.g. shared venv); don't install a second one.
    REQS="$(mktemp "${TMPDIR:-/tmp}/shorts-requirements.XXXXXX")"
    grep -v '^opencv' "$SCRIPT_DIR/requirements.txt" > "$REQS"
    pip_install -r "$REQS"
    rm -f "${REQS:?}"
else
    pip_install -r "$SCRIPT_DIR/requirements.txt"
fi

IS_APPLE_SILICON=false
[ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] && IS_APPLE_SILICON=true
if [ "$IS_APPLE_SILICON" = true ]; then
    # Its run-time dependencies are in requirements.txt; --no-deps skips torch.
    echo "[Python] Apple Silicon — installing mlx-whisper (GPU transcription)..."
    pip_install --no-deps "mlx-whisper>=0.4.3,<0.5" \
        || echo "[Python] WARNING: could not install mlx-whisper; transcription will use the CPU"
fi

# GPU transcription needs the CUDA runtime libraries that CTranslate2 loads
# (cuBLAS, plus cuDNN for some builds). PyTorch is NOT required.
if command -v nvidia-smi &>/dev/null && nvidia-smi &>/dev/null; then
    CUDA_PIP="$("$VENV/bin/python3" "$SCRIPT_DIR/scripts/cuda_libs.py" --pip 2>/dev/null || true)"
    if [ -z "$CUDA_PIP" ]; then
        echo "[Python] NVIDIA GPU detected — CUDA runtime libraries already available"
    else
        echo "[Python] NVIDIA GPU detected — installing CUDA runtime wheels: $CUDA_PIP"
        # shellcheck disable=SC2086
        pip_install $CUDA_PIP \
            || echo "[Python] WARNING: could not install CUDA wheels; transcription will use the CPU"
    fi
elif [ "$IS_APPLE_SILICON" = true ]; then
    echo "[Python] Apple Silicon — transcription runs on the GPU with MLX; no CUDA needed"
elif [ "$(uname -s)" = "Darwin" ]; then
    echo "[Python] Intel Mac — transcription runs on the CPU; no CUDA needed"
else
    echo "[Python] No NVIDIA GPU detected — transcription will run on the CPU"
fi

# Do not import faster_whisper next to cv2: both bundle FFmpeg (PyAV and
# OpenCV), and macOS then warns about duplicate classes.
"$VENV/bin/python3" - <<'PY'
import importlib.metadata, importlib.util
import ctranslate2, cv2
mlx = "yes" if importlib.util.find_spec("mlx_whisper") else "no"
print(f"[Python] faster-whisper {importlib.metadata.version('faster-whisper')}, "
      f"OpenCV {cv2.__version__}, CUDA devices visible: {ctranslate2.get_cuda_device_count()}, "
      f"MLX: {mlx}")
PY
echo "[Python] Venv ready: $VENV"
echo ""

# --- Node.js / Remotion ----------------------------------------------------------

if [ ! -f "$SCRIPT_DIR/remotion/package.json" ]; then
    echo "[Node] ERROR: remotion/package.json not found next to setup.sh"
    exit 1
fi

echo "[Node] Installing Remotion dependencies (bun)..."
(cd "$SCRIPT_DIR/remotion" && bun install --frozen-lockfile)

echo "[Node] Making sure Remotion has a browser (Chrome Headless Shell)..."
if ! (cd "$SCRIPT_DIR/remotion" && ./node_modules/.bin/remotion browser ensure >/dev/null 2>&1); then
    echo "[Node] NOTE: could not pre-download the browser. Remotion will retry on first render."
    if [ "$(uname -s)" = "Darwin" ]; then
        echo "       To use Google Chrome instead: export SHORTS_CHROME=\"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome\""
    else
        echo "       To use an installed Chrome/Chromium instead: export SHORTS_CHROME=\$(command -v chromium)"
    fi
fi
echo "[Node] Remotion ready"
echo ""

echo "=== Setup complete ==="
echo ""
echo "Python venv: $VENV"
if [ -n "${SHORTS_VENV:-}" ] && [ "$VENV" != "$HOME/.shorts-skill" ]; then
    echo "             Claude Code must see SHORTS_VENV too: add \"SHORTS_VENV\": \"$VENV\""
    echo "             under \"env\" in ~/.claude/settings.json, or the skill uses ~/.shorts-skill"
fi
echo "Remotion:    $SCRIPT_DIR/remotion/"
echo "Work files:  $(shorts_tmp_root)  (override with SHORTS_TMP)"
if ! command -v yt-dlp &>/dev/null; then
    echo "Optional:    yt-dlp, to start from a video URL — $(shorts_install_hint yt-dlp)"
fi
echo ""
if [ "${SHORTS_FROM_INSTALL:-}" != "1" ]; then
    echo "Next: bash install.sh   (then use /shorts in Claude Code)"
fi
