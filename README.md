# TODDs Search Tool

A small desktop search tool (Python + tkinter). Type a query, get results in a
list, click one to open it in your browser.

Fully keyless and local: every query goes to the bundled SearXNG instance at
`http://localhost:8081`, which aggregates a set of upstream engines that need
no API keys (bing, mojeek, brave, luxxle, cl0q, encyclosearch, tiger, yandex,
wiby). No accounts, no tokens - the only traffic is your search query going to
those public search endpoints.

## Requirements

- Any Linux distro (the installer uses only bash, standard XDG paths and git)
- `python3` >= 3.10 with tkinter (SearXNG's setup.py requires 3.10+; the
  installer checks for you and asks if it cannot find one - or set
  `TODDS_PYTHON=/path/to/python3`)
- `git`, only if you want SearXNG installed by the script
- port **8081** must be free on this machine (if another program uses it, the
  backend will not start - stop that program or ask for help changing ports)
- **No root/superuser access is needed** - a normal install writes nothing
  outside your home folder and runs entirely as your own user. The one
  exception: if python3 itself or its tkinter module is missing on this
  machine, installing those parts goes through your distro's package manager
  (apt/dnf/pacman/zypper) which does need sudo - the installer shows you that
  exact command and asks before running it. If you decline, nothing else in
  the install needs root either; it just cannot set up the Python part for you.

## Install (3 steps)

Everything runs locally on your own machine - no account, no key, nothing is
sent anywhere at any point in the process.

1. Copy this whole folder somewhere under your home directory - for example
   `~/search_tool`. Anywhere works as long as it's inside your home area.
2. Open a terminal in that folder (most file managers have "Open Terminal
   Here"; otherwise run `cd ~/search_tool` from any open terminal).
3. Run:

       bash install_todds_search_tool_v1.11.sh

   The installer first shows you exactly what it will install (app menu
   launcher, desktop launcher, local SearXNG backend) and asks if you want to
   continue - answer Y there, then one more question: let it set up the local
   search backend (takes a few minutes, downloads SearXNG once). When it
   prints "Done." you are finished; find "TODDs Search Tool" in your app menu
   or on your desktop.

If step 3 says "Permission denied", run `chmod +x install_todds_search_tool_v1.11.sh`
once, then try again (the `bash install_...sh` form above never needs chmod).
The installer checks your Python first: if it is missing something fixable -
like the tkinter module - it shows you exactly what it wants to install and
asks before running anything; just confirm with Y and enter your password when
asked. If it cannot fix things automatically (usually an old system Python),
it prints plain-English options for that case instead of guessing.

What the installer does (keyless only - no API keys are read, written or required):

- first shows you what it will install and asks if you want to continue;
  answer anything other than Y/N/yes aborts before touching anything. In a
  non-interactive session (no terminal attached) it also aborts rather than
  guessing yes for you

- checks your python3 has tkinter and is >= 3.10; if something fixable is
  missing it offers to install it through your distro's package manager
  (apt/dnf/pacman/zypper) after showing you the exact command - only with your
  confirmation, or it prints what to do instead of guessing

1. **App menu launcher.** Writes `~/.local/share/applications/todds-search-tool.desktop`
   so the tool appears in your application menu under Utility. Log out/in if it
   does not show up immediately.

2. **Desktop launcher (optional).** Copies the same entry to your Desktop and
   marks it trusted where the desktop environment supports that automatically
   (GNOME via gio, KDE Plasma via kwriteconfig). If your DE still asks, right-
   click the icon once and choose "Trust File".

3. **SearXNG backend.** Answer `Y` at the prompt to install a local SearXNG
   instance: it clones upstream into `searxng/`, builds its own virtualenv,
   installs packages, writes the keyless settings (locked with keep_only to the
   nine verified no-key engines), starts the server on port 8081 and waits for
   it to answer. Log file: `searxng-setup/searxng.log`.

**Everything that leaves this machine during install or use, complete list:**
- Install time only (if you answered Y): downloading SearXNG source from
  github.com/searxng/searxng and its Python packages from pypi.org. Nothing is
  uploaded; no telemetry of any kind exists in the installer or the app. If you
  accepted a python fix, your distro's package server (apt/dnf/etc.) too - once.
- Use time: each search query going to the nine upstream engines listed above,
  from this machine's IP address. Nothing else ever leaves; no analytics, no
  update checks, no crash reports.

**Re-running the installer is always safe.** It just rewrites your two launcher
files and (if you answer Y again) refreshes SearXNG in place - it never asks for
keys, never touches system files, and if a backend is already running on port 8081
it leaves that one alone.

## Stop / check the backend from a terminal

The server keeps running after you close the app (that is what makes searches
instant next time); it uses little memory while idle. To stop it:

```sh
pkill -f searx.webapp        # stops SearXNG; opening the app again starts it fresh
```

To check whether it is up, open `http://localhost:8081` in a browser (you should
see a plain "SearXNG" page) or look at the status line inside the app. The log
at `searxng-setup/searxng.log` records queries with timestamps - safe to delete or
empty it any time, even while the server is running.

## Uninstall (complete list of everything this install created)

```sh
pkill -f searx.webapp 2>/dev/null   # stop the backend first
rm -rf ~/search_tool                # your tool folder (wherever you put it)
rm ~/.local/share/applications/todds-search-tool.desktop
rm ~/Desktop/todds-search-tool.desktop
```

That is all of it - nothing was ever written outside your home area, so there is
nothing else to remove. Log out/in if the icons linger in menus (KDE: right-click
the icon first and choose "Untrust" if offered).

## Run

Launch "TODDs Search Tool" from your app menu or desktop icon, or directly:

```sh
python3 todds_search_tool.v1.15.py
```

The window adopts your desktop's own color scheme at startup (on KDE Plasma it
reads the active color-scheme file; otherwise an Adwaita/built-in palette
matching light/dark). Title bars and other decorations come from your window
manager, so they match automatically.

The status line shows the backend state ("SearXNG running", ...). If SearXNG is
not started yet it starts automatically when the app launches; a "Start
SearXNG" button in the window does the same on demand.

## Privacy notes

- No API keys anywhere: nothing to store, leak or revoke. The old Brave-key
  path was removed in v1.08; if you still have a leftover key file at
  `~/.config/todds-search-tool/brave_key.txt` it is unused and can be deleted.
- SearXNG binds to `127.0.0.1:8081` only - it is not reachable from your network.

Better than before:

- No credentials anywhere. The old setup sent every query to Brave's API with your personal subscription token - directly attributable to you, one company seeing all searches. Now nothing identifies or links you; each engine just sees an anonymous plain-HTTP request from this machine.
- Aggregation happens locally on 127.0.0.1. No third-party server ever sees the full list of your queries in one place - only SearXNG running under your own user account does.

What it doesn't do (so you don't overestimate):

- Your IP address is still visible to each upstream engine per query - SearXNG fetches from this machine, there's no proxy hiding it. That was true of the old setup too; nothing here makes you anonymous to the engines.
- searxng-setup/searxng.log records your queries with timestamps in plaintext on disk (local only). Say the word if you want me to truncate or auto-clean it.
- Opening a result still exposes that click destination's site, as normal browsing does.

Net effect: strictly less identifying information leaves this machine than before - no account linkage, minimal per-request fingerprint surface compared to a real browser hitting nine sites directly - while your IP remains visible per query, which is the floor for any direct search without a proxy.

## Files

| File | Purpose |
| --- | --- |
| `todds_search_tool.v1.15.py` | the app (GUI + search logic), keyless; paths derive from its own location so it runs from anywhere under $HOME |
| `install_todds_search_tool_v1.11.sh` | portable installer for any Linux distro: shows what it will install and asks before doing anything, checks/offers missing python bits, launchers, SearXNG with locked keyless engine set - no keys anywhere |
