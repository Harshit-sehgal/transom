# Transom

Transom installs and runs Windows apps on Linux, each one in its own sandbox, and keeps them up to date from the
publisher's own update server.

It was written to run the [Aside](https://aside.com) browser, which is made for Windows and macOS only. It also runs
other programs that plain Wine has trouble with, above all apps built with WinUI 3 and apps that come as an MSIX package.

    transom install aside            # by name: Transom knows where Aside comes from and checks its signature
    transom install Setup.exe        # or any .exe, .msi, .msix, .appx or .zip
    transom run aside                # or from the app menu
    transom update --all

What is in it:

- **A patched Wine 11.22** (the "runtime"). It builds on [wine-uwp](https://github.com/designgears/wine-uwp) and adds about
  100 patches. [docs/ASIDE.md](docs/ASIDE.md) describes the two that Aside needed.
- **A launcher** in Python with no dependencies outside the standard library. It gives every app its own Wine folder and
  its own [bubblewrap](https://github.com/containers/bubblewrap) sandbox, adds it to the app menu, and installs updates.

It is not an emulator and has no Windows in it, so you need no Windows licence. The app itself is not included either: it
is downloaded from its publisher when you install it, and the publisher's terms apply to it.

## What you need

- A PC with an Intel or AMD processor (x86-64).
- glibc 2.38 or newer: Ubuntu 24.04, Debian 13, Fedora 39, or anything later. Arch works too.
- A desktop with X11, or Wayland with XWayland (the default on GNOME and KDE).
- `bubblewrap`, `xdg-dbus-proxy`, `python3`, `openssl`, `cabextract`, `zstd`, `curl` and `fontconfig`. The installer names
  the ones that are missing, with the command that adds them.
- About 1 GB for the runtime, and 1 to 3 GB for each app.

Developed and tested on Pop!_OS 24.04 (GNOME on Wayland, Intel and NVIDIA graphics). Other systems are untested so far.

## Install

Download `install.sh` from the release page and run it:

    bash install.sh

It installs for your user only, asks for no password and changes no system setting. It checks the downloads against the
release's checksums. `install.sh --rollback` returns to the version before; `install.sh --uninstall` removes Transom and
keeps your apps.

`transom doctor` says whether everything is in place. On Ubuntu 24.04 and later, sandboxes may be switched off for
programs without an AppArmor profile; the installer and `doctor` tell you how to allow it.

## Use

    transom install FILE_OR_NAME [--name NAME]
    transom run NAME [FILES or LINKS]
    transom list
    transom update [NAME | --all]
    transom auto-update on|off|status
    transom stop NAME
    transom logs NAME
    transom remove NAME

`transom --help` lists all of them.

**Your files.** An app sees your Downloads folder. A file that you open with `transom run NAME FILE` is visible too, but only that
one file: some programs cannot save to it, because they write a new file beside it. To work on files elsewhere, add their
folder to `"share"` (below).

**Updates.** For an app with a recipe, such as Aside, Transom asks the publisher's update server every five hours, as the
Windows version does, checks the publisher's signature, and runs the publisher's installer. If the app is open, the new
version is used at its next start. Apps without a recipe update themselves if they can; otherwise install the new version
by hand.

**Settings** are in `~/.local/share/transom/apps/NAME/app.json`. They take effect at the next start. An app follows the light or dark
style of the desktop, also while it is open.

| setting | default | what it does |
|---|---|---|
| `"downloads"` | `"rw"` | your Downloads folder: `"rw"`, `"ro"` (read only) or `false` |
| `"share"` | `[]` | more folders the app may read and write |
| `"microphone"` | `false` | `true` lets the app record sound (the Aside recipe sets it, for voice input) |
| `"camera"` | `false` | `true` lets the app use the camera |
| `"network"` | `true` | `false`: no network at all |
| `"x11"` | shared | `"isolated"`: a screen of its own, so that the app cannot watch other windows or your typing |
| `"notifications"` | `true` | `false`: no desktop notices |
| `"theme"` | the desktop's | `"dark"` or `"light"`: keep these colours; `false`: leave the app's Windows setting alone |
| `"browser"` | `false` | `true`: offer the app as a web browser in the desktop's settings |
| `"args"`, `"env"` | empty | extra arguments and environment variables for every start |
| `"block_hosts"` | `[]` | host names that the app cannot look up |

## What works

Tested on 2026-12-23 with this runtime. "Runs" means that it installed, started and showed its normal window. It does not
mean that every function was tried.

| App | Kind | Result |
|---|---|---|
| Aside | Chromium browser, WinUI 3 | Runs. Sign-in, browsing, video formats, updates tested: [docs/ASIDE.md](docs/ASIDE.md) |
| Dia | Chromium browser, MSIX | Runs |
| Obsidian | Electron | Runs |
| VLC, Notepad++, Everything, SumatraPDF, WinSCP | installers (.exe) | Run |
| 7-Zip | .msi | Runs |
| PuTTY | single .exe | Runs |
| Windows Terminal | WinUI from the system | Does not start: it needs a part of Windows (`Windows.UI.Xaml`) that Wine does not have |

## What cannot work

- **Mac apps.** No program runs today's graphical Mac apps on Linux ([docs/RESEARCH.md](docs/RESEARCH.md) has the details).
- **Kernel drivers:** most antivirus programs, VPN clients with their own driver, and games with kernel anti-cheat.
- **Windows Hello, TPM keys and hardware copy protection.** Films in 4K from streaming services, for example.
- **Apps that exist only in the Microsoft Store** and check their licence there.
- **Printing directly.** The sandbox hides the printers. Save as PDF in Downloads and print it from Linux.
- **ARM computers.** The runtime is built for x86-64.

For games, use Steam with Proton. It is made for them and Transom is not.

## Is it safe?

An app cannot see your home folder, your SSH keys, your other apps or the desktop's services. It can use the network, your
Downloads folder and, unless you isolate it, the X11 screen, where any program can watch the others.
[SECURITY.md](SECURITY.md) says what the sandbox stops and what it does not. Please read it before you use a browser
for important accounts or run a program that you do not trust.

## Build it yourself

    scripts/build-wine                    # the runtime, in Docker; under half an hour on a fast laptop
    scripts/make-release 0.1.2            # the release files, in ./dist
    ./install.sh --local dist

    python3 -m unittest discover -s tests   # offline tests, about two minutes
    tests/e2e.sh                            # real programs in the real runtime

The Wine changes are patch files in `wine/patches`; `scripts/fetch-wine` applies them to the Wine source, and
`scripts/export-patches` writes them again after a change.

To add an app that updates itself through the same system as Chromium (Omaha 4), copy `recipes/aside.json`.

## Licence

The launcher is LGPL-2.1-or-later. The runtime as a whole is LGPL-3.0-or-later. [NOTICE.md](NOTICE.md) lists every part and
where it comes from. Transom is not affiliated with Aside, WineHQ, CodeWeavers or Microsoft. Please do not report problems
with it to them.
