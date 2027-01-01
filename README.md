# Transom

Transom installs and runs Windows apps on Linux, each one in its own sandbox, and keeps them up to date.

    transom search krita
    transom install krita            # any app of the public winget catalogue, by name
    transom install aside            # an app that Transom has a recipe for
    transom install Setup.exe        # or a file: .exe, .msi, .msix, .appx or .zip
    transom run krita                # or from the app menu
    transom update --all

![Transom installs Notepad++ with one command and opens it. A Python file is written and saved there, and runs in the Linux terminal. Then WinMerge, IrfanView, ShareX, 7-Zip and HandBrake, each in its own sandbox](docs/demo.gif)

Real recordings from an earlier release (Transom 0.2.1), with animation around them. The parts that are sped up say so; that installation took 24 seconds.

It is an alternative to plain Wine, Bottles and similar tools. What is different:

- **Apps that Wine cannot run.** The Wine in it carries 192 patches on top of [wine-uwp](https://github.com/designgears/wine-uwp).
  Together they make the [Aside](https://aside.com) browser run, and other apps that are built with WinUI 3 or packed as MSIX. They
  also repair things in new versions of Firefox, Krita, ShareX, Git for Windows and others.
- **Apps by name.** You do not look for installers. Transom reads the catalogue of Microsoft's `winget`, which has thousands of
  apps, downloads the installer from its publisher and checks it.
- **The parts of Windows that an app needs.** WebView2, the Windows App SDK, .NET and Visual C++ runtimes are fetched from Microsoft
  when an app asks for them, and are kept up to date with it.
- **Native Wayland and Linux file portals.** 24 reviewed apps automatically use native Wayland (with clipboard, drag and drop,
  per-monitor scaling and window activation), and reviewed editors and viewers use native Linux file dialogs through
  `xdg-desktop-portal`. See [Desktop integration](docs/DESKTOP.md).
- **Fast kernel sync (`ntsync`).** On Linux 6.14 and later, the runtime is built to use `/dev/ntsync` for faster Windows locks
  and events.
- **Fast installs and updates.** Transom reuses an automatic clean prefix template (`transom prepare`), refreshes prefixes in
  the background when the runtime updates, caches the `winget` catalogue, resumes interrupted downloads, and checks for new app
  versions every few hours.
- **A sandbox.** Each app gets its own Wine folder and [bubblewrap](https://github.com/containers/bubblewrap) sandbox. By
  default it sees your Downloads folder and nothing else of your home folder.
- **Optional GTK 4 manager and attested releases.** Install the desktop UI with `install.sh --manager`, or require GitHub
  build provenance attestations with `install.sh --verify` ([docs/RELEASE.md](docs/RELEASE.md)).

What is in it:

- **A patched Wine 11.22** (the "runtime"). It builds on [wine-uwp](https://github.com/designgears/wine-uwp) and adds
  192 patches. Most were made for Transom. One is a later fix from Wine itself. Four of them bring in work from wine-ultimate, qwilight-linux and wine-pogue, among it the
  graphics code that WinUI 3 windows need: [NOTICE.md](NOTICE.md) names the authors. [docs/ASIDE.md](docs/ASIDE.md) describes the
  patches that Aside needed.
- **A launcher** in Python with no dependencies outside the standard library. It gives every app its own Wine folder and
  its own [bubblewrap](https://github.com/containers/bubblewrap) sandbox, adds it to the app menu, and installs updates.

Transom is free software: the launcher is LGPL-2.1-or-later and the patched runtime as a whole is LGPL-3.0-or-later
(`COPYING.LIB`, `COPYING.LESSER`, `COPYING`, [NOTICE.md](NOTICE.md)). It is not an emulator and has no Windows in it, so you
need no Windows licence. The app itself is not included either: it is downloaded from its publisher when you install it, and
the publisher's terms apply to it.

## How it compares to Wine, Bottles and Lutris

| | Transom | Plain Wine | Bottles | Lutris |
|---|---|---|---|---|
| **Sandbox per app** | Separate Wine prefix + `bubblewrap` sandbox + D-Bus/audio filters per app | Manual prefixes; full access to your home folder by default | Separate prefixes; Flatpak sandbox covers Bottles as a whole | Separate prefixes; no built-in per-app filesystem sandbox |
| **App & runtime installs** | `winget` catalogue by name + local installers; fetches WebView2, Windows App SDK, .NET and VC++ | Manual installers and `winetricks` | Local installers, community installers and dependency list | Community install scripts and game store integrations |
| **Wine runtime** | Wine 11.22 + `wine-uwp` + 192 patches (WinUI 3/MSIX, Wayland, file portals, `ntsync`) | Upstream Wine | Managed Wine / Soda / Proton runners | Managed Wine / Proton / emulator runners |
| **Updates** | Checks `winget`, recipes and Microsoft runtimes automatically | Manual | Manual / app's own updater | Store / app updaters |
| **Trade-offs** | Built for desktop apps, CLI-first (optional GTK 4 manager); young and not made for games | Full manual control, no extra layer | Mature GUI and broad presets; no `winget` or UWP/WinUI 3 runtime | Built for games and stores, not desktop app sandboxing |

## What you need

- A PC with an Intel or AMD processor (x86-64).
- glibc 2.38 or newer: Ubuntu 24.04, Debian 13, Fedora 39, or anything later. Arch works too.
- X11/XWayland or native Wayland (selected automatically for 24 reviewed apps, or per app with `--display wayland`). See [Desktop integration](docs/DESKTOP.md).
- `bubblewrap`, `xdg-dbus-proxy`, `python3`, `openssl`, `cabextract`, `zstd`, `curl` and `fontconfig`. The installer names
  the ones that are missing, with the command that adds them.
- About 1 GB for the runtime, and 1 to 3 GB for each app.

Developed on Pop!_OS 24.04 (GNOME on Wayland, Intel and NVIDIA graphics). Installing Transom and running an app was also tried on
Ubuntu 24.04, Debian 13, Fedora 45, Arch Linux and openSUSE Tumbleweed, in containers.

A normal desktop has the libraries that the runtime uses. On a small installation some can be missing: `transom doctor` says which,
and [docs/PACKAGES.md](docs/PACKAGES.md) has the full list for each system.

## Install

    curl -fLO https://github.com/Harshit-sehgal/transom/releases/latest/download/install.sh
    bash install.sh

It installs for your user only, asks for no password and changes no system setting. It checks the downloads against the
release's checksums. `install.sh --rollback` returns to the version before; `install.sh --uninstall` removes Transom and
keeps your apps.

`transom doctor` says whether everything is in place. On Ubuntu 24.04 and later, sandboxes may be switched off for
programs without an AppArmor profile; the installer and `doctor` tell you how to allow it.

Linux 6.14 and later has a part, `ntsync`, that makes locks and events of Windows programs much faster. Many systems do not load it
by themselves. If yours has it but did not load it, `doctor` gives the command.

## Use

    transom search WORDS
    transom install FILE_OR_NAME [--name NAME]
    transom run NAME [FILES or LINKS]
    transom list
    transom update [NAME | --all]
    transom auto-update on|off|status
    transom stop NAME
    transom backup NAME PATH
    transom restore NAME PATH
    transom prepare
    transom logs NAME
    transom remove NAME

`transom --help` lists all of them.

**Backup and recovery.** Close the app and run `transom backup APP PATH` to save its private data and settings.
Use `transom restore APP PATH` for a missing installation. Only restore trusted archives.
See [recovery](docs/RECOVERY.md) for the scope of a backup and how to prepare a fresh Wine environment ahead of time.

**Optional GTK manager.** With a release that includes the manager, use
`./install.sh --manager` and open Transom Manager from the app menu or run `transom-manager`. It requires GTK 4 and PyGObject
(`gir1.2-gtk-4.0` and `python3-gi` on Ubuntu). From a source checkout, run
`tools/transom-manager` against your installed apps. Install local apps, search, back up, restore, switch runtimes, adjust desktop
settings, grant folder access or repair missing launchers. The [manager guide](docs/MANAGER.md)
explains confirmation and recovery. The launcher works independently of GTK.

**Verified releases.** For a tagged build with GitHub attestations, follow the
[verification guide](docs/RELEASE.md) to verify the installer before running it
and require provenance for the release manifest.

**Testing a different Wine build.** `transom runtime list` shows installed builds and the apps that depend on them.
You can pin one app to a local build and keep a rollback copy. See [Runtime management and real-app tests](docs/RUNTIMES.md)
for switching, recovery and importing local results with `transom compatibility`.

**Desktop integration.** Run `transom doctor --desktop` to inspect your session. Try
`transom run putty --display wayland` for one launch. [Desktop integration](docs/DESKTOP.md)
covers automatic Wayland selection, native file dialogs, Open With, scaling and autostart.
[Remembered documents](docs/DOCUMENTS.md) covers one-time access, remembered files and recovering staged edits.
Use `transom test desktop NAME --guided` to record local observations on your desktop.
See [framework checks](docs/FRAMEWORKS.md) for Win32, WinForms and WPF coverage.

**Your files.** An app normally sees Downloads. Use `transom permissions deny NAME downloads` to hide it.
Open a file with `transom run NAME -- FILE` or register an editor with `transom desktop associate NAME text/plain`.
The Documents portal can pass individual files to a running app. A shared working folder supports
editors that save by replacing a file, even without that portal.
Use `transom permissions grant NAME DIRECTORY` only for folders you trust the app to change.

**Updates.** Transom looks for new versions every five hours. It starts to do that with the first app that has a source for
updates; `transom auto-update off` stops it.

- Apps with a recipe, such as Aside: Transom asks the publisher's update server, as the Windows version does, checks the
  publisher's signature and runs the publisher's installer.
- Apps of the winget catalogue: Transom installs the new version that the catalogue names, after a check of its SHA-256.
  This also covers apps that you installed from a file, if the catalogue has them.
- WebView2 and Microsoft's frameworks are updated together with the app that uses them.
- Other apps update themselves if they can.

If an app is open, the new version is used at its next start.

**Settings** are in `~/.local/share/transom/apps/NAME/app.json`. They take effect at the next start. An app follows the light or dark
style of the desktop, also while it is open. Most access, desktop and runtime options can be changed without editing JSON by hand:

- `transom desktop set NAME KEY VALUE`: `display`, `file-picker`, `scaling`, `theme`, `tray`, `warm-start`, `window-identity`, `wpf-rendering` ([docs/DESKTOP.md](docs/DESKTOP.md)).
- `transom permissions ...`: `downloads`, folder grants (`share`), `network`, `microphone`, `camera`, `printers`, `notifications` ([docs/DESKTOP.md](docs/DESKTOP.md#manage-access)).
- `transom runtime ...`: pin or switch an app's Wine build, roll back, or recover ([docs/RUNTIMES.md](docs/RUNTIMES.md)).

| setting | default | what it does |
|---|---|---|
| `"downloads"` | `"rw"` | your Downloads folder: `"rw"`, `"ro"` (read only) or `false` (`transom permissions`) |
| `"share"` | `[]` | more folders the app may read and write (`transom permissions grant` / `revoke`) |
| `"microphone"` | `false` | `true` lets the app record sound (the Aside recipe sets it, for voice input) |
| `"camera"` | `false` | `true` lets the app use the camera |
| `"network"` | `true` | `false`: no network at all |
| `"x11"` | shared | `"isolated"`: a screen of its own, so that the app cannot watch other windows or your typing |
| `"printers"` | `false` | `true` lets the app print. It can then also use the settings of the print system (CUPS) that your user may change |
| `"updates"` | `true` | `false`: Transom never updates this app |
| `"notifications"` | `true` | `false`: no desktop notices |
| `"theme"` | the desktop's | `"dark"` or `"light"`: keep these colours (also sets a dark resize border for custom-caption apps); `false`: leave the app's Windows setting alone (`transom desktop set NAME theme ...`) |
| `"browser"` | `false` | `true`: offer the app as a web browser in the desktop's settings |
| `"args"`, `"env"` | empty | extra arguments and environment variables for every start |
| `"hangwatch"` | `false` | `true`: write thread stacks to the log when a window stops answering, for debugging hangs |
| `"ntsync"` | `true` | `false`: run without the fast locks of the kernel (`/dev/ntsync`), if an app hangs with them |
| `"block_hosts"` | `[]` | host names that the app cannot look up |
| `"desktop"` | `{}` | nested desktop preferences (`display`, `file_picker`, `scaling`, `theme`, `tray`, `warm_start`, `window_identity`, `wpf_rendering`); manage with `transom desktop set` |

## What works

The table below was originally smoke-tested on 2026-12-23 on the earlier runtime; "Runs" means that it installed, started and
showed its normal window, not that every function was tried. The current 192-patch runtime is verified continuously in CI with
unit tests, Wayland/X11 desktop probes (file portals, clipboard, drag and drop, scaling, tray, window activation) and an
automated compatibility lab covering 24 reviewed apps ([docs/DESKTOP.md](docs/DESKTOP.md), [docs/RUNTIMES.md](docs/RUNTIMES.md)).

| Kind | Apps that run |
|---|---|
| Browsers | Aside (sign-in, video, updates tested: [docs/ASIDE.md](docs/ASIDE.md)), Dia, Firefox, Brave, Microsoft Edge |
| Electron, WebView2 and Tauri | Obsidian, Visual Studio Code, Cursor, GitHub Desktop, Joplin, draw.io, pot, DevToys |
| The same, seen up to the login page | Discord, Slack, Notion, Figma, Postman, Signal, Spotify, Bitwarden, Claude, Steam |
| Qt, GTK, Java, Avalonia | VLC, Krita, Inkscape, LibreOffice, Anki, MuseScore, Audacity 4, KeePassXC, qBittorrent, Telegram, CherryTree, GIMP, Meld, calibre, DB Browser for SQLite, JabRef, ILSpy, OpenUtau |
| .NET and classic Windows programs | ShareX, ScreenToGif, Greenshot, HandBrake, Notepad++, 7-Zip, WinSCP, PuTTY, Rufus, SumatraPDF, IrfanView, Everything, WinDirStat, foobar2000, AIMP, WinMerge, KeePass, Ditto, MPC-HC, Rainmeter, ImageGlass, Mp3tag, HeidiSQL, AutoHotkey |
| Others | Git for Windows (Git Bash, Git CMD, Git GUI), WezTerm, Thunderbird, Sublime Text, Blender 5.3 (Vulkan), Zoom (up to the login page), Zotero, LocalSend |

What did not go well:

| App | |
|---|---|
| OBS Studio | It says that it found Wine and is not supported there. It starts after "Launch Anyway"; recording was not tried |
| PowerToys | It starts and shows its tray icon. Its tools were not tried; those that change how Windows itself works cannot do so here |
| Rufus | Its window opens, but it cannot write USB sticks: the sandbox has no disks |
| PowerShell | PowerShell 7 runs as an app of its own (`transom install Microsoft.PowerShell`). It is not part of the runtime: where another app opens a PowerShell prompt, such as the terminal of Visual Studio Code, it gets `cmd.exe` |
| Wireshark | It opens, but it cannot record network traffic: that needs rights that the sandbox does not give |
| Windows Terminal | Does not start: it needs a part of Windows (`Windows.UI.Xaml`) that Wine does not have |
| paint.net | Does not start: it needs Direct2D effects that Wine does not have |

If an app does not run, `transom logs NAME` shows what it said. Please open an issue with that and the name of the app.

## What cannot work

- **Mac apps.** No program runs today's graphical Mac apps on Linux ([docs/RESEARCH.md](docs/RESEARCH.md) has the details).
- **Kernel drivers:** most antivirus programs, VPN clients with their own driver, and games with kernel anti-cheat.
- **Windows Hello, TPM keys and hardware copy protection.** Films in 4K from streaming services, for example.
- **Apps that exist only in the Microsoft Store** and check their licence there.
- **ARM computers.** The runtime is built for x86-64.

For games, use Steam for Linux with Proton. It is made for them and Transom is not.

## Is it safe?

By default, an app can use the network, Downloads, the display and any documents you open with it.
Shared X11 allows programs to watch other X11 windows. Native Wayland exposes your compositor's protocols.
[SECURITY.md](SECURITY.md) says what the sandbox stops and what it does not. Please read it before you use a browser
for important accounts or run a program that you do not trust.

## Help to make it better

Transom is young. It was developed on one laptop, so what happens on yours is worth knowing. You can help without writing code:
try the app that keeps you on Windows, and [say how it went](https://github.com/Harshit-sehgal/transom/issues/new?template=report.yml),
good or bad. [docs/TESTING.md](docs/TESTING.md) has the steps; they take about ten minutes. [CONTRIBUTING.md](CONTRIBUTING.md) says how to
change the launcher or Wine, and the [issues](https://github.com/Harshit-sehgal/transom/issues) marked "help wanted" are a place to start.

## How it was made

Transom is written with heavy use of AI tools. Many earlier commits and patches note this in a `Co-Authored-By` line; other commits
and later Wine patches do not. The Wine project does not accept code written by AI, so do not send these patches to it.

## Build it yourself

    scripts/build-wine                    # the runtime, in Docker; under half an hour on a fast laptop
    scripts/make-release 0.5.0            # the release files, in ./dist
    ./install.sh --local dist

    python3 -m unittest discover -s tests   # offline tests, about four minutes
    tests/e2e.sh                            # real programs in the real runtime

The Wine changes are patch files in `wine/patches`; `scripts/fetch-wine` applies them to the Wine source, and
`scripts/export-patches` writes them again after a change.

To add an app that updates itself through the same system as Chromium (Omaha 4), copy `recipes/aside.json`.

## Licence

The launcher is LGPL-2.1-or-later (`COPYING.LIB`, `LICENSE`). The patched runtime as a whole is LGPL-3.0-or-later
(`COPYING.LESSER`, `COPYING`) because one Wine patch derives from an LGPL-3.0-or-later source. [NOTICE.md](NOTICE.md) lists
every part and where it comes from. Transom is not affiliated with Aside, WineHQ, CodeWeavers or Microsoft. Please do not
report problems with it to them.
