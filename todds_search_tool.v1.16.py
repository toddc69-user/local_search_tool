#!/usr/bin/env python3
# Section 1 - Module docstring (overview) and standard library imports
"""todds search tool v1.16 - fully keyless, local SearXNG only + system theming.

No external APIs and no keys of any kind: every query goes to the bundled
local SearXNG instance (http://localhost:8081), which aggregates a set of
keyless upstream engines. Nothing leaves this machine except the search
request itself.

The GUI picks up the desktop's own theme at startup: on KDE Plasma it reads
the active color scheme file, otherwise it falls back to an Adwaita or
built-in palette matching the system light/dark setting. It matches the
window title bar's font (TitleBarFont= / Font= in kdeglobals, gtk-font-name)
and colors all in-window text - search results, buttons, status line - with
the window title bar's own foreground (WM activeForeground) so it reads like
part of the header. Results show as two columns - link name, then URL - with
clear space between them and a straight vertical divider line running down
the gap; a click on a row opens its URL. Window decorations are left to the
window manager/compositor (KWin etc.), so title bars match the rest of the desktop."""
import configparser
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox

# Section 2 - Configuration constants (SearXNG endpoint) and derived file paths
SEARXNG_BASE = 'http://localhost:8081'
HEALTH_URL = SEARXNG_BASE + '/config'
USER_AGENT = 'todds-search-tool/1.16 (local)'

# All paths derive from where this file lives, so the whole folder can sit
# anywhere (typically somewhere under $HOME).
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SEARXNG_DIR = os.path.join(BASE_DIR, 'searxng')
SETTINGS_PATH = os.path.join(BASE_DIR, 'searxng-setup', 'searxng_config',
                             'settings.yml')
LOG_FILE = os.path.join(BASE_DIR, 'searxng-setup', 'searxng.log')

# Section 3 - Color & config-file parsing helpers (KDE .colors / KConfig readers, stdlib only)


def _rgb_to_hex(value):
    """Accepts '#rrggbb' or 'r,g,b[,a]'; returns lowercase '#rrggbb' or None."""
    v = value.strip()
    if re.fullmatch(r'#?[0-9a-fA-F]{6}', v):
        return ('#' + v.lstrip('#')).lower()
    parts = [p.strip() for p in v.split(',')]
    if not (2 < len(parts) <= 4):
        return None
    try:
        r, g, b = (int(p) for p in parts[:3])
    except ValueError:
        return None
    if not all(0 <= c <= 255 for c in (r, g, b)):
        return None
    return '#%02x%02x%02x' % (r, g, b)


def _read_ini(path):
    if not os.path.isfile(os.path.expanduser(str(path))):
        return None
    cp = configparser.ConfigParser()
    cp.optionxform = str  # keep key case (KConfig files are case-sensitive)
    try:
        with open(os.path.expanduser(str(path)), encoding='utf-8') as fh:
            cp.read_string(fh.read())
    except Exception:
        return None
    if not cp.sections():
        return None
    return cp


def _parse_kde_colors(path):
    """Parse a KDE .colors file into {group_lower: {Key: '#hex'}} + name."""
    cp = _read_ini(path)
    if cp is None or not cp.sections():
        return None
    colors = {}
    for section in cp.sections():
        m = re.match(r'Colors:(\w+)', section, re.IGNORECASE)
        if not m:
            continue
        group = m.group(1).lower()
        d = {}
        for key, val in cp.items(section):
            hexval = _rgb_to_hex(val)
            if hexval and ('Foreground' in key or 'Background' in key):
                d[key] = hexval
        colors[group] = d
    if cp.has_section('WM'):  # window title bar (header) text/background
        wm = {}
        for key, val in cp.items('WM'):
            hexval = _rgb_to_hex(val)
            if hexval and 'Foreground' in key:
                wm[key] = hexval
        colors['wm'] = wm
    name = None
    if cp.has_section('General'):
        name = (cp.get('General', 'ColorScheme', fallback=None)
                or cp.get('General', 'Name', fallback=None))
    return {'name': name, 'colors': colors}


def _find_scheme_file(name):
    for d in (os.path.expanduser('~/.local/share/color-schemes'),
              '/usr/local/share/color-schemes',
              '/usr/share/color-schemes'):
        path = os.path.join(d, f'{name}.colors')
        if name and os.path.isfile(path):
            return path
    return None


def _scheme_from_kconfig_text(text):
    """Extract ColorScheme from KConfig-style text.

    Handles both plain '[General]' sections and the combined L&F default
    files whose headers look like '[kdeglobals][General]'."""
    lines = [l.strip() for l in text.splitlines()]
    i = 0
    while i < len(lines):
        s = lines[i]
        if re.search(r'\[General\]\s*$', s) and not s.startswith(('#', ';')):
            j = i + 1
            while j < len(lines) \
                    and not (lines[j].startswith('[') and ']' in lines[j]):
                m2 = re.match(r'(?i)^colorScheme\s*=\s*(.+)$', lines[j])
                if m2:
                    return m2.group(1).strip()
                j += 1
        i += 1
    return None


def _lfe_scheme_name(pkg):
    """ColorScheme declared by a look-and-feel package, if any."""
    for base in ('/usr/share/plasma/look-and-feel',
                 os.path.expanduser('~/.local/share/plasma/look-and-feel')):
        pkgdir = os.path.join(base, pkg)
        cands = (os.path.join(pkgdir, 'contents', 'defaults', 'kdeglobals'),
                 os.path.join(pkgdir, 'kdeglobals'),
                 os.path.join(pkgdir, 'contents', 'defaults'))  # combined rc file
        for cand in cands:
            if not os.path.isfile(cand):
                continue
            try:
                with open(cand, encoding='utf-8') as fh:
                    name = _scheme_from_kconfig_text(fh.read())
            except OSError:
                continue
            if name:
                return name
    return None


def _os_release_id_hints():
    """ID + ID_LIKE tokens from /etc/os-release (no INI header; parse by hand)."""
    vals = []
    try:
        with open('/etc/os-release', encoding='utf-8') as fh:
            for line in fh:
                if '=' not in line or line.startswith('#'):
                    continue
                key, _, val = line.partition('=')
                if key.strip() in ('ID', 'ID_LIKE'):
                    vals.append(val.strip().lower())
    except OSError:
        return ''
    return ' '.join(vals)


def _lfe_packages_ordered():
    """Look-and-feel package names, distro-matching first, Breeze last."""
    lfe = '/usr/share/plasma/look-and-feel'
    try:
        entries = sorted(os.listdir(lfe))
    except OSError:
        return []

    hint = _os_release_id_hints()

    def score(pkg):
        p = pkg.lower()
        s = 0
        for token in hint.split():
            if token and len(token) > 2 and token in p:
                s += 10
        return -s

    ordered = sorted(entries, key=score) + ['org.kde.breeze.desktop']
    seen = set()
    out = []
    for pkg in ordered:
        if pkg in seen or not os.path.isdir(os.path.join(lfe, pkg)):
            continue
        seen.add(pkg)
        out.append(pkg)
    return out


def _kde_active_scheme_name():
    """Find the color scheme Plasma is currently using (best effort)."""
    # 1) explicit user setting: kdeglobals [General] colorScheme=...
    for cfg in ('~/.config/kdeglobals', '/etc/xdg/global/kdeglobals'):
        cp = _read_ini(os.path.expanduser(cfg))
        if not cp:
            continue
        name = (cp.get('General', 'colorScheme', fallback=None)
                or cp.get('General', 'ColorScheme', fallback=None))
        if name:
            return name
    # 2) active look-and-feel package. Plasma stores it in kdeglobals [KDE]
    #    and/or plasmarc/plasma-desktoprc; its default file names the scheme.
    pkg = None
    for cfg, sec in (('~/.config/kdeglobals', 'KDE'),
                     ('/etc/xdg/global/kdeglobals', 'KDE')):
        cp = _read_ini(os.path.expanduser(cfg))
        if not cp or not cp.has_section(sec):
            continue
        pkg = (cp.get(sec, 'LookAndFeelPackage', fallback='')
               or cp.get(sec, 'lookandfeelpackage', fallback=''))
        break
    if not pkg:
        for rc in ('~/.config/plasmarc', '/etc/xdg/plasma-desktoprc'):
            cp = _read_ini(os.path.expanduser(rc))
            if not cp or not cp.has_section('General'):
                continue
            pkg = (cp.get('General', 'LookAndFeelPackage', fallback=None)
                   or cp.get('General', 'lookandfeelpackage', fallback=None))
            break
    if pkg:
        name = _lfe_scheme_name(pkg)
        if name:
            return name
    # 3) distro default look-and-feel: prefer a package named after this
    #    distribution (e.g. org.cachyos.desktop on CachyOS), then anything
    #    else, then plain Breeze as the upstream fallback.
    for pkg in _lfe_packages_ordered():
        name = _lfe_scheme_name(pkg)
        if name:
            return name
    return None


# Section 4 - Light/dark probing and palette construction


def _gtk_prefers_dark():
    """Best-effort light/dark probe for non-KDE desktops."""
    try:
        out = subprocess.run(
            ['gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme'],
            capture_output=True, text=True, timeout=3).stdout.strip()
        if 'prefer-dark' in out or "'dark'" in out.lower():
            return True
        if "default" in out:  # follow gtk theme name as a hint below
            pass
    except Exception:
        pass
    for cfg in ('~/.config/gtk-3.0/settings.ini', '~/.config/gtk-4.0/settings.ini'):
        cp = _read_ini(os.path.expanduser(cfg))
        if not cp or not cp.has_section('Settings'):
            continue
        theme = (cp.get('Settings', 'gtk-theme-name', fallback='') + ' '
                 + cp.get('Settings', 'gtk-application-prefer-dark-theme',
                          fallback='')).lower()
        if 'dark' in theme:
            return True
    return False


def _fallback_palette(dark):
    # Breeze-style palettes, used when no scheme file can be read.
    if dark:
        return {'window_bg': '#232629', 'window_fg': '#fcfcfc',
                'button_bg': '#2b2e32', 'view_bg': '#141618',
                'view_alt': '#1d1f22', 'select_bg': '#3daee9',
                'select_fg': '#ffffff', 'link_fg': '#1d99f3',
                'title_fg': '#fcfcfc'}
    return {'window_bg': '#eff0f1', 'window_fg': '#232629',
            'button_bg': '#fcfcfc', 'view_bg': '#ffffff',
            'view_alt': '#f5f6f7', 'select_bg': '#3daee9',
            'select_fg': '#000000', 'link_fg': '#2980b9',
            'title_fg': '#232629'}


def _palette_from_scheme(scheme):
    """Map a parsed .colors dict onto the roles this app needs."""
    c = scheme['colors']

    def pick(group, key, default=None):
        return (c.get(group) or {}).get(key, default)

    window_bg = pick('window', 'BackgroundNormal')
    if not window_bg:  # some schemes only define View/Complementary
        window_bg = pick('complementary', 'BackgroundNormal') \
            or pick('view', 'BackgroundNormal')
    return {
        'window_bg': window_bg,
        'window_fg': pick('window', 'ForegroundNormal'),
        'button_bg': pick('button', 'BackgroundNormal') or window_bg,
        'view_bg': pick('view', 'BackgroundNormal') or window_bg,
        'view_alt': pick('view', 'BackgroundAlternate') or window_bg,
        'select_bg': pick('selection', 'BackgroundNormal'),
        'select_fg': pick('selection', 'ForegroundNormal'),
        # the desktop's own hyperlink color (KColorScheme::link)
        'link_fg': (pick('window', 'ForegroundLink')
                    or pick('view', 'ForegroundLink')),
        # window title bar text, so in-app chrome can match the header
        'title_fg': pick('wm', 'activeForeground'),
    }


# Section 5 - Font resolution (KConfig + GTK parsing; UI and title-bar fonts)


def _parse_kconfig_font(spec):
    """Parse a KConfig Font value like 'Noto Sans,10,-1,4' -> (family, size)."""
    parts = [p.strip() for p in spec.split(',')]
    if len(parts) < 2:
        return None
    family = parts[0].strip(' ,')
    try:
        size = int(parts[1])
    except ValueError:
        return None
    if not (4 <= size <= 72):
        return None
    return family, size


def _parse_gtk_font(spec):
    """Parse a gtk-font-name like 'Noto Sans, 10' or 'Cantarell Bold 12'.
    Style words in the middle are dropped; only family and point size matter."""
    tokens = spec.split()
    if not tokens:
        return None
    try:
        size = int(tokens[-1])
    except ValueError:
        return None
    if not (4 <= size <= 72):
        return None
    words = [t for t in tokens[:-1]
             if t.lower() not in ('bold', 'italic', 'oblique')]
    family = ' '.join(words).strip(' ,') or 'Sans'
    return family, size


def _kde_ui_font():
    """Desktop UI font from kdeglobals [General], else the active L&F package."""
    for cfg in ('~/.config/kdeglobals', '/etc/xdg/global/kdeglobals'):
        cp = _read_ini(os.path.expanduser(cfg))
        if not cp or not cp.has_section('General'):
            continue
        spec = (cp.get('General', 'Font', fallback=None) or '').strip()
        parsed = _parse_kconfig_font(spec) if spec else None
        if parsed:
            return parsed

    pkg = None
    for cfg, sec in (('~/.config/kdeglobals', 'KDE'),
                     ('/etc/xdg/global/kdeglobals', 'KDE')):
        cp = _read_ini(os.path.expanduser(cfg))
        if not cp or not cp.has_section(sec):
            continue
        pkg = (cp.get(sec, 'LookAndFeelPackage', fallback='')
               or cp.get(sec, 'lookandfeelpackage', fallback=''))
        break
    for rc in ('~/.config/plasmarc', '/etc/xdg/plasma-desktoprc'):
        if not pkg:
            cp = _read_ini(os.path.expanduser(rc))
            if cp and cp.has_section('General'):
                pkg = (cp.get('General', 'LookAndFeelPackage', fallback=None)
                       or cp.get('General', 'lookandfeelpackage', fallback=None))

    def from_lfe(pkg_name):
        for base in ('/usr/share/plasma/look-and-feel',
                     os.path.expanduser('~/.local/share/plasma/look-and-feel')):
            pkgdir = os.path.join(base, pkg_name)
            cands = (os.path.join(pkgdir, 'contents', 'defaults', 'kdeglobals'),
                     os.path.join(pkgdir, 'kdeglobals'))
            for cand in cands:
                if not os.path.isfile(cand):
                    continue
                try:
                    with open(cand, encoding='utf-8') as fh:
                        text = fh.read()
                except OSError:
                    continue
                m = re.search(r'(?im)^font\s*=\s*(.+)$', text)
                if m:
                    parsed = _parse_kconfig_font(m.group(1).strip())
                    if parsed:
                        return parsed
        return None

    if pkg:
        found = from_lfe(pkg)
        if found:
            return found
    # distro default look-and-feel, same ordering as the scheme lookup above
    for pkg_name in _lfe_packages_ordered():
        found = from_lfe(pkg_name)
        if found:
            return found
    return None


def _gtk_ui_font():
    """Desktop UI font for GNOME/GTK sessions (gsettings, then settings.ini)."""
    try:
        out = subprocess.run(
            ['gsettings', 'get', 'org.gnome.desktop.interface', 'font-name'],
            capture_output=True, text=True, timeout=3).stdout.strip().strip("'")
        parsed = _parse_gtk_font(out) if out else None
        if parsed:
            return parsed
    except Exception:
        pass
    for cfg in ('~/.config/gtk-4.0/settings.ini', '~/.config/gtk-3.0/settings.ini'):
        cp = _read_ini(os.path.expanduser(cfg))
        if not cp or not cp.has_section('Settings'):
            continue
        spec = (cp.get('Settings', 'gtk-font-name', fallback='') or '').strip()
        parsed = _parse_gtk_font(spec) if spec else None
        if parsed:
            return parsed
    return None


# Section 6 - Theme application to the GUI (detect_system_theme + apply_theme)


def detect_ui_font():
    """Return the desktop UI font as a tkinter tuple ('Family', size).

    Returns None when nothing readable is found; then ttk keeps its default."""
    desktop = (os.environ.get('XDG_CURRENT_DESKTOP', '') + ' '
               + os.environ.get('DESKTOP_SESSION', '')).lower()
    if 'kde' in desktop or 'plasma' in desktop:
        parsed = _kde_ui_font()
        if not parsed:  # KDE session, but also accept a GTK font as fallback
            parsed = _gtk_ui_font()
    else:
        parsed = _gtk_ui_font() or _kde_ui_font()
    return (parsed[0], parsed[1]) if parsed else None


def detect_system_theme():
    """Return a palette dict describing the current desktop colors.

    Never raises: falls back to a built-in palette so the GUI always works."""
    desktop = (os.environ.get('XDG_CURRENT_DESKTOP', '') + ' '
               + os.environ.get('DESKTOP_SESSION', '')).lower()
    dark_hint = _gtk_prefers_dark()  # cheap; also used for non-KDE fallbacks

    if 'kde' in desktop or 'plasma' in desktop:
        name = _kde_active_scheme_name()
        path = _find_scheme_file(name) if name else None
        if not path and name:  # case-insensitive retry (Breezedark vs BreezeDark)
            for d in ('~/.local/share/color-schemes',
                      '/usr/local/share/color-schemes',
                      '/usr/share/color-schemes'):
                try:
                    listing = os.listdir(os.path.expanduser(d))
                except OSError:
                    continue
                match = next((f for f in listing
                              if f.lower() == (name + '.colors').lower()), None)
                if match:
                    path = os.path.join(os.path.expanduser(d), match)
                    break
        scheme = _parse_kde_colors(path) if path else None
        if scheme and scheme['colors']:
            pal = _palette_from_scheme(scheme)
            label = f'KDE color scheme: {name}' + (f' ({path})' if path else '')
            return dict(pal, source=label), True
        # KDE session but no readable scheme file.
        dark = not dark_hint  # BreezeDark is the upstream Plasma default
        pal = _fallback_palette(dark)
        return dict(pal, source='KDE built-in ' + ('dark' if dark else 'light')), False

    # Non-KDE (GNOME/GTK or unknown): use Adwaita scheme files when present
    # (they ship with KDE and many other distros), matching light/dark.
    cand = 'AdwaitaDark' if dark_hint else 'Adwaita'
    path = _find_scheme_file(cand)
    scheme = _parse_kde_colors(path) if path else None
    if scheme and scheme['colors']:
        pal = _palette_from_scheme(scheme)
        return dict(pal, source=f'{cand} palette ({path})'), True

    dark = dark_hint or 'kde' in desktop  # KDE without a readable file is usually dark
    fb = _fallback_palette(dark)
    return dict(fb, source='built-in ' + ('dark' if dark else 'light')), False


def _title_bar_font_from(path):
    """TitleBarFont (or Font) from a kdeglobals file, if set."""
    cp = _read_ini(os.path.expanduser(str(path)))
    if cp is None:
        return None
    for key in ('TitleBarFont', 'Font'):
        try:
            val = cp.get('General', key) or ''
        except configparser.Error:  # missing section/key
            continue
        parsed = _parse_kconfig_font(val.strip()) if val else None
        if parsed:
            return parsed
    return None


def detect_title_font():
    """Window title bar font as a tkinter tuple ('Family', size), or None.

    KWin renders its header with TitleBarFont from kdeglobals when set;
    otherwise it falls back to the desktop UI font."""
    for path in ('~/.config/kdeglobals', '/etc/xdg/global/kdeglobals'):
        found = _title_bar_font_from(path)
        if found:
            return found
    return detect_ui_font()


def apply_theme(root):
    """Style the ttk widgets with the detected system colors."""
    pal, from_file = detect_system_theme()

    def need(key):  # a role must be present and look like a color
        v = pal.get(key)
        return re.fullmatch(r'#[0-9a-f]{6}', v or '') is not None

    if not (need('window_bg') and need('window_fg')):
        fb = _fallback_palette(pal['source'].endswith('(dark)') or 'dark' in pal.get('source', ''))
        for k, v in fb.items():
            if not need(k):
                pal[k] = v

    style = ttk.Style(root)
    try:
        style.theme_use('clam')  # most configurable base theme
    except Exception:
        pass

    win_bg, win_fg = pal['window_bg'], pal['window_fg']
    # title bar text color (matches the window header); fall back to window fg
    title_fg = pal.get('title_fg') if need('title_fg') else win_fg
    btn_bg = pal.get('button_bg', win_bg)
    view_bg = pal.get('view_bg', win_bg)
    sel_bg = pal.get('select_bg') or '#3daee9'
    sel_fg = pal.get('select_fg')

    # pick a readable selection foreground if the scheme did not give one
    if not need('select_fg'):
        r, g, b = (int(sel_bg[i:i + 2], 16) for i in (1, 3, 5))
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        sel_fg = '#ffffff' if lum < 140 else '#000000'

    style.configure('.', background=win_bg, foreground=win_fg)
    # match the window title bar font when one could be read; else keep default
    ui_font = detect_title_font()
    if ui_font:
        style.configure('.', font=ui_font)
    style.map('.', background=[('disabled', win_bg)])
    for w in ('TFrame', 'TLabelframe'):
        try:
            style.configure(w, background=win_bg)
        except Exception:
            pass
    style.configure('TLabel', background=win_bg, foreground=win_fg)

    # buttons: slightly raised look via clam's light/dark bevel colors
    r = int(btn_bg[1:3], 16); g = int(btn_bg[3:5], 16); b = int(btn_bg[5:7], 16)
    def shade(f):
        c = lambda x: max(0, min(255, round(x * f)))
        return '#%02x%02x%02x' % (c(r), c(g), c(b))
    style.configure('TButton', background=btn_bg, foreground=title_fg,
                    lightcolor=shade(1.25), darkcolor=shade(0.75),
                    borderwidth=1, focusthickness=2)
    style.map('TButton',
              background=[('active', shade(1.1)), ('pressed', shade(0.9))],
              foreground=[('disabled', title_fg)])

    # entry field: view-like background with a themed selection highlight
    field_bg = pal.get('view_alt') or view_bg
    style.configure('TEntry', fieldbackground=field_bg, foreground=win_fg,
                    insertcolor=win_fg, borderwidth=1)
    style.map('TEntry',
              selectbackground=[('focus', sel_bg), ('!focus', sel_bg)],
              selectforeground=[('focus', sel_fg), ('!focus', sel_fg)])

    # results table (Treeview): view background + themed selection rows; the
    # result text uses the window header font when one could be read
    tree_opts = dict(background=view_bg, foreground=win_fg,
                     fieldbackground=view_bg, rowheight=26)
    if ui_font:
        tree_opts['font'] = ui_font
    style.configure('Treeview', **tree_opts)
    style.map('Treeview',
              background=[('selected', sel_bg)],
              foreground=[('selected', sel_fg)])
    # column headings: button-like bar with the window text color
    style.configure('Treeview.Heading', background=btn_bg, foreground=win_fg,
                    relief='raised')

    root.config(bg=win_bg)
    return pal


# Section 7 - SearXNG backend (health check + JSON search over the local instance)


def _http_get_json(url, timeout=20):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def check_searxng(timeout=3.0):
    """Return True if the local SearXNG instance answers /config."""
    try:
        req = urllib.request.Request(HEALTH_URL, headers={'User-Agent': USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def searxng_search(query):
    """Search local SearXNG; returns list of {title, url, content} dicts."""
    q = urllib.parse.quote(query)
    data = _http_get_json(f'{SEARXNG_BASE}/search?q={q}&format=json')
    results = []
    for r in data.get('results', []):
        results.append({
            'title': r.get('title', ''),
            'url': r.get('url', ''),
            'content': r.get('content', ''),
        })
    return results


# Section 8 - GUI application (SearXNGSearchApp)


class SearXNGSearchApp:
    def __init__(self, root, pal=None):
        self.root = root
        self.root.title('SearXNG Search Tool')
        self.root.geometry('800x600')

        # theme palette (from apply_theme); tolerate absence gracefully
        if not isinstance(pal, dict):
            pal = {}
        title_fg = (pal.get('title_fg') or '').lower()
        if not re.fullmatch(r'#[0-9a-f]{6}', title_fg):
            title_fg = ''

        # Top row: search entry + buttons
        top_frame = ttk.Frame(root)
        top_frame.pack(pady=(20, 5))

        self.search_entry = ttk.Entry(top_frame, width=40)
        self.search_entry.pack(side='left', padx=10)
        self.search_entry.bind('<Return>', lambda event: self.perform_search())

        self.search_button = ttk.Button(top_frame, text='Search',
                                        command=self.perform_search)
        self.search_button.pack(side='left', padx=(5, 20))

        self.start_button = ttk.Button(top_frame, text='Start SearXNG',
                                       command=self.start_searxng)
        self.start_button.pack(side='left')

        # Status label to show current state (theme source on the right side)
        status_row = ttk.Frame(root)
        status_row.pack(pady=5)
        self.status_label = ttk.Label(status_row, text='Checking...')
        if title_fg:  # match the window header (title bar) text color
            try:
                self.status_label.config(foreground=title_fg)
            except Exception:
                pass
        self.status_label.pack(side='left', padx=(10, 20))

        # Results area: two visible columns - link name (title), then URL - with
        # clear space between them and a straight vertical divider line running
        # down that gap. A single click on a row opens its URL in the system
        # browser (debounced so an accidental double-click does not open twice).
        results_wrap = ttk.Frame(root)
        results_wrap.pack(expand=True, fill='both', padx=20, pady=(5, 10))

        def build_tree():
            tree = ttk.Treeview(results_wrap, columns=('title', 'gap', 'url'),
                                show='headings')
            tree.heading('title', text='Result')
            tree.heading('gap', text='')
            tree.heading('url', text='URL')
            # title and URL share the remaining width; gap is a fixed divider slot
            tree.column('title', minwidth=160, stretch=True)
            tree.column('gap', width=24, minwidth=24, stretch=False)
            tree.column('url', minwidth=200, stretch=True)
            # row opens and divider tracking are bound per-tree so a rebuilt
            # tree (created on each search) keeps both working
            tree.bind('<Button-1>', self._open_selected)
            tree.bind('<Configure>', lambda e: self._place_divider())
            return tree

        # keep a reference so searches can rebuild the tree at window size
        self._build_tree = build_tree
        self.results_tree = build_tree()
        vsb = ttk.Scrollbar(results_wrap, orient='vertical')
        self._results_vsb = vsb
        self.results_tree.configure(yscrollcommand=vsb.set)
        vsb.configure(command=self.results_tree.yview)
        vsb.pack(side='right', fill='y')
        self.results_tree.pack(side='left', fill='both', expand=True)

        # divider line: a 2px frame centered in the gap column, spanning from just
        # below the heading bar to the bottom of the tree body. It is a child of
        # results_wrap (not the tree), so it never scrolls with the rows; its color
        # mixes the window text toward the view background so it reads as a rule
        self._line_color = (pal.get('window_fg') or '#808080').lower()
        if not re.fullmatch(r'#[0-9a-f]{6}', self._line_color):
            self._line_color = '#808080'
        view_bg_hex = pal.get('view_bg') or ''
        if re.fullmatch(r'#[0-9a-f]{6}', view_bg_hex.lower()):
            r1, g1, b1 = (int(self._line_color[i:i + 2], 16) for i in (1, 3, 5))
            vb = view_bg_hex.lower()
            r2, g2, b2 = (int(vb[i:i + 2], 16) for i in (1, 3, 5))
            self._line_color = '#%02x%02x%02x' % ((r1 + r2) // 2,
                                                  (g1 + g2) // 2,
                                                  (b1 + b2) // 2)
        self._divider = tk.Frame(results_wrap, bg=self._line_color, width=2,
                                 highlightthickness=0, bd=0)

        # wheel scrolling is bound to the root window so it keeps working when a
        # search rebuilds the tree; row opens and divider tracking are bound on
        # each tree inside build_tree()
        self.root.bind_all('<Button-4>', lambda e: self._wheel_scroll(-3))
        self.root.bind_all('<Button-5>', lambda e: self._wheel_scroll(3))
        self.root.bind_all('<MouseWheel>',
                           lambda e: self._wheel_scroll(-1 if e.delta > 0 else 1))

        # debounce timestamp shared with open_url()
        self._last_open_ts = 0.0

        threading.Thread(target=self._initial_health_check, daemon=True).start()

    def _set_status(self, text):
        self.root.after(0, lambda: self.status_label.config(text=text))

    def _initial_health_check(self):
        if check_searxng():
            self._set_status('SearXNG running')
        else:
            # auto-start the backend on app launch; status tracks progress
            threading.Thread(target=self._auto_start, daemon=True).start()

    def _launch_process(self):
        """Spawn the detached venv server. Returns an exception or None."""
        try:
            env = dict(os.environ)
            env['SEARXNG_SETTINGS_PATH'] = SETTINGS_PATH
            log_handle = open(LOG_FILE, 'ab')
            subprocess.Popen(
                [os.path.join(SEARXNG_DIR, '.venv/bin/python'), '-m', 'searx.webapp'],
                cwd=SEARXNG_DIR, env=env, stdout=log_handle, stderr=subprocess.STDOUT,
                start_new_session=True)
        except Exception as e:
            return e
        return None

    def _auto_start(self):
        err = self._launch_process()
        if err is not None:
            self.root.after(0, lambda m=str(err): messagebox.showerror(
                'Start SearXNG', f'Failed to launch:\\n{m}'))
            return
        self._wait_for_searxng()

    def start_searxng(self):
        """Launch the native venv server detached; log goes to LOG_FILE."""
        if check_searxng():
            messagebox.showinfo('Start SearXNG', 'SearXNG is already running.')
            return
        err = self._launch_process()
        if err is not None:
            messagebox.showerror('Start SearXNG', f'Failed to launch: {err}')
            return
        threading.Thread(target=self._wait_for_searxng, daemon=True).start()

    def _wait_for_searxng(self):
        self._set_status('Starting SearXNG...')
        for _ in range(30):
            if check_searxng():
                self._set_status('SearXNG running')
                return
            time.sleep(1)
        self._set_status('SearXNG did not start - see ' + LOG_FILE)

    def perform_search(self):
        query = self.search_entry.get().strip()
        if not query:
            messagebox.showwarning('Search Error', 'Please enter a search query.')
            return

        self.status_label.config(text='Searching...')
        # clear rows; the packed tree keeps its size, and stretched columns
        # redistribute on their own when the window is resized
        self._clear_results()
        self._add_result_row('Searching...', '')

        threading.Thread(target=self._search_background, args=(query,),
                         daemon=True).start()

    def _search_background(self, query):
        try:
            results = searxng_search(query)
        except Exception as e:
            self.root.after(0, lambda m=str(e): messagebox.showerror(
                'Search Error', f'Failed to search:\\n{m}\\nStart SearXNG.'))
            return
        self.root.after(0, lambda r=results: self._show_results(r))

    def _wheel_scroll(self, units):
        self.results_tree.yview_scroll(units, 'units')

    def _rebuild_results_tree(self):
        # recreate the tree so it is sized to the current window; column widths
        # are then exact and the divider line lands on a true straight edge.
        old = getattr(self, 'results_tree', None)
        if old is not None:
            try:
                old.destroy()
            except Exception:
                pass
        self.results_tree = self._build_tree()

    def _place_divider(self):
        # center the 2px line in the gap column. When a row is visible, Tcl's
        # bbox gives the true column boundaries; otherwise compute from widths -
        # title and URL stretch equally, so each gets half of what is left after
        # the fixed-width gap (the tree is rebuilt at window size on every search)
        line_w = self._divider.winfo_reqwidth()
        h = self.results_tree.winfo_height()
        if h <= 0:
            return
        x = None
        try:
            first = self.results_tree.get_children()[0]
            box = self.results_tree.bbox(first, 'gap')
            if box and int(box[2]) > line_w:
                gx, gw = int(box[0]), int(box[2])
                x = max(gx + (gw - line_w) // 2, 0)
        except Exception:
            pass
        if x is None:
            try:
                total_w = max(self.results_tree.winfo_width(), 50)
                gap_req = int(self.results_tree.column('gap', 'width')) or 24
                title_w = max((total_w - gap_req) // 2, 160)
            except Exception:
                return
            x = title_w + (gap_req - line_w) // 2
        if x < 0:
            return
        try:
            self._divider.place(x=x, y=0, width=line_w, height=h)
        except Exception:
            pass

    def _clear_results(self):
        self.results_tree.delete(*self.results_tree.get_children())

    def _add_result_row(self, title, url):
        return self.results_tree.insert('', 'end',
                                        values=(title[:120], '', url or ''))

    def _open_selected(self, event=None):
        tree = self.results_tree
        # identify the row under the cursor first; Treeview's own Button-1
        # binding updates selection/focus only after this handler runs
        iid = ''
        if event is not None and hasattr(event, 'y'):
            try:
                iid = tree.identify_row(int(getattr(event, 'y', 0))) or ''
            except Exception:
                iid = ''
        if not iid:
            sel = list(tree.selection())
            if not sel and str(tree.focus()):
                sel = [str(tree.focus())]
            iid = sel[0] if sel else ''
        if not iid:
            return
        values = tree.item(iid, 'values') or []
        # columns: title(0), divider gap(1), url(2)
        url = (values[2] if len(values) > 2 else '') or ''
        if isinstance(url, str) and url.startswith('http'):
            self.open_url(url)
        elif url:
            self._set_status('No URL for this result')

    def _show_results(self, results, note=None):
        self._clear_results()
        if not results:
            text = 'No results' + (f' ({note})' if note else '')
            self.status_label.config(text=text)
            self._place_divider()
            return
        for r in results:
            title = (r['title'] or '(no title)').strip()[:120]
            self._add_result_row(title, r['url'])
        text = f'{len(results)} result(s) - click a result to open it'
        if note:
            text += f' | {note}'
        self.status_label.config(text=text)
        # rows were just added (inserting does not fire Configure), so re-center
        # the divider line on the real column boundaries now that they exist
        self._place_divider()

    def open_url(self, url):
        now = time.time()
        if now - self._last_open_ts < 0.4:
            return
        if isinstance(url, str) and url.startswith('http'):
            self._last_open_ts = now
            webbrowser.open(url)  # new tab in the system default browser


# Section 9 - Entry point (build window, apply theme, run the GUI loop)


if __name__ == '__main__':
    root = tk.Tk()
    pal = apply_theme(root)
    app = SearXNGSearchApp(root, pal)
    root.mainloop()
