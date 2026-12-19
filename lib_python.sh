# lib_python.sh - python3 discovery and auto-fix for the todds search tool installer.
# Sourced by install_todds_search_tool_v1.11.sh; not meant to be run directly.
#
# Public entry point: ensure_python  (sets PYTHON_BIN, or exits via offer_python_fix)

# The GUI needs tkinter; SearXNG's setup.py requires Python >= 3.10.
py_version_ok() { "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; }
py_has_tkinter() { "$1" -c 'import tkinter' >/dev/null 2>&1; }

# Sets PYTHON_BIN and PY_PROBLEM ("", "no-tk" or "old") for the best candidate.
find_python() {
    local cand
    PYTHON_BIN=""
    PY_PROBLEM=""
    for cand in "${TODDS_PYTHON:-}" "$(command -v python3 || true)" /usr/bin/python3; do
        [ -n "$cand" ] && [ -x "$cand" ] || continue
        if py_version_ok "$cand"; then
            PYTHON_BIN="$cand"
            PY_PROBLEM=""
            return 0
        fi
        # Remember the newest candidate even when it is too old, so we can
        # report its exact version to the user.
        [ -z "$PYTHON_BIN" ] && { PYTHON_BIN="$cand"; PY_PROBLEM="old"; }
    done
}

# Offer to install whatever is missing via this distro's package manager.
offer_python_fix() {
    local pm="" pkg="" extra_note=""
    if command -v apt-get >/dev/null 2>&1; then
        pm="apt"
        case "$PY_PROBLEM" in
            no-tk) pkg="python3-tk python3-venv" ;;
            old|missing)
                echo ""
                echo "Your system Python is older than 3.10 (or missing entirely)."
                if [ -n "${PYTHON_BIN:-}" ]; then
                    echo "Found: $("$PYTHON_BIN" --version 2>&1) at $PYTHON_BIN"
                fi
                cat <<'EOF'

SearXNG needs Python 3.10 or newer, and this distro's package manager does not
offer a simple one-click upgrade for it here. The safest options are:
  - ask whoever set up this machine where their python3 lives (then re-run the
    installer with: TODDS_PYTHON=/path/to/python3 bash install_todds_search_tool_v1.11.sh)
  - or use your distro's deadsnakes/next-gen Python guide for a manual install

EOF
                return 2   # cannot fix automatically; caller aborts politely
            ;;
        esac
    elif command -v dnf >/dev/null 2>&1; then
        pm="dnf"
        case "$PY_PROBLEM" in
            no-tk) pkg="python3-tkinter python3-pip" ;;
            old|missing) pkg="python3" ;;
        esac
    elif command -v pacman >/dev/null 2>&1; then
        pm="pacman"
        case "$PY_PROBLEM" in
            no-tk) extra_note="(Arch's Python includes tkinter by default, so this is unusual)" ;;
            old|missing) pkg="python python-pip tk" ;;
        esac
    elif command -v zypper >/dev/null 2>&1; then
        pm="zypper"
        case "$PY_PROBLEM" in
            no-tk) pkg="python3-tk python3-venv" ;;
            old|missing) pkg="python3" ;;
        esac
    fi

    if [ -z "$pm" ] || { [ -n "${pkg:-}" ] && ! command -v sudo >/dev/null 2>&1; }; then
        echo ""
        echo "I could not find a package manager I know how to use here (or no sudo)."
        echo "Ask whoever set up this machine for a python3 with tkinter, >= 3.10,"
        echo "then re-run: TODDS_PYTHON=/path/to/python3 bash install_todds_search_tool_v1.11.sh"
        return 2
    fi

    local msg=""
    case "$PY_PROBLEM" in
        no-tk) msg="Your Python does not have the tkinter module, which the app's window needs." ;;
        old)   msg="Your Python is older than 3.10, which SearXNG requires." ;;
        missing) msg="No python3 was found on this machine at all." ;;
    esac

    echo ""
    echo "$msg"
    [ -n "${PYTHON_BIN:-}" ] && echo "Found: $("$PYTHON_BIN" --version 2>&1) at $PYTHON_BIN" || true
    if [ -z "${pkg:-}" ]; then
        # e.g. pacman no-tk: nothing to install, just explain and re-check later
        echo "$extra_note"
        return 0
    fi

    local cmd=""
    case "$pm" in
        apt)    cmd="sudo apt-get update && sudo apt-get install -y $pkg" ;;
        dnf)    cmd="sudo dnf install -y $pkg" ;;
        pacman) cmd="sudo pacman -S --noconfirm $pkg" ;;
        zypper) cmd="sudo zypper install -y $pkg" ;;
    esac

    echo "I can fix this by running:"
    echo ""
    echo "    $cmd"
    echo ""
    if [ -t 0 ]; then
        local answer=""
        read -r -p "Run that now? (it will ask for your password) [Y/n]: " answer || true
        case "${answer:-Y}" in
            y|Y|yes|"") ;;   # fall through and run it below
            *) echo "Skipping. Re-run this installer once a suitable python3 exists."
               return 2 ;;
        esac
    else
        echo "(non-interactive session - skipping; re-run me from a terminal to allow the install)"
        return 2
    fi

    if ! sh -c "$cmd"; then
        echo "The package installation failed or was cancelled." >&2
        return 1
    fi

    # Re-check after installing.
    find_python
    if [ -n "${PYTHON_BIN:-}" ] && py_has_tkinter "$PYTHON_BIN" && py_version_ok "$PYTHON_BIN"; then
        echo "Good: now using $("$PYTHON_BIN" --version) at $PYTHON_BIN"
        return 0
    fi
    echo "The install finished but I still cannot find a suitable python3." >&2
    return 1
}

# Find a usable python3 and, if one is missing or incomplete, offer to fix it.
ensure_python() {
    find_python
    if [ -z "${PYTHON_BIN:-}" ]; then
        PY_PROBLEM="missing"
    fi
    # A version-OK candidate may still lack tkinter (common on minimal installs).
    if [ "$PY_PROBLEM" = "" ] && ! py_has_tkinter "$PYTHON_BIN"; then
        PY_PROBLEM="no-tk"
    fi

    case "$PY_PROBLEM" in
        "")  : ;;   # fully suitable python found, nothing to do
        *)   offer_python_fix || exit 1 ;;
    esac
}
