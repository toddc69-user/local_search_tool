# lib_searxng.sh - local SearXNG backend install/start for the todds search tool installer.
# Locked with keep_only to the verified keyless engine set (no stock engines enabled).
# Sourced by install_todds_search_tool_v1.11.sh; not meant to be run directly.
#
# Public entry point: searxng_ensure_backend  (install prompt / already-installed check)
# Requires in env at source time: TOOL_DIR   (SEARXNG_* paths derive from it)

SEARXNG_DIR="$TOOL_DIR/searxng"
SEARXNG_VENV="$SEARXNG_DIR/.venv/bin/python"
SEARXNG_SETTINGS_PATH="$TOOL_DIR/searxng-setup/searxng_config/settings.yml"
SEARXNG_LOG="$TOOL_DIR/searxng-setup/searxng.log"

# --- SearXNG keyless settings writer -----------------------------------------
# Keyless-only SearXNG config: keep_only locks the instance to exactly these
# engines (all verified keyless), so no stock engine can ever run. The request
# timeout is raised because most networks reach some engines slowly and the
# stock 3s budget makes aggregate searches come back empty under load.
write_keyless_settings() {
    mkdir -p "$(dirname "$SEARXNG_SETTINGS_PATH")"
    cat > "$SEARXNG_SETTINGS_PATH" <<'YAML'
# Lock this instance to exactly the keyless set below (master-native keep_only). Regenerate after updating searxng:
#   python3 gen_engine_overrides.py <stock-settings> > /tmp/engines_block.txt  (359 engines upstream)
use_default_settings:
  engines:
    keep_only: [bing, mojeek, brave, luxxle, cl0q, encyclosearch, tiger, yandex, wiby]

general:
  debug: false
  instance_name: "SearXNG"

server:
  bind_address: "127.0.0.1"
  port: 8081
  secret_key: "sYLpkY9aownzB1xZI0s/SuYU7/4lA2qACIowREo6izE="

search:
  formats: [html, json]

outgoing:
  # this network is slow to reach most engines - the stock 3s budget makes
  # aggregate searches come back empty under load
  request_timeout: 8.0
  pool_connections: 120
  pool_maxsize: 60


engines:
  - name: bing
    disabled: false
    inactive: false
  - name: mojeek
    disabled: false
    inactive: false
  - name: brave
    disabled: false
    inactive: false
  - name: luxxle
    disabled: false
    inactive: false
  - name: cl0q
    disabled: false
    inactive: false
  - name: encyclosearch
    disabled: false
    inactive: false
  - name: tiger
    disabled: false
    inactive: false
  - name: yandex
    disabled: false
    inactive: false
  - name: wiby
    disabled: false
    inactive: false
YAML
}

# --- SearXNG health check ----------------------------------------------------
# Health check that works with or without curl (minimal installs).
backend_up() {
    if command -v curl >/dev/null 2>&1; then
        curl -s -o /dev/null --max-time 3 http://localhost:8081/config && return 0 || return 1
    fi
    "$PYTHON_BIN" -c 'import sys, urllib.request; urllib.request.urlopen("http://localhost:8081/config", timeout=3)' >/dev/null 2>&1 \
        && return 0 || return 1
}

# --- SearXNG install & start -------------------------------------------------
install_searxng() {
    echo "Installing SearXNG (this can take a few minutes)..."
    command -v git >/dev/null 2>&1 \
        || { echo "ERROR: git is required to install SearXNG"; return 1; }

    if [ ! -d "$SEARXNG_DIR/.git" ]; then
        rm -rf "$SEARXNG_DIR"
        git clone https://github.com/searxng/searxng.git "$SEARXNG_DIR"
    fi

    if [ ! -x "$SEARXNG_VENV" ]; then
        echo "Creating virtualenv..."
        "$PYTHON_BIN" -m venv "$SEARXNG_DIR/.venv"
        "$SEARXNG_DIR/.venv/bin/pip" install --upgrade pip setuptools wheel pyyaml
    fi

    if ! "$SEARXNG_VENV" -c 'import searx' >/dev/null 2>&1; then
        echo "Installing SearXNG packages..."
        # setup.py imports the searx package itself, so runtime deps must be
        # in place before the editable install can generate metadata.
        (cd "$SEARXNG_DIR" && \
            ./.venv/bin/pip install -r requirements.txt && \
            ./.venv/bin/pip install --use-pep517 --no-build-isolation -e .)
    fi

    # Always write the keyless config so a fresh or re-run install lands on
    # exactly this engine set.
    write_keyless_settings
    echo "Wrote keyless settings to $SEARXNG_SETTINGS_PATH"

    if backend_up; then
        echo "SearXNG is already running on port 8081."
        return 0
    fi
    mkdir -p "$(dirname "$SEARXNG_LOG")"
    (cd "$SEARXNG_DIR" && \
        nohup env SEARXNG_SETTINGS_PATH="$SEARXNG_SETTINGS_PATH" \
            ./.venv/bin/python -m searx.webapp >> "$SEARXNG_LOG" 2>&1 & disown)
    local i
    for i in $(seq 1 30); do
        if backend_up; then
            echo "SearXNG is up at http://localhost:8081 (log: $SEARXNG_LOG)"
            return 0
        fi
        sleep 1
    done
    echo "WARNING: SearXNG did not answer within 30s - check $SEARXNG_LOG"
    return 1
}

# --- backend decision gate (install prompt) ----------------------------------
searxng_ensure_backend() {
    if [ -x "$SEARXNG_VENV" ] && "$SEARXNG_VENV" -c 'import searx' >/dev/null 2>&1; then
        echo "SearXNG backend already installed at $SEARXNG_DIR (port 8081)."
    else
        if [ -t 0 ]; then
            local answer=""
            read -r -p "[Y/n] Install the SearXNG local search backend now? [Y/n]: " answer || true
            case "${answer:-Y}" in
                y|Y|yes|"") install_searxng ;;
                *) echo "Skipping SearXNG. Re-run this script later to add it." ;;
            esac
        else
            echo "NOTE: SearXNG backend not installed (non-interactive run)."
            echo "      Run the installer in a terminal and answer Y, or install manually:"
            echo "      git clone https://github.com/searxng/searxng.git $SEARXNG_DIR"
        fi
    fi
}
