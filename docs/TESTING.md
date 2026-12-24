# Try an app and report it

This takes about ten minutes. You need no knowledge of Wine. Reports from AMD graphics cards and from KDE help most, because
Transom was developed on one laptop with GNOME, Intel and NVIDIA.

## 1. Install Transom

    curl -fLO https://github.com/Harshit-sehgal/transom/releases/latest/download/install.sh
    bash install.sh
    transom doctor

The installer names missing packages and how to add them. If `doctor` prints a line with `FAIL`, repair that first. If the shell does
not find `transom`, add `~/.local/bin` to your `PATH`.

## 2. Install one app

Choose an app that you know well. An app that has no Linux version tells us most.

    transom search WORDS
    transom install NAME

## 3. Use it

A window that opens is only the start. Please try these steps:

1. Open a file from your Downloads folder, change it and save it.
2. Copy text from the app to a Linux program, and back.
3. Make the window smaller, larger and full screen.
4. Close the app. Open it again from the app menu. Are your settings still there?
5. Do the thing that you use the app for.

Do not use important accounts or your only copy of a file. [SECURITY.md](../SECURITY.md) says what the sandbox does not stop.

## 4. Report it

[Fill in the report](https://github.com/Harshit-sehgal/transom/issues/new?template=report.yml). "It works" is as useful as "it does
not".

## 5. Remove it, if you like

    transom remove NAME
    bash install.sh --uninstall --purge     # Transom itself and every app in it, with their data
