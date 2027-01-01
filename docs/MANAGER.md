# Transom Manager

Use the optional GTK 4 manager to install, configure and back up Windows apps.
The manager calls the Transom CLI that shipped alongside it. The CLI also works without GTK.

## Start the manager

Install GTK 4 and PyGObject for the system Python 3. On Ubuntu the packages are
`gir1.2-gtk-4.0` and `python3-gi`. Install a release with `./install.sh --manager`,
then run `transom-manager`. From a source checkout, run `tools/transom-manager`.

Search by title or installed name. Check the installed name below the title if
several copies look alike. **Run** starts the selected app. **Refresh** reloads
the app list and settings and keeps the current selection when possible.

## Add an app

Choose **Install from file** and select a local EXE, MSI, MSIX, APPX, bundle or
ZIP from a trusted source. Before running anything the manager checks the
file type, shows the package size and SHA-256, and looks for an exact reviewed
package match. For EXEs it also reads the machine type when recognized. This
review cannot verify a publisher signature or guarantee a working installation.
Review the file and app name. The name identifies this copy in Transom and
must be unique. For an EXE that runs directly, choose
**Portable app**. Leave that option off for an installer. Complete any setup
windows and close any program that setup opens. The manager waits for setup
to finish before it refreshes. Check **Permissions** before launching the app.

The installer runs from a private temporary copy checked against the reviewed
digest. Allow space for that copy as well as the Windows environment. If the
selected file changes, review it again. Choose original files directly because
the manager rejects symbolic links. Nothing runs on selection alone.

### Install from the file manager

In the sidebar choose **File manager integration** and enable **Install with
Transom**. This registers an Open With choice for Windows executables, Windows
installer packages and ZIP files. It leaves existing default associations in
place. For double-click use, choose **Install with Transom** as the default
for your preferred type in your file manager. A review window opens for each
file. Cancel to leave the file uninstalled. Disable the integration in the same
sidebar to remove Transom’s entry. File manager support varies by desktop.

### Update or remove an app

Close the app, refresh and choose **Health**. Make a backup first. For managed
installations, **Update** checks online and installs available app updates.
**Remove** permanently deletes this installation and its private Windows data.
Type the exact installed name to confirm. A changed installation must be
reviewed again before removal. Separate Linux documents and backup archives
are kept.

Use `transom install FILE_OR_NAME` for a catalogue installation or special options,
then refresh the manager. If an app is missing, open **System checks** for runtime,
display and dependency diagnostics. A failed check appears alongside the other results.

## Change a setting

Close the app and refresh first. Choose one setting and review the target and
change in the confirmation dialog. **Cancel** keeps the current value.
**Apply** asks the CLI to save the change and checks the result. Wait for the
confirmation before starting the app again. If another process has changed the
same setting, review the refreshed value before retrying.

| Tab | What to check |
| --- | --- |
| Desktop | Choose display, picker, theme, WPF rendering, scale, window grouping and tray integration. Compare your preference with the effective settings and any warnings below. Use **Run at login** to manage automatic startup. |
| Open With | Add or remove the app as a choice in your Linux file manager for each supported file type. Your default applications stay the same. |
| Permissions | Allow or deny network, notifications, camera, microphone and printers. Set Downloads to denied, read only or read and write. Review remembered files and shared folders separately. |
| Health | Review issues, inspect the last launch log, back up data, manage runtimes, rebuild launchers and enable or disable a matching reviewed compatibility profile. Explicit desktop preferences take priority over profile defaults. |

For a blank WPF window, try **WPF rendering** → **Software** and reopen
the app. This applies to WPF programs sharing the Windows environment.
It can increase CPU use. Return to **System default** to clear the override.
See [framework probes](FRAMEWORKS.md).

Turn on **Ask before sharing unshared files** to review access when opening
files outside existing grants.

If the editor needs to save by replacing the document and the Documents portal
is unavailable, use **Open a copy** for an unshared file. This launches a
separate working copy. After closing the app, choose **Recover a file** in the
sidebar and select the file you need. The list can include editor temporary
files. Check the original status, especially for missing or changed files.
Save to a new location. Recovery never overwrites an existing file, and the
private copy stays available until explicitly discarded through the CLI.

**Remember file** grants access to one document on future launches. Access
starts read-only unless you check **Allow changes to this file**. Close the app
before changing access. **Review remembered files** shows each permission and
lets you revoke it. The [single-file guide](DOCUMENTS.md) explains how to renew
access after changes, a rename or a disconnected drive.

**Share folder** gives the app permission to read, change and delete files throughout
the selected directory. Use a dedicated working directory. **Revoke** removes that
share. A separate Downloads permission or a shared parent can still allow access.
Check [desktop integration](DESKTOP.md) for single-file access and the requirements
for native dialogs and Wayland.

**Rebuild launchers** replaces the selected app's desktop menu entries and any
manual edits to them. It does not reinstall the app, repair the Wine prefix or
recover a runtime. If Health reports an interrupted change, follow the recovery
instructions there and refresh.

**Run at login** creates a Transom-managed startup entry for your desktop.
Disabling it removes only that managed entry. If an existing startup file belongs
to another tool, the manager leaves it alone. A program's own startup options
are separate.

## Back up and restore

1. Close the app and finish any pending updates or runtime changes. In **Health**,
   choose **Back up**. Select a new filename outside the apps directory, ideally
   on a private encrypted volume. Keep the suggested `NAME.transom.tar.gz` pattern
   so the manager can suggest the original app name during restore.
2. Keep the archive private. It can contain sign-ins, app data, Windows programs,
   settings and permissions. Separately back up files in shared Linux folders.
   Runtime builds, remembered file grants and previous Windows environment snapshots are excluded.
3. Choose **Restore backup** in the sidebar and select a trusted backup you made.
   Confirm the original name. Restore requires the original Transom directory,
   an available runtime and an unused app name. Restore refuses to replace an
   existing installation. Review **Permissions** and **Health** after restoring.

## Resolve runtime issues

Follow the diagnostic suggestions under **Health**. Transom checks the final
64 KiB of the launch log for symptoms of missing .NET, WebView2, DirectX and
Visual C++ components. Suggestions contain fixed text and install nothing. For a detected display
or graphics failure, **Open once with X11** starts the application with a
one-time display override. This requires X11 or XWayland. Transom never
replays the failed command or resubmits document arguments. When local compatibility reports
are available, **Compatibility on this runtime** shows the rating for each
desktop tested with this exact package and build. Expand a result to review
individual checks. **Tested runtimes** shows other matching builds, display
environments and dates. These local reports never change your selection.
**Last launch preparation** displays available launcher stage timings in
milliseconds. These timings exclude the time the app needs to draw its window.

Use **View log** in **Health** for the end of the last launch log. Logs may contain
sensitive data. Review them before sharing. **Choose runtime** shows available
alternatives already installed on this machine. A recommended build appears
first when the installer, desktop workflow and verified runtime contents
match passing local evidence. Review the selection before applying it. **Download runtime** takes an
unused ID and a specific release version such as `1.2.3` without the `v` prefix.
Close running apps first. Transom uses an authenticated GitHub CLI and `zstd`
to verify the official release provenance and contents. It leaves current app
selections unchanged. To add a trusted local build,
see [runtime management](RUNTIMES.md). Close the app and create a backup before switching.

* **Review** shows the target runtime. Switching creates a copy of the Windows
  environment. Check available space first.
* **Roll back** swaps current and previous environments. Files inside the current
  Windows drive stay in the other snapshot. Another rollback swaps them back.
  Only one snapshot is kept. Read the runtime guide before discarding it.
* **Recover** finishes an interrupted change. Other settings stay locked until
  recovery completes.

If a command times out, refresh before retrying. A change may already have been
saved. To investigate from a terminal, use `transom diagnose APP`,
`transom desktop show APP`, `transom permissions show APP` or `transom logs APP`.

## Test

Run `python3 -IB -m unittest discover -s tests -p test_manager.py -v`.
The GTK test uses a private Xvfb display and temporary app data. It exercises
cancellation, confirmation, saved settings, search and refresh. A second GTK
test scripts the file chooser and runs a portable install, backup, restore and document permission changes
through the CLI using a disposable test runtime. A third confirms the direct
installer review, portable installation and removal with cancellation first.
GTK tests skip when GTK 4,
PyGObject or Xvfb is unavailable. Sandbox tests also need bubblewrap.
