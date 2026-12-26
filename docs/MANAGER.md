# Transom Manager

Use the optional GTK 4 manager to change settings for an installed Windows app.
The manager calls the Transom CLI that shipped alongside it. The CLI also works without GTK.

## Start the manager

Install GTK 4 and PyGObject for the system Python 3. On Ubuntu the packages are
`gir1.2-gtk-4.0` and `python3-gi`. Install a release with `./install.sh --manager`,
then run `transom-manager`. From a source checkout, run `tools/transom-manager`.

Search by title or installed name. Check the installed name below the title if
several copies look alike. **Run** starts the selected app. **Refresh** reloads
the app list and settings and keeps the current selection when possible.
To install an app, use `transom install FILE_OR_NAME` and refresh.

## Change a setting

Close the app and refresh first. Choose one setting and review the target and
change in the confirmation dialog. **Cancel** keeps the current value.
**Apply** asks the CLI to save the change and checks the result. Wait for the
confirmation before starting the app again. If another process has changed the
same setting, review the refreshed value before retrying.

| Tab | What to check |
| --- | --- |
| Desktop | Choose display, picker, theme, scale, window grouping and tray integration. Compare your preference with the effective settings and any warnings below. Use **Run at login** to manage automatic startup. |
| Open With | Add or remove the app as a choice in your Linux file manager for each supported file type. Your default applications stay the same. |
| Permissions | Allow or deny network, notifications, camera, microphone and printers. Set Downloads to denied, read only or read and write. Review shared folders separately. |
| Health | Review blocking issues, rebuild launchers, and enable or disable a matching reviewed compatibility profile. Explicit desktop preferences take priority over profile defaults. |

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

If a command times out, refresh before retrying. A change may already have been
saved. To investigate from a terminal, use `transom diagnose APP`,
`transom desktop show APP`, `transom permissions show APP` or `transom logs APP`.

## Test

Run `python3 -IB -m unittest discover -s tests -p test_manager.py -v`.
The GTK test uses a private Xvfb display and temporary app data. It exercises
cancellation, confirmation, saved settings, search and refresh. It skips when
GTK 4, PyGObject or Xvfb is unavailable.
