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

## Reproduce a pinned workflow

For automated testing, work from a source checkout. Supply a trusted, extracted Transom runtime.
Install the [lab dependencies](RUNTIMES.md#run-the-real-application-checks), xdotool and Pillow
with XCB support. Each app gets a disposable home, menu and Xvfb display. The lab downloads
publisher files over HTTPS, checks the pinned SHA-256 on every run, then installs them.
Set `TRANSOM_E2E_DL` to reuse a cache. Allow space for downloads, the extracted applications
and a temporary Wine prefix. Review each publisher's terms before running a suite.

    tests/e2e.sh --runtime /path/to/runtime --app bowpad --app jq --output dist/selected.json
    tests/e2e.sh --runtime /path/to/runtime --matrix --output dist/matrix.json
    transom compatibility import dist/matrix.json
    transom compatibility bowpad

Use `--app` as many times as needed to reproduce individual cases. Omit suite options
for the two release checks. The `--extended` and `--expanded` options retain the four-
and eight-app suites. The optional `--matrix` runs every profile in `lib/profiles.json`.
Use `tests/e2e.sh --help` for the current app keys. The matrix includes two different
kinds of checks.

* Desktop profiles check menu registration, initial window, reopen, shutdown and removal.
  The report lists additional checks separately. For example, the DB Browser for SQLite
  test creates a local database and checks for its filename in the window title. The
  AutoHotkey test runs a generated message box script. The gVim portable archive needs
  its OLE type library registered inside the disposable prefix before opening a file.
  A window check alone cannot establish that every feature works.
* Command-line profiles install a standalone Windows executable and use `transom exec`
  with generated files in Downloads or synthetic arguments. The lab checks results such
  as exact formatted text, file hashes, compression round trips, compiled PDF headers
  and trailers, generated HTML and structured benchmark output. The HTTP client renders
  a request offline. Each invocation gets a fresh folder. These cases do not exercise
  desktop windows or Wayland.

If a case fails, check its `checks` and `error` fields. A blocked setup indicates an
unavailable dependency or unverified download. Preserve the JSON report for diagnosis,
remove personal information before sharing, and retry just that app with `--app`.

## Verify runtime migration and rollback

    tests/e2e.sh --runtime /path/to/stable --switch-runtime /path/to/preview \
        --app putty --output dist/migration.json

The PuTTY workflow installs on the default runtime, switches to a local runtime
named `candidate`, and rolls back to `default`. It validates the selected build
at each step and runs a Windows command after both the switch and rollback.
The report records the selected and previous runtime IDs and build digests under
`apps.putty.migration`. It also records matching SHA-256 fingerprints of the
original prefix, the migration snapshot and the restored prefix before Wine
starts again. The fingerprints cover paths, file permissions, regular file
contents and symlink targets. A synthetic file changed inside the candidate prefix
also checks that rollback preserves the candidate copy.

Without `--switch-runtime`, the lab copies the default build under the candidate
ID and exercises the same sequence. The preview release gate requires distinct
build digests for the stable-to-preview run and matches them to the release
comparison reports.

## Exercise real applications on native Wayland

Use a runtime with the Wayland driver and install its [host libraries](PACKAGES.md).
For the default nested compositor, install Weston with its X11 backend and kiosk shell.
The optional KWin and Mutter modes need the chosen compositor and `dbus-daemon`.

    tests/e2e.sh --runtime /path/to/runtime --native-workflows --output dist/interactive.json
    tests/e2e.sh --runtime /path/to/runtime --native-workflows --compositor kwin \
        --app notepadpp --app sumatrapdf --output dist/kwin.json
    tests/e2e.sh --runtime /path/to/runtime --native-workflows --compositor mutter \
        --app notepadpp --output dist/mutter.json
    transom compatibility import dist/interactive.json

The lab first runs that app's X11 workflow, then starts a nested compositor inside the private
Xvfb display. The Windows app launches again with only the private Wayland socket and no
`DISPLAY`. Input targets the compositor window. Screenshots sample the private display.
The lab checks a native surface, application ID and buffer attachment before testing the
action. A normal `--wayland` or `--compositor` run alone checks native startup.

| Windows application | Evidence required from the Wayland session |
| --- | --- |
| Notepad++ | Open a second Unicode path in the running editor, edit, save, close and reopen twice. Compare exact bytes and preserve the first file. |
| Notepad4, Notepad3, Textadept, gVim, Lite XL, BowPad | Type into a generated text file, save and compare the resulting Linux file byte for byte. BowPad uses Save in its close prompt because the tested Wine configuration lacks the ribbon shortcut. |
| SumatraPDF | Display a red page, navigate to a blue page and verify the PDF is unchanged. |
| VLC | Play a synthetic video, observe red and blue frames and verify the input is unchanged. |
| WinMerge | Compare two new files and verify the changed lines in the generated report. |
| LibreOffice Writer | Edit and save an ODT, then read the updated paragraph from the archive. |
| AutoHotkey | Dismiss a dialog and verify that the script continued by checking its output file. |
| LibreSprite, nomacs | Open a PNG and check both generated colours on screen. |
| 7-Zip, Double Commander | Use the new-folder dialog and confirm the directory appeared in Linux Downloads. |
| WinDirStat | Scan Downloads, wait for completion and check that the input file is intact. |
| DB Browser for SQLite | Open a generated database, cancel its file chooser and check the filename and database bytes. |
| KeePass | Reopen the empty sample database created by the X11 test with its disposable password. |
| Qalculate! | Type an expression, close the app and read the expression and result from history. |
| PuTTY, grepWin | Open and dismiss About or Help twice and check that the parent window returns. |
| PeaZip | Request and cancel a folder name twice in Downloads. |
| KeePassXC, Caesium, melonDS | Open and cancel the app's file picker twice, checking the dialog and owner titles after each step. |

Interactive reports use separate desktop names such as `xvfb+weston-interactive`.
Check the `native_*` result as well as `wayland`. A failure after startup keeps the
startup evidence and identifies the failed action. The tests use synthetic files in
Downloads and cannot establish physical GPU support or full desktop shell behavior.

## Test automatic desktop launch

Install GIO (the `gio` command, packaged as `libglib2.0-bin` on Debian or Ubuntu)
in addition to the interactive test dependencies. Run all reviewed entries or select
apps explicitly.

    tests/e2e.sh --runtime /path/to/runtime --desktop-launch --output dist/desktop.json
    tests/e2e.sh --runtime /path/to/runtime --desktop-launch --compositor kwin \
        --app notepadpp --app notepad4 --output dist/desktop-kwin.json
    transom compatibility import dist/desktop.json

After the X11 checks the harness runs `gio launch` on the generated menu entry,
passing only a document URI when required. Both displays remain available. Transom
must choose Wayland automatically. A successful dispatch alone is insufficient.
The check requires the expected Wayland app ID, window and attached buffer, a live
Wayland session and the same app-specific action as the interactive workflow.
Check `desktop_launch`, `wayland` and the `native_*` action in the resulting
`xvfb+kwin-desktop`, `xvfb+mutter-desktop` or `xvfb+weston-desktop` report.

The default list follows the reviewed installer hashes that select Wayland.
An explicit `--app` never enables a profile. An X11 fallback fails this test.
KeePass, VLC and WinMerge require special command arguments in their fixtures,
so use `--native-workflows` for those. This tests entry dispatch and application
behavior. Check menu placement, taskbar grouping and icons on a real desktop.

## Check performance changes

    tests/e2e.sh --runtime /path/to/candidate --baseline /path/to/reference \
        --app putty --repeat 5 --fail-on-slowdown --output dist/comparison.json

Run on an otherwise idle machine. The baseline directory runs the same launcher and
fixtures on the reference and candidate builds. A prior JSON report is also accepted.
Comparison requires the same boot, kernel, architecture, desktop and suite fingerprint.
Reopen and shutdown timings are medians across fresh starts after the initial launch.
Process-tree RSS is sampled when the window appears and can count shared pages more than
once. Command timings cover the complete workload, including launching Wine.

By default a median increase above 15% generates a warning when both runs have at least
five samples. With `--fail-on-slowdown`, the lab also exits unsuccessfully for a warning,
missing baseline evidence, unmatched conditions or insufficient samples. See
`performance_failures` in the candidate report. Recheck noisy results on a quiet machine
before attributing a change to Wine.

## Summarize a benchmark or repeated-run soak

    tests/e2e.sh --runtime /path/to/runtime --app putty --repeat 20 --output dist/soak.json
    python3 -IB tests/benchmark_report.py dist/soak.json --output dist/soak.md
    python3 -IB tests/benchmark_report.py dist/candidate.json \
        --baseline dist/reference.json --output dist/benchmark.md

The summary uses schema 3 lab reports. It shows sample counts and medians for
reopen, shutdown, process-tree RSS and any recorded app-specific workloads.
Nearest-rank p95 needs at least 20 samples. With at least 10 samples, the soak
summary compares the medians of the first and last five measurements. This drift
describes the sampled restarts in one run. Identifying a leak requires further
measurement.

The optional baseline comparison requires matching desktop, architecture, kernel,
boot and suite. Each compared app must pass in both runs. Median changes and the
lab's warnings for increases above 15% require at least five samples per metric
in each run. Keep the source reports with the summary so others can check the
individual samples and workflow results.
