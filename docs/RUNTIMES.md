# Testing and selecting Wine builds

## Add a verified release without switching apps

Choose an exact published Transom version from a trusted announcement. Replace
`X.Y.Z` with its version number, omitting the `v` prefix. Install a current
GitHub CLI with `gh attestation verify` support, sign in to github.com and
install `zstd`. Choose a new local ID such as `trial`.

    transom runtime install trial X.Y.Z
    transom runtime list

This downloads the release manifest from `Harshit-sehgal/transom`. It requires
GitHub build provenance matching that repository, its release workflow and the
exact tag, with self-hosted runners excluded. Transom then downloads the
matching build information and runtime, verifies both SHA-256 digests, checks the
runtime content stamp and installs it under `$TRANSOM_HOME/runtimes/trial`.
The application launcher and default runtime remain unchanged. An existing ID,
even a missing one still referenced by an app or rollback snapshot, cannot be
reused. Installing a build never starts Wine or changes an app's selection.

An old release without the required attestation and content stamp, a test build,
an incompatible host or a failed check stops installation. This command accepts
only explicit release versions. It ignores installer mirror and repository
overrides. See [release provenance](RELEASE.md) for the trust assumptions.
The separate `runtime add` command below is for independent, trusted local builds.

### Use a cached attestation

If the GitHub attestation service is unavailable from your installation host,
download the attestation for the release's `SHA256SUMS` on a host that can
reach the service. Run these commands in a clean directory with a current,
authenticated GitHub CLI.

    version=X.Y.Z
    gh release download "v$version" --repo Harshit-sehgal/transom --pattern SHA256SUMS
    gh attestation download SHA256SUMS --repo Harshit-sehgal/transom

Copy the resulting `sha256:<digest>.jsonl` file to the installation host. Use
its actual path in the following command.

    transom runtime install trial X.Y.Z --bundle /path/to/bundle.jsonl

GitHub CLI verifies the downloaded manifest against the supplied bundle with
the same release workflow, tag and runner policy. In this mode the repository
name is checked against the signing certificate as issued. Keep the bundle for
the exact release you intend to install. A missing, invalid or mismatched bundle
stops installation without retrying the attestation API. The release assets
still come from GitHub, and GitHub CLI may fetch Sigstore trust material.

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
`list --json` is a faster inventory of declared identities for the Manager. Use ordinary
`list` for full content validation. Switching validates the runtime again.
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
    tests/e2e.sh --runtime /path/to/candidate --compositor mutter --output dist/mutter.json
    tests/e2e.sh --runtime /path/to/candidate --compositor kwin --output dist/kwin.json
    tests/e2e.sh --runtime /path/to/candidate --expanded --output dist/expanded.json
    tests/e2e.sh --runtime /path/to/stable --extended --repeat 5 --output dist/reference.json
    tests/e2e.sh --runtime /path/to/candidate --extended --repeat 5 --baseline dist/reference.json --output dist/extended.json

The app workflows run on private Xvfb displays. With `--wayland` the lab also starts each app
with DISPLAY unset and checks the Wayland trace for an app ID, configured window and attached
display buffer. This requires a runtime advertising native Wayland. The default compositor is
Weston with the kiosk shell. `--compositor` enables this extra check and selects Weston, Mutter
or KWin. For Mutter and KWin, install the respective `mutter` or `kwin_wayland` executable,
`dbus-daemon` and working software rendering. These isolated, headless runs cover window creation.
Check file managers, portal dialogs and task switching in full GNOME and Plasma sessions separately.

The optional extended run adds two x64 portable applications. It requires xdotool and Pillow
with XCB support. Notepad++ opens a second document with a Unicode name, edits and saves it,
closes and reopens it, and checks both files on disk. SumatraPDF renders two distinct coloured
pages. The probe checks their pixels in sequence and verifies the PDF is unchanged.

Use `--expanded` for all eight apps, including the two extended profiles. The same tools
suffice. Allow time and disk space for a 359 MiB Writer suite download and the unpacked
Windows installation. The lab fetches the pinned archives over HTTPS, verifies each SHA-256
digest and uses disposable documents. It measures elapsed time from launch for these checks.

| Application | Required evidence on Xvfb | Warm median in ms |
| --- | --- | --- |
| WinMerge | An HTML report marks the expected changed lines and both source files stay intact. | `compare_ms` to finished report |
| VLC | Software playback of a generated silent YUV clip advances from red to blue and preserves the file. | `frame_ms` to first red frame |
| KeePass | The app creates a disposable database and reopens it on each restart. Its sample password is public. Never use it for real data. | `database_ms` to open database |
| LibreOffice Writer | The app edits and saves a generated ODT. Every restart must preserve the previous edits, checked in the saved XML. | `writer_ms` through verified save, including key input |

The VLC check uses WinGDI and software decoding. Audio, accelerated playback and other codecs
need separate testing. All four new workflows are optional. The default and `--extended` sets
retain their original membership.

Schema 3 records passed, failed, blocked and untested checks separately. The importer also
reads schema 1 and 2. A failed required check prevents the run passing. Five or more warm
samples in both runs enable warnings for median regressions over 15% in reopening, opening
a second document, rendering the first page and the four timings above. Compare on the same boot, architecture,
kernel, lab revision and display setup. Timing warnings alone do not fail a release.

## Select a tested build

    transom runtime recommend putty
    transom runtime use putty --recommended
    transom runtime rollback putty

The first command is read-only. The second requires an explicit request, checks
the choice again under the normal migration locks and keeps the usual rollback
snapshot if it switches. If the current build already passed, it stays in use.
Import reports only from sources you trust. A report describes a tested workload
and does not establish runtime provenance or performance on your hardware.

Transom requires an enabled reviewed installer with the same ID, version and
SHA-256, a successful workflow in the local compatibility database, and an
installed runtime with matching validated contents. X11 uses Xvfb evidence.
Wayland uses the matching nested compositor for GNOME, KDE or Weston. Automatic
desktop launches take priority over explicitly selected native workflows when
choosing between other builds. The latest matching failure disqualifies a build
until a newer passing report arrives. A missing match leaves the app alone.

The Manager checks the same evidence when you choose a runtime. It places a
recommended alternative first and still requires review before migration.
