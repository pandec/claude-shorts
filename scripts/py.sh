#!/usr/bin/env bash
# Run one of the pipeline's Python scripts with the skill's venv interpreter.
# The system python3 usually lacks the packages, and a fixed command prefix
# lets SKILL.md pre-approve exactly these scripts in `allowed-tools`.
#
# Usage: bash scripts/py.sh <script.py> [args...]
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib.sh
source "$SCRIPT_DIR/lib.sh"

fail() {
    jq -n --arg e "$1" '{pass:false, error:$e}'
    exit 2
}

name="${1:-}"
case "$name" in
    ""|*/*|-*) fail "Usage: py.sh <script.py> [args...] (a script name from $SCRIPT_DIR)" ;;
    *.py) ;;
    *) fail "Not a Python script: $name" ;;
esac
[ -f "$SCRIPT_DIR/$name" ] || fail "No such script: $SCRIPT_DIR/$name"

VENV="$(shorts_venv)"
[ -n "$VENV" ] || fail "Python venv not found — run: bash $(cd "$SCRIPT_DIR/.." && pwd)/setup.sh"

shift
exec "$VENV/bin/python3" "$SCRIPT_DIR/$name" "$@"
