# Aside on Linux

Aside publishes its browser for macOS and Windows. This page says what kept the Windows version from running in Wine, what
Transom does about it, and what is still different from Windows. Aside's own files are not changed.

## What stopped it

**1. It hung at the start.** Aside's window is built with WinUI 3, whose runtime reads a list of its classes at the start.
Two faults in Wine met there. `ExpandEnvironmentStringsW` cut every text at 32,767 characters, and the list is longer. The
cut left the XML without its end, and Wine's XML reader (`XmlLite`) then never reported the end of the input, so the
program read the same place for ever, using a full processor core and showing no window.
Transom's Wine has neither fault (`dlls/kernelbase`, `dlls/xmllite`; checks: `wine/checks/bigexpand.c`, `xmlbig.c`).

**2. Its helper refused to start.** Aside has a background program that signs its requests with a key kept in the Windows key
store. In Wine, `ncrypt` could make a key but not keep it: opening a stored key always answered "not supported".
Transom's Wine keeps named keys, encrypted for the user in the registry, and has the key agreement calls (ECDH) that were
missing. TPM keys are reported as absent, so programs use the software store (`dlls/ncrypt`; check: `wine/checks/ncryptkeys.c`).

## Updates

Aside for Windows updates through Omaha 4, the updater of Chromium. Its background service does not fit a sandbox that exists
only while the app is open, so Transom speaks the same protocol itself (`lib/omaha.py`): it asks the same server, checks
Aside's signature, and runs Aside's own installer. If Aside is open, the new version is placed beside the old one and used at the
next start, as on Windows.

Installing Aside switches on a check every five hours. `transom auto-update off` stops it, and `transom update aside`
checks now.

## What was tested

On 2026-12-23, Aside for Windows on Pop!_OS 24.04 (GNOME on Wayland, Intel and NVIDIA graphics):

- Install from nothing, first start, and the sign-in with Google in the real browser.
- The signing key is the same after a restart.
- H.264, AAC, VP9 and AV1 playback, WebGL 2, WebAssembly, workers and HTTPS on a test page.
- Links from Linux open as a new tab. Aside's own self-test of its computer-control helper passes.
- An update from an older version folder, closed; for the open case, stock Chromium from one version to the next with the
  same installer.
- Recording: a small Windows program recorded a test tone correctly with `"microphone": true`, and was refused with `false`.

Not tested: video calls, passkeys, extensions from the store, and long tasks of the assistant.

## What is different from Windows

- **The assistant can control only what is in its own sandbox**, not your Linux programs.
- **Printers are not visible** in the sandbox. Save the page as a PDF in Downloads and print that from Linux.
- **HEVC video** does not play. Films that need hardware copy protection do not either.
- **No Windows Hello, no TPM.** Passkeys stored in Windows are not available.
- **The browser's own sandbox is not a barrier in Wine.** Please read [SECURITY.md](../SECURITY.md).
- **The right-click menu does not take the keyboard.** Use the mouse there: arrow keys and Escape do nothing. Aside keeps the browser window in the
  foreground while that menu is open and never asks for focus for the menu (seen in a trace; not compared with Windows). The other menus are
  not affected.
- **The window for choosing files** is Wine's own, and always light.
- **Memory:** up to 2.6 GB was seen with a few tabs.
- The microphone is on for Aside, for voice input. To switch it off, set `"microphone": false` in
  `~/.local/share/transom/apps/aside/app.json`. The camera is off; `"camera": true` allows it.
