# Testing and selecting Wine builds

## Keep an app on a local build

Existing apps follow the runtime installed by `install.sh`. Local runtimes are optional.
Use a trusted, unpacked Transom runtime directory containing `bin/wine`, `bin/wineboot` and
`bin/wineserver`. A build ID identifies content. It cannot establish who supplied the code.

    transom runtime add trial ~/code/transom-build/runtime
    transom runtime list
    transom stop putty
    transom runtime use putty trial
    transom run putty

`add` copies the build to `$TRANSOM_HOME/runtimes/trial` (by default under
`~/.local/share/transom`). IDs are local names. The reserved ID `default` follows the installer.
`list` validates installed builds and shows the apps using each one, including rollback references.
Treat the copies as immutable. Pinned builds do not receive automatic runtime upgrades.
Application updates still use the selected build.

New builds carry a SHA-256 content ID in BUILD-INFO. Validation includes runtime files, symlink
targets and build metadata, excluding the stamp itself. Older default installations keep their
existing prefix refresh marker until upgraded. The lab and runtime listing calculate full IDs
even for these builds. The sandbox always sees the same runtime path.

## Switch back safely

Close the app and wait for updates first. If Transom asks for a prefix refresh, start and
close the app with its current runtime. Switching stages a copy of the Wine prefix using
copy-on-write when supported. Allow room for a second full prefix otherwise. Transom runs
`wineboot -u` offline on the copy before swapping it into place. A failed boot leaves the
original prefix in use. If interrupted during the swap, finish it with:

    transom runtime recover putty

To restore the preceding runtime and prefix together:

    transom runtime rollback putty

Rollback swaps the two prefixes. Files saved inside the newer C: drive remain in
`apps/putty/prefix.previous` and a second rollback swaps them back. The app's Linux home,
data directory, shared folders, update records and external files are outside this snapshot.
Keep independent backups. Transom refuses rollback after a recorded recipe upgrade
or a change to Winget metadata or launch entries. Self-updates can go undetected. Rollback requires the original runtime content to remain
available. Replacing the installer-managed default can therefore prevent rollback to that build.

Only one previous prefix is retained. Copy out anything you want to keep before explicitly
discarding it. This is also required before switching to a third build.

    transom runtime forget putty --yes
    transom runtime remove trial

Removal refuses active pins and rollback references. To go back to the installer-managed
runtime while keeping the current files, use `transom runtime use putty default` after
discarding the previous snapshot. `install.sh --rollback` changes the global launcher and
default runtime. It cannot safely downgrade pinned apps to a launcher unaware of pins.
Ordinary uninstall preserves apps, pins and compatibility data. Purging removes them.

## Run the real application checks

Use Linux x86-64, Python 3.11+, bubblewrap with user namespaces enabled, curl, fontconfig,
Xvfb and xwininfo. Each case gets a disposable home, menu, runtime directory and X display.
Point the lab at a real runtime built with `scripts/build-wine` or unpacked from a release.

    tests/e2e.sh --runtime /path/to/stable --output dist/stable.json
    tests/e2e.sh --runtime /path/to/candidate --baseline dist/stable.json --output dist/candidate.json
    tests/e2e.sh --runtime /path/to/stable --switch-runtime /path/to/candidate

A baseline directory runs both builds in sequence. A baseline JSON file reuses a prior run.
Use the same host, launcher, fixtures and lab revision for performance comparisons.
`TRANSOM_E2E_RUNTIME` sets the default build. `TRANSOM_E2E_DL` or `--cache` selects the
installer cache. Every read checks the pinned SHA-256. Temporary test homes are always unique.
The old `TRANSOM_E2E_DIR` override no longer selects a directory for deletion.

The profiles in `lib/profiles.json` pin the application IDs, versions, installers, install modes
and window titles. PuTTY exercises portable installation, the sandbox file boundary, pinning
and rollback. The switch target defaults to a second copy of the tested build. 7-Zip exercises
MSI installation and archive creation and extraction. Both check launch, reopening, stopping,
menu registration and removal. These checks do not cover every app feature or hardware graphics.

Reports include completed steps, errors, build IDs, machine, kernel, install time, window
appearance times and process-tree resident memory samples in KiB. Shared pages can be counted
more than once. Stop time includes launcher cleanup. Deltas are candidate minus baseline.
Performance numbers are informational. A failed required case, a lost workflow step, a mismatched
fixture or a setup failure returns a nonzero exit status. Check the console for setup failures.
The candidate workflow installs the release archives in a disposable home, verifies the Wine
source tree and build identity and runs the extracted launcher. The migration test uses a pinned
stable release and rejects a candidate with the same build ID. Only the tag workflow can create
a draft release from verified artifacts.

    transom compatibility import dist/candidate.json
    transom compatibility putty
    transom compatibility 7zip.7zip

The local SQLite database records results by application, version, installer digest, runtime
and test time. It accepts the shipped profiles. Import only reports you trust. An import never
changes runtime selection, installs software or grants permissions. A pass describes only
the steps listed. Keep the original JSON for measurements and detailed failure messages.

## Desktop evidence

    tests/e2e.sh --runtime /path/to/candidate --wayland --output dist/weston.json
    tests/e2e.sh --runtime /path/to/stable --extended --repeat 5 --output dist/reference.json
    tests/e2e.sh --runtime /path/to/candidate --extended --repeat 5 --baseline dist/reference.json --output dist/extended.json

The core profiles run on Xvfb. The additional Weston check looks for the app ID, configured
window and attached display buffer with DISPLAY unset. It requires Weston with the kiosk shell
and a runtime advertising native Wayland. Check GNOME and KDE separately before changing defaults.

The optional extended run adds two x64 portable applications. It requires xdotool and Pillow
with XCB support. Notepad++ opens a second document with a Unicode name, edits and saves it,
closes and reopens it, and checks both files on disk. SumatraPDF renders two distinct coloured
pages. The probe checks their pixels in sequence and verifies the PDF is unchanged.

Schema 3 records passed, failed, blocked and untested checks separately. The importer also
reads schema 1 and 2. A failed required check prevents the run passing. Five or more warm
samples in both runs enable warnings for median regressions over 15% in reopening, opening
a second document and rendering the first page. Compare on the same boot, architecture,
kernel, lab revision and display setup. Timing warnings alone do not fail a release.
