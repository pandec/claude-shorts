#!/usr/bin/env bash
# Remove the shorts skill. Pass --all to also delete its venv (~/.shorts-skill)
# and its work directories. Under a custom SHORTS_TMP, only the work
# directories that preflight.sh marked are deleted, never SHORTS_TMP itself.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib.sh
source "$SCRIPT_DIR/scripts/lib.sh"

SKILL_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/shorts"
DEFAULT_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/claude-shorts"
CACHE_DIR="$(shorts_tmp_root)"

echo "Uninstalling claude-shorts..."
if [ -L "$SKILL_DIR" ]; then
    rm -f "$SKILL_DIR"
    echo "  Removed skill link: $SKILL_DIR"
elif [ -d "$SKILL_DIR/.git" ] || [ "$SCRIPT_DIR" -ef "$SKILL_DIR" ]; then
    # install.sh supports cloning or unpacking straight into the skills directory.
    echo "  Kept $SKILL_DIR: it is the source checkout, delete it yourself if you mean to"
elif [ -e "$SKILL_DIR" ]; then
    rm -rf "${SKILL_DIR:?}"
    echo "  Removed skill: $SKILL_DIR"
fi

if [ "${1:-}" = "--all" ]; then
    if [ -d "$CACHE_DIR" ]; then
        if [ "$CACHE_DIR" -ef "$DEFAULT_CACHE" ]; then
            rm -rf "${DEFAULT_CACHE:?}"
            echo "  Removed work files: $DEFAULT_CACHE"
        else
            removed=0
            for dir in "$CACHE_DIR"/*/; do
                [ -f "$dir$SHORTS_WORK_MARKER" ] || continue
                rm -rf "${dir:?}"
                removed=$((removed + 1))
            done
            echo "  Removed $removed work director$([ "$removed" -eq 1 ] && echo y || echo ies) from $CACHE_DIR (SHORTS_TMP itself is kept)"
        fi
    fi
    rm -rf "${HOME:?}/.shorts-skill"
    echo "  Removed venv: $HOME/.shorts-skill"
    echo "  Kept: Whisper models in the Hugging Face cache (~/.cache/huggingface/hub),"
    echo "        your profile ($(shorts_profile_path)) and exported shorts"
else
    echo "  Kept venv (~/.shorts-skill) and work files ($CACHE_DIR); use --all to remove them"
fi
echo "Restart Claude Code to complete removal."
