# Transom research (as of 2026-12-23)

Plain-English notes. Every claim has a source link. "Not found" means I searched and did not find a reliable answer. Nothing here is guessed.

Method: WebSearch (standard mode), GitHub API and `curl` checks, and a read of Aside's own pages. Search snippets are secondary sources; I say so where it matters.

## 1. macOS apps on Linux

- **Darling latest release:** v0.1.20260608 (GitHub release tag). Source: https://github.com/darlinghq/darling/releases/tag/v0.1.20260608
- **Darling activity:** The repo was last pushed 2026-12-22. Source: https://api.github.com/repos/darlinghq/darling
- **Darling licence:** GPL-3.0. Description: "Darwin/macOS emulation layer for Linux". Source: https://api.github.com/repos/darlinghq/darling
- **Darling status:** The project says it is early. Basic CLI apps work. GUI support is very limited. Source: https://phoronix.com/news/Darling-Using-AI-macOS-Linux (Phoronix, Dec 2026, reports the project's own blog posts; Steam and VLC macOS builds reported as running). Donation page quote per search summary: https://opencollective.com/darlinghq
- **Darling sandbox / AppKit / Metal / Swift:** Not found in what I read.
- **Other macOS-on-Linux layers:** Not found.
- **Apple licence (VM on non-Apple hardware):** Apple's Configurator licence says the grants "do not permit" running the software on any non-Apple-branded computer. Source: https://apple.com/legal/sla/docs/AppleConfigurator.pdf (found via search; the PDF itself was not read in full). Older macOS licences allowed up to two extra VM copies per Apple Mac the user owns. Source: https://developer.apple.com/forums/thread/845455 (a 2026 forum thread on the newer EULA's VM cap; not verified).
- **Conclusion:** Running modern Mac GUI apps such as Chromium browsers on Linux is not feasible today as far as I can find. Blockers: Darling's GUI support is very limited, and running macOS in a VM on non-Apple hardware is barred by Apple's licence.

## 2. Windows layers: what is still missing

- **Wine 11.22:** Released 13 Nov 2026. Adds AVX emulation on ARM64, address-space randomisation, 34 bug fixes. Source: https://linuxiac.com/wine-11-22-adds-avx-support-on-arm64-fixes-34-bugs/ and https://phoronix.com/news/Wine-11.22-Released
- **Wine 12.0-rc1:** Published 4 Dec 2026. rc2 on 11 Dec, bug fixes only. Stable targeted mid-January 2027. Wayland is a headline item. Source: https://www.gamingonlinux.com/2026/12/were-on-the-road-to-wine-12-0-with-a-first-release-candidate/ and https://phoronix.com/news/Wine-12.0-rc1-Released
- **Wine 11.12 Wayland:** Fractional scaling added for the Wayland driver. Source: https://www.phoronix.com/news/Wine-11.12-Released
- **Wine 11.23:** Not found.
- **Proton 11:** Stable 7 Jul 2026, built on Wine 11. Point release 11.0-3 on 24 Nov 2026. Source: https://phoronix.com/news/Proton-11.0-3-Released and https://phoronix.com/news/Proton-11.0-1
- **GE-Proton11-19:** A hotfix. It restores pieces missing from 11-18. Covers controller fallback, Wayland overlay. Source: https://www.gamingonlinux.com/2026/12/ge-proton-11-19-hotfix-released-to-fix-up-missing-patches/
- **CrossOver 26:** Released 10 Feb 2026, rebased on Wine 11.0. Mostly game and macOS focused. Source: https://phoronix.com/news/crossover-26
- **Bottles:** Latest version I found is 67.12. It adds ARM64 dev builds and .NET fixes. No release date found. Source: https://linuxiac.com/bottles-67-12-improves-windows-app-compatibility-on-linux/
- **WinUI 3 / Windows App SDK in Wine:** No Wine merge request found. Only a wxWidgets WinUI 3 backend PR (not Wine). Source: https://groups.google.com/g/wx-dev/c/ov_BdSAKegI
- **MSIX / APPX:** Wine MR 8837 (Aug 2025) adds reading of OPC packages, the first step. Later status not found. Source: https://list.winehq.org/archives/list/wine-gitlab@list.winehq.org/message/7MXV5HNMDUZCTYRQBBVJCEAZQPJKEQKS. Bug 59407 tracks apps needing APPX/AppxBundle install. Source: https://list.winehq.org/hyperkitty/list/wine-bugs@list.winehq.org/thread/IQKBDNIYRDKIVRMWIZY53XFM4JFCBDTT/
- **ALPC (NtAlpcConnectPort):** Stubs series, MR 10932 (not confirmed merged). Full LPC rewrite, MR 10611, at v20. Merge status not found. Sources: https://list.winehq.org/hyperkitty/list/wine-gitlab@list.winehq.org/thread/AQAHKYCUCGVT66IBEE6WVVNXVIXW6WSN/ and https://list.winehq.org/hyperkitty/list/wine-gitlab@list.winehq.org/thread/BWLHE2S5USAQPULWPY3OYA4DMAVKGRC7/
- **NCrypt persisted keys:** `NCryptOpenKey` returned "not supported" for every key in Wine 11.22 (read in its source and seen in Aside's log). Transom's patches add a key store.
- **CoreMessaging, wait completion packets, DirectComposition, AppContainer:** absent or stubs in Wine 11.22. wine-uwp and Transom's patches add what the tested apps need, not the whole interfaces.
- **Chromium's sandbox under Wine:** Chromium's own page `chrome://sandbox` lists the renderers as locked down, but all its "mitigations" read zero, and Wine does not stop a program from making Linux system calls. It is not a security barrier here. See [SECURITY.md](../SECURITY.md).

## 3. Apps that cannot work whatever we do

- **Kernel drivers:** Wine runs programs in user space and cannot load Windows kernel drivers for hardware. That rules out most VPN clients with their own driver, virtual disks, antivirus programs and vendor tools for devices.
- **Kernel anti-cheat:** Riot has said there is no Linux path for Vanguard. EA's Javelin refuses to start; EA has said it is looking at Linux, without a date. Easy Anti-Cheat and BattlEye have a Linux mode that each game's developer must switch on. Sources: https://www.gamingonlinux.com/2024/04/riot-games-talk-vanguard-anti-cheat-for-league-of-legends-and-why-its-a-no-for-linux/ and https://itsfoss.com/news/ea-anti-cheat-expansion-plans/ (search summaries, not read in full).
- **Hardware copy protection** (PlayReady hardware DRM): needs Windows and its trusted execution environment. Source: https://learn.microsoft.com/windows/uwp/audio-video-camera/hardware-drm
- **Windows Hello and the TPM key store:** not provided. Transom reports both as absent, so programs that have a fallback use it.
- **Store-only apps:** an app that is only available through the Microsoft Store and checks its Store licence has no installer that Transom could use.

## 4. Apps that were tested

The table is in the [README](../README.md#what-works).

## 5. Aside

- **Terms of service:** https://aside.com/policy/terms (last updated 2 Dec 2026, operator Aside Computer Inc.). Quotes:
  - Licence: "install and use the software we provide ... for your personal or internal business purposes."
  - Reverse engineering: "You may not copy, modify, reverse engineer, decompile, attempt to extract source code from, rent, sell, distribute, sublicense, or provide hosted access to the software except to the extent applicable law expressly allows you to do so."
  - Automation / load: users may not "place unreasonable load on the Services or bypass rate limits, access controls, usage limits, or security measures."
  - Third-party sites: "The Services may let you access, automate, or interact with third-party websites ..."
- **Automated downloads:** No clause found about automated download of the installer. Not found.
- **Platforms:** Aside's own page says "Aside is available for macOS and Windows." Source: https://aside.com/index.md. The terms say an Android app is planned. Source: https://aside.com/policy/terms
- **Linux:** No statement from Aside found on its site, blog, changelog, or community page, or in search. The only Linux mention is an AlternativeTo listing (third party, not Aside). Source: https://alternativeto.net/software/aside/ . Aside's X account is https://x.com/AsideAI (not searched; not found in results).

## 6. Prior art

- **Bottles** (GPL-3.0): "Run Windows software and games on Linux." GUI bottle manager. Source: https://api.github.com/repos/bottlesdevs/bottles . Bottles is itself a Flatpak and offers a per-bottle sandbox option; Transom always runs an app in its own sandbox.
- **Lutris** (GPL-3.0): "Lutris desktop client." Game-focused launcher. Source: https://api.github.com/repos/Lutris/lutris
- **umu-launcher** (GPL-3.0): "Unified launcher for Windows games on Linux." Source: https://api.github.com/repos/Open-Wine-Components/umu-launcher
- **WinApps** (hard fork, NOASSERTION): "Run Windows apps such as Microsoft Office/Adobe in Linux ... as if they were a part of the native OS." Uses a Windows VM. Source: https://api.github.com/repos/winapps-org/winapps and https://www.theregister.com/2026/02/14/winapps_and_winboat/
- **WinBoat:** Runs a real Windows VM and shows apps as native windows. Less manual setup than WinApps. Pre-1.0. Source: https://www.theregister.com/2026/02/14/winapps_and_winboat/
- **Heroic:** Store client for Epic, GOG, Amazon. Not a Windows app runner. Source: https://api.github.com/repos/Heroic-Games-Launcher/HeroicGamesLauncher
- **Winetricks** (LGPL-2.1): helper for Wine fixes. Source: https://api.github.com/repos/Winetricks/winetricks
- **wine-uwp** (LGPL-2.1-or-later): Windows App SDK and WinRT support for Wine. Transom's Wine is built on it. Source: https://github.com/designgears/wine-uwp
- **What prior art does that Transom does not:** Large tested-app databases, GUI managers, game-focused fixes, and VM-based options (WinApps, WinBoat) that run any Windows app.
- **What Transom does that prior art does not:** A patched Wine aimed at WinUI 3 programs and app packages, with updates through the publisher's own update server.

## Gaps

- Aside Linux plans: not found.
- Apple licence full text: read via search snippet only.
