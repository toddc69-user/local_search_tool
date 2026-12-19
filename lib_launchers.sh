# lib_launchers.sh - app menu + desktop launcher install for the todds search tool installer.
# Sourced by install_todds_search_tool_v1.11.sh; not meant to be run directly.
#
# Public entry point: install_launchers  (writes .desktop files, marks trusted)
# Requires in env at call time: APP_MENU_DIR DESKTOP_DIR DESKTOP_NAME PYTHON_BIN TOOL_PY TOOL_DIR

install_launchers() {
    # --- app menu launcher ---------------------------------------------------
    mkdir -p "$APP_MENU_DIR"
    cat > "$APP_MENU_DIR/$DESKTOP_NAME" <<EOF
[Desktop Entry]
Type=Application
Name=TODDs Search Tool
Comment=SearXNG-backed local search (port 8081) - click a result to open it
Exec=$PYTHON_BIN $TOOL_PY
Path=$TOOL_DIR
Icon=edit-find
Terminal=false
Categories=Utility;
EOF

    # --- desktop launcher ----------------------------------------------------
    if [ ! -d "$DESKTOP_DIR" ]; then
        echo "No Desktop folder found at $DESKTOP_DIR, skipping desktop launcher."
    else
        cp "$APP_MENU_DIR/$DESKTOP_NAME" "$DESKTOP_DIR/$DESKTOP_NAME"
        chmod +x "$DESKTOP_DIR/$DESKTOP_NAME"

        # Mark trusted so the icon launches without a prompt (best effort).
        if command -v gio >/dev/null 2>&1; then
            gio set "$DESKTOP_DIR/$DESKTOP_NAME" metadata::trusted true 2>/dev/null || true
        fi
        if command -v kwriteconfig5 >/dev/null 2>&1 && [ -n "${XDG_CURRENT_DESKTOP:-}" ] \
           && echo "$XDG_CURRENT_DESKTOP" | grep -qi plasma; then
            # KDE Plasma stores the trust flag in KConfig, not file metadata.
            kwriteconfig5 --file kdeglobals --group DesktopIcons \
                --key "trusted:$DESKTOP_DIR/$DESKTOP_NAME" true 2>/dev/null || true
        fi

        echo "Desktop launcher installed at $DESKTOP_DIR/$DESKTOP_NAME"
    fi
}
