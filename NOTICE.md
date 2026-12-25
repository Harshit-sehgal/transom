# Notices

Transom is a launcher (`transom`, `lib/`, `recipes/`, `shim/`) plus a patched build of Wine (the "runtime"). This file lists
where everything comes from and under which licence. Licence statements were taken from the file headers of the source
and from the upstream projects' own licence files, read on 2026-12-23, not from memory.

## What is distributed

| Part | Origin | Licence |
|---|---|---|
| Launcher: `transom`, `lib/`, `recipes/`, `shim/` (`xdg-open`, `hangwatch.c`, `theme.c`) | this project | LGPL-2.1-or-later (see `COPYING.LIB`, `LICENSE`) |
| Wine 11.22 | https://www.winehq.org, tarball `dl.winehq.org/wine/source/11.x/wine-11.22.tar.xz`, sha256 pinned in `wine/upstream.env` | LGPL-2.1-or-later (`COPYING.LIB`, `LICENSE` in the source). Wine bundles some libraries, each with its own licence: see `NOTICES.md` in the Wine source and `libs/` |
| wine-uwp v2026.12.12: the Windows App SDK / WinRT / composition work that `wine/patches/0000-wine-uwp-base.patch.xz` adds to Wine | https://github.com/designgears/wine-uwp ("Copyright 2026 wine-uwp contributors" in the file headers) | LGPL-2.1-or-later (its README and the headers of its source files) |
| wine-pogue (formerly wine-uwp), Geoff Woollams | https://github.com/geoffwoollams/wine-pogue. Used as a model for `dlls/windows.graphics/softwarebitmap.c` (header there: "Based on wine-pogue by Geoff Woollams"), without the decoder | LGPL-3.0-or-later for its patches (its `NOTICE` and `LICENCE`; its scripts are GPL-3.0-or-later and are not used). Its `NOTICE` adds an attribution term, kept verbatim below |
| wine-ultimate (ZhymabekRoman) | https://github.com/ZhymabekRoman/wine-ultimate. `dlls/windows.applicationmodel.dataexchange` (Clipboard, DataPackage) was imported from it (commit "Import the Clipboard and DataPackage classes from ZhymabekRoman/wine-ultimate") | LGPL-2.1-or-later (a Wine fork; its `LICENSE` is Wine's, and the imported files say "version 2.1 of the License, or (at your option) any later version") |
| qwilight-linux (SakkiWakki) | https://github.com/SakkiWakki/qwilight-linux. Our commit "Replace the composition stack (dcomp, d2d1, d3d11, dxgi, windows.ui.composition, input site) with the one from SakkiWakki/qwilight-linux; merge its wined3d sharing" (`wine/patches`, the commit with that subject) brings in that stack, which is based on CodeWeavers' `zhiyi/wine` branches `bug-23698-react-native*` | LGPL-2.1-or-later (its `LICENSE` is Wine's; headers in the files: "Copyright 2026 the Qwilight-on-Wine project", "Copyright Zhiyi Zhang for CodeWeavers", "Copyright 2026 Wine contributors", or Wine's own) |
| Wine's own later fix `wine/patches/0150` (Nikolay Sivov, after Wine 11.22) | https://gitlab.winehq.org/wine/wine/-/commit/50095cecee4ffe24561ec78e78d1bdc13776e81e | LGPL-2.1-or-later |
| Transom's own changes to Wine: `wine/patches/0001` and later, except `0150` and the parts of `0010`, `0012`, `0020` and `0021` that come from the projects above | this project | LGPL-2.1-or-later, the licence of the files they change |
| `wine/ntsync.h`, used to build Wine (not distributed in the runtime) | Linux 7.0, `include/uapi/linux/ntsync.h`, Elizabeth Figura for CodeWeavers | GPL-2.0 WITH Linux-syscall-note |
| Wine Mono 11.3.0 (`share/wine/mono`) | https://github.com/wine-mono/wine-mono, `wine-mono-11.3.0-x86.tar.xz` from `dl.winehq.org/wine/wine-mono/11.3.0/` (the files are those of the `.msi` whose sha256 Wine pins in `dlls/appwiz.cpl/addons.c`) | A collection, not one licence. Its `COPYING` says: Mono is GPL, LGPL and MIT X11, all of it available as LGPL or MIT X11 except `ICSharpCode.SharpZipLib` (GPL with exception) and the build-time tools; the Visual Basic libraries and winforms, wpf, System.Speech are MIT; the compiler is LGPL-2; FNA is MSPL and MIT with zlib-licensed dependencies; one Android-only file (Apache-2.0) is not built into Wine Mono. Read its `COPYING` for the full text |

No proprietary Microsoft files are distributed (Wine Mono's MIT and MS-PL components are free software, listed in its
`COPYING`). The apps themselves are not distributed either: `recipes/aside.json` names the vendor's update server
(`browser-omaha.aside.com`), and the app is downloaded from there onto your computer when you install it.

## Licence of the runtime build

The runtime (`bin/`, `lib/`, `share/` except `share/wine/mono`) is Wine with the patches listed above. Most of it is
LGPL-2.1-or-later. `softwarebitmap.c` is derived from wine-pogue, which is LGPL-3.0-or-later, so the build as a whole is
distributed under the terms of the **GNU Lesser General Public License, version 3 or (at your option) any later version**
(LGPL-2.1-or-later code may be used under version 3). `share/wine/mono` is a separate work with the licences in the
table and is distributed next to the build, not combined into it. The launcher stays LGPL-2.1-or-later.

The licence texts are in the runtime in `share/licenses/` (`COPYING.LIB`, `LICENSE`, `AUTHORS`, Wine's `NOTICES.md`
and this file).

## Source

The complete source of the runtime is: Wine 11.22 (the tarball above) plus the patch series in `wine/patches/` of this
repository at the release's tag. `scripts/fetch-wine` downloads the tarball, checks its sha256 and applies the series;
`scripts/build-wine` builds it with the recipe in `wine/Dockerfile`. `wine/patches/TREE` is the git tree id that the
patched source must have. Wine Mono's source is at https://github.com/wine-mono/wine-mono. The changes to Wine are marked as changes: each patch keeps its author line and date, and this file says that the
runtime is not an official Wine build. Do not report problems with it to WineHQ.

## Attribution kept as wine-pogue's NOTICE requires

> Based on wine-pogue by Geoff Woollams, https://github.com/geoffwoollams/wine-pogue

Wine is a trademark of its owners; this project is not affiliated with WineHQ, CodeWeavers or Microsoft.
