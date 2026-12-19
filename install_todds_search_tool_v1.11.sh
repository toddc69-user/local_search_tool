#!/usr/bin/env bash
# Install script for todds search tool (installer v1.11, app v1.16 - fully keyless)
# Installs ONLY the keyless setup: no API keys are read, written or required at any step.
# Portable: works on any Linux distro from anywhere under your home folder.
# Copy this whole folder wherever you like (e.g. ~/search_tool), then run:
#   bash install_todds_search_tool_v1.11.sh
# What it installs:
#   1. App menu launcher (~/.local/share/applications/) -> runs todds_search_tool.v1.16.py
#   2. Desktop launcher (~/Desktop/, marked trusted where possible)
#   3. Local SearXNG backend on port 8081, locked with keep_only to the verified
#      keyless engine set: bing, mojeek, brave, luxxle, cl0q, encyclosearch,
#      tiger, yandex, wiby (no stock engines enabled beyond that list)
#
# Modular layout - this file is only orchestration; each unit lives in its own
# sourced library so it can be developed and tested independently:
#   lib_python.sh     python3 discovery + auto-fix        -> ensure_python()
#   lib_launchers.sh  app menu + desktop launcher install -> install_launchers()
#   lib_searxng.sh    SearXNG backend config/install/start-> searxng_ensure_backend()
# [1] Setup: strict mode & path variables --------------------------------------
set -euo pipefail

TOOL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_PY="$TOOL_DIR/todds_search_tool.v1.16.py"

APP_MENU_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_DIR="${XDG_DESKTOP_DIR:-$HOME/Desktop}"
DESKTOP_NAME="todds-search-tool.desktop"

# [2] Load libraries ----------------------------------------------------------
for lib in lib_python.sh lib_launchers.sh lib_searxng.sh; do
    [ -f "$TOOL_DIR/$lib" ] || { echo "ERROR: $TOOL_DIR/$lib not found next to this script"; exit 1; }
done
source "$TOOL_DIR/lib_python.sh"
source "$TOOL_DIR/lib_launchers.sh"
# lib_searxng derives its paths from TOOL_DIR, so load it after TOOL_DIR is set.
source "$TOOL_DIR/lib_searxng.sh"

# [3] Banner & user confirmation ----------------------------------------------
echo "=== todds search tool installer (keyless only) ==="
echo "Tool folder: $TOOL_DIR"
cat <<'EOF'
This will install:
  1. App menu launcher (~/.local/share/applications/) -> runs todds_search_tool.v1.16.py
  2. Desktop launcher (~/Desktop/, marked trusted where possible)
  3. Local SearXNG backend on port 8081, locked with keep_only to the verified
     keyless engine set: bing, mojeek, brave, luxxle, cl0q, encyclosearch,
     tiger, yandex, wiby (no stock engines enabled beyond that list)

EOF
if [ -t 0 ]; then
    answer=""
    read -r -p "Continue? (y/n): " answer || true
    case "${answer:-}" in
        y|Y|yes) ;;
        *) echo "Aborted by user. Nothing was installed." >&2; exit 1 ;;
    esac
else
    echo "(non-interactive session: no confirmation possible, aborting)" >&2
    exit 1
fi

# [4] Python bootstrap --------------------------------------------------------
ensure_python

# [5] Sanity checks -----------------------------------------------------------
[ -f "$TOOL_PY" ] || { echo "ERROR: $TOOL_PY not found next to this script"; exit 1; }
echo "Using python: $PYTHON_BIN ($("$PYTHON_BIN" --version 2>&1))"

# [6] Install launchers (app menu + desktop) ----------------------------------
install_launchers

# [7] SearXNG local search backend (locked to the keyless engine set) ---------
searxng_ensure_backend

# [8] Done --------------------------------------------------------------------
echo ""
echo "Done."
echo "  App menu : 'TODDs Search Tool' under Utility (log out/in if it does not appear)"
[ -d "$DESKTOP_DIR" ] && echo "  Desktop: $DESKTOP_DIR/$DESKTOP_NAME (if KDE asks, right-click -> Trust File)"
