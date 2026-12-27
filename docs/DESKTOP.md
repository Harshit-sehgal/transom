# Linux desktop integration

Use an installed app name in place of putty. Close the app before changing permissions or its display.
The launcher and the Wine build can be upgraded separately. A runtime built from this tree advertises
`desktop_api=2` in BUILD-INFO. Native picker, Wayland, graphics selection, window identity,
clipboard and tray capabilities are checked individually. Missing flags disable the corresponding feature.
Use `transom desktop show APP` to inspect configured settings and the capabilities of its selected runtime.

## Choose a display

    transom doctor --desktop --json
    transom desktop show putty
    transom run putty --display wayland
    transom desktop set putty display wayland
    transom desktop set putty window-identity on
    transom desktop set putty scaling 125
    transom desktop set putty theme dark
    transom desktop set putty warm-start on
    transom desktop set putty wpf-rendering software

The diagnostic reports session sockets, the default runtime's drivers, portal interfaces and device
availability. Check `wayland_missing` for missing system libraries. If any are missing,
`wayland_install` suggests a command for apt, dnf or pacman where available. Transom never
runs that command. For other systems see [packages](PACKAGES.md).

* `auto` uses native Wayland for the [reviewed installer hashes](../lib/app_profiles.json)
  or after a successful Wayland session.
  This requires a compatible runtime, driver, libraries and a compositor advertising
  wl_compositor, wl_shm and xdg_wm_base. Otherwise it uses X11 or XWayland.
  A failed Wayland session with a lost compositor socket selects X11 on the next automatic launch.
  An ordinary application error leaves the display choice alone. Transom never
  replays a failed command. Try an explicit Wayland run to clear that decision.
  Local history keeps up to 32 choices keyed by prefix, entry,
  package, runtime and desktop session type. The compositor controls focus,
  placement and workspaces. Transom passes a launch activation token when available.
* An explicit `wayland` request requires a local, user-owned Wayland socket
  and a compatible runtime with winewayland. Native Wayland uses the Transom app ID. X11 grouping by
  that ID is opt-in with `window-identity on`.
  Native mode mounts the compositor socket without the X socket or Xauthority cookie. This grants
  access to compositor protocols. Network access can still expose abstract X sockets.
* `x11` selects X11. Existing isolated X11 settings stay isolated. Close all windows of an app before
  changing backends. Entries sharing one prefix share the first launch's desktop identity until exit.
* Scaling accepts system, 100, 125, 150, 175 and 200. Overrides set the whole Wine prefix's DPI.
  Returning to system after an override restores the 96 DPI prefix default. On native Wayland,
  runtimes with patch 0157 also report each monitor's effective DPI to per-monitor-aware apps
  when the compositor supplies consistent physical and logical output sizes. Fixed overrides
  keep the same DPI on every output. The compositor may apply additional scaling.
  Theme accepts system, light, dark and off. Windows apps decide whether to follow the Windows theme.
  On runtimes advertising `custom_frame`, custom title bars can request a DWM
  border colour. Dark frames use a dark resize edge by default. Applications
  that draw their own pixels may still display a different border.
* `transom desktop reset putty` clears the desktop overrides and MIME registrations. It leaves permissions,
  autostart and older top-level app.json settings in place.

## Open and save files

For an installed Windows editor named `editor`, close the app and choose a working folder.
Every file in that folder will be writable by the editor. You can use Downloads instead if
you prefer to keep your projects separate.

    transom permissions grant editor "$HOME/Documents/Project"
    transom desktop associate editor text/plain text/markdown
    transom run editor -- "$HOME/Documents/Project/notes.txt"

Open another file with **Open With** in your file manager while the editor is running.
Save normally and check the original Linux file. The working folder is mounted directly,
so an editor can write a temporary file and rename it over the original. Files stay in place
and no separate copy needs to be synchronized. This works with the earlier Transom runtime.

To remove the association or the folder grant, close the editor and run

    transom desktop dissociate editor text/plain text/markdown
    transom permissions revoke editor "$HOME/Documents/Project"

Associations offer the first app entry. Transom leaves your default-app preferences alone.
The supported MIME list is in lib/desktop.py. Protocol handlers are separate.

### File dialogs

    transom doctor --desktop
    transom desktop set editor file-picker native

The reviewed Notepad++, Notepad3, Notepad4, Textadept and SumatraPDF packages use the Linux picker in
`auto` with a capable runtime, portal and Python GObject bindings. Other apps
keep Wine dialogs. Package identity includes the exact installer SHA-256.
Use `wine` to opt out or `native` to require host FileChooser support.
Transom supplies an X11 or exported Wayland parent when supported and remembers
the last Linux folder for the session. The chooser times out after two minutes.
Cancellation leaves the dialog cancelled.

Modern dialogs support multiple files or a folder. Explorer-style classic
multi-select requires files in one guest directory. Supported Open dialogs
forward the active filter. Custom controls, unsupported hooks and incompatible
filter combinations can still require Wine dialogs.

See [remembered documents](DOCUMENTS.md) for persistent read-only and editable
access to individual files, revocation and replacement-save requirements.

| Available services | Opening and saving |
|---|---|
| FileChooser and Documents | The Linux picker uses existing folder mounts first, then requests temporary access for other selections. |
| FileChooser alone | The Linux picker is limited to shared folders, including Downloads when enabled. A selection elsewhere is refused. With no shared folder, native mode refuses to start. |
| No FileChooser or an older runtime | Use the Wine dialog in shared folders or open a document from the Linux file manager. |

A read-only Downloads mount permits opening an existing document. Use Save As in a writable
folder for changes. Share a folder only when the editor should be able to modify all its files.

The guest can request a chooser, supply a name suggestion and suggest filters. It cannot name a
host path to grant. A separate host-only socket accepts explicit file arguments from later launches.
The broker validates the entire batch before granting access. If a file fails or the command
cannot be queued, the broker revokes new grants and retains earlier ones.
With Documents, the sandbox gets a per-session view of individual selections outside its shares.
These temporary grants are deleted on normal shutdown. Recent-file paths in that view can expire.
A forced exit can leave temporary IDs until the portal exits. Without Documents, a file outside
the shares can be bound individually at startup. Opening a different unshared file may require
closing the app, and editors that save by replacing the original can fail on a single-file bind.

## Manage access

    transom permissions show putty
    transom permissions read-only putty downloads
    transom permissions grant putty "$HOME/Documents"
    transom permissions revoke putty "$HOME/Documents"
    transom permissions deny putty network
    transom permissions allow putty printers
    transom permissions reset putty

Reset restores network, writable Downloads and notifications, removes extra shares, and disables
camera, microphone and printers. Folder grants are writable. An explicitly shared XDG Desktop,
Documents, Pictures, Music or Videos directory is also mounted at that Windows user's corresponding
home folder. A read-only Downloads setting cannot protect content separately shared as writable.
Printer permission exposes the CUPS socket and its user-level controls. Camera permission exposes
video devices. Recording uses Transom's existing sound filter. This version has no live screen-sharing
bridge. The full session bus and PipeWire socket are never required for file dialogs.

## Login, tray and clipboard

    transom autostart enable putty
    transom autostart list
    transom autostart disable putty
    transom desktop set putty tray on

Only a user command creates the managed XDG autostart file. Removal cleans it up. With tray enabled, a session bus
and PyGObject, the media helper also publishes one StatusNotifierItem for an app's first visible tray
icon. Host activation and context clicks go back to Wine. Wine's own tray remains available.
Desktop shells vary in tray support. Notification balloons are plain text, deduplicated and limited
to one every two seconds. The existing D-Bus notification permission still applies.

A default notification action is relayed to the app only for a matching notification ID from
the notification service. Availability and presentation depend on the desktop shell.

The native Wayland driver supports plain text, HTML fragments, PNG and shared file lists.
Patch 0162 adds the application/rtf alias, packed uncompressed 24/32-bit bitmap conversion
and a 64 MiB transfer limit. Unsupported bitmap layouts and incomplete data are rejected. File
translation uses Downloads and explicit shares. Dragging an unshared file grants no access. Use Open
With for that file. Receiving a copy drop uses the core Wayland data device.

On runtimes with patch 0156, drag a selection with the left mouse button from a Windows
app across the window edge into a Linux app. The source must support OLE copying, and the
compositor must support version 3 of the Wayland data device manager. Transom offers shared
files or Unicode text and leaves the clipboard untouched. Paths through symbolic links and
private files are filtered out of file lists. A selection containing both shared and private
files transfers only the shared files. Drops never move or delete originals.

A drag can transfer up to 1 MiB of Windows selection data, including file names rather than
the contents of the files. A pending transfer is cancelled after 60 seconds. This bridge
does not handle virtual files, drag previews or app-specific formats.

## Verification

    python3 -I -m unittest discover -s tests -v
    python3 -I tests/open_with.py /path/to/runtime
    python3 -I tests/picker.py /path/to/runtime x86_64
    python3 -I tests/clipboard.py /path/to/runtime
    python3 -I tests/tray.py /path/to/runtime
    python3 -I tests/drop.py /path/to/runtime
    python3 -I tests/hotplug.py /path/to/runtime
    python3 -I tests/graphics.py /path/to/runtime x86_64 i686
    tests/e2e.sh --runtime /path/to/runtime --wayland --repeat 5 --output /tmp/transom.json

The Windows probes require MinGW, PyGObject, Xvfb, xwininfo and bubblewrap. Omit the
architecture to also test the picker with i686 on a WoW64-capable machine.

* The hotplug probe starts a private Sway compositor with headless outputs. One Windows
  process repeatedly enumerates the monitors while the second output is added, rescaled,
  disabled and re-enabled. It checks 96, 120, 144 and 192 DPI. No real display is changed.
* The graphics probe checks pixel readback and presentation using OpenGL and Direct3D 9 on
  Xvfb and headless Weston. It reports the OpenGL renderer. A software renderer such as
  llvmpipe verifies the graphics APIs only. Physical GPU drivers and actual monitor cables
  need separate hardware testing. Use only `x86_64` on kernels without i386 compatibility.

* The picker probe uses a scripted chooser with real Linux files and no Documents mount.
  It verifies editing by replacement, Save As, cancellation and multiple selections.
* The editor probe opens two Linux file URIs in Wine's Notepad through the launcher, invokes
  Save on the second window and checks both files on Linux.
* The desktop tests use private D-Bus services to verify file chooser requests, file descriptor
  transfer and grant cleanup. The [FUSE test](PORTAL-TEST.md) checks the real portal in a disposable mount namespace.
* The drop probe runs Weston with the X11 backend inside a private Xvfb. It needs the Weston
  desktop shell, xdotool, GTK3 with Python GObject bindings and Pillow with XCB support.
  A Windows program copies shared files and Unicode text into a GTK window. The test checks
  rejection, unshared files, symlinks and move-only drags. It also queries Windows monitor DPI
  on two virtual outputs at different scales.
* The tray probe registers a watcher on a private session bus. It checks the Windows tooltip,
  clicks the icon and requests its context menu. Both clicks must reach the Windows callback.
* The clipboard probe needs KWin with its virtual backend, dbus-daemon, wl-copy and wl-paste.
  It sends text, HTML, PNG and file URIs to a Windows program and checks the echoed data on Linux.
  The clipboard belongs to the private compositor. The unshared neighbor must stay out of the result.
* The compatibility lab uses a private Weston compositor and Xvfb for the named app workflows.

Before promoting native mode to the default, repeat the following on GNOME and KDE Wayland and on
X11 where applicable. Record the desktop version, build ID, app version and result of each check.

| Area | Manual check |
|---|---|
| Window management | Pin, reopen, switch focus, use modal dialogs and move between monitors with different scale factors. |
| File portal | Open two files outside Downloads, cancel, save a new Unicode filename, replace it, open another file while running and verify grants disappear on exit. |
| Clipboard and drops | Round-trip formatted text and images. Copy and drop shared files, then check an unshared path remains inaccessible. |
| Tray and media | Activate the tray item, open its context menu, disable notices, play and pause with media keys. |
| Devices | Verify denial first, then enable one resource at a time. Test microphone, camera and CUPS printing. |

## App profiles and recovery

    transom list --json
    transom inspect putty
    transom profile show putty
    transom profile disable putty
    transom profile apply putty
    transom diagnose putty
    transom repair putty

Profiles match the exact WinGet ID, version and verified installer SHA-256. A local filename
or a registry match alone cannot enable one. The reviewed PuTTY and 7-Zip entries keep Wine
dialogs. Explicit desktop preferences take priority. Disabling a profile survives updates.
Applying it again enables matching defaults without changing permissions or user preferences.
An update check clears the installer hash if the registered version changed independently.
An undetected self-update may leave the old identity in place until the next check.

Use `transom inspect APP` for one JSON snapshot of all four [manager](MANAGER.md) panels.
Use `desktop show` to compare the requested settings with runtime support, the current
display and available services. Portal discovery cannot confirm a usable Documents mount
until launch. The diagnostic command checks the prefix, program, runtime and menu entries.
Repair only regenerates menu launchers and icons. It refuses busy or incomplete apps and
pending updates or migrations. It leaves the Windows prefix, user documents and grants alone.


## Appearance, startup and diagnostics

With an appearance-capable runtime, the launcher reads the portal accent and color scheme.
Programs using Windows colorization can pick up the accent. Custom toolkits can ignore it.
If a WPF window stays black, try `desktop set APP wpf-rendering software` and restart it.
Use `system` to remove Transom's override. See [framework testing](FRAMEWORKS.md).

Warm start is off by default. Enabling it allows the Wine server to stay alive for five seconds
after close, so reopening can reuse the sandbox. This can delay maintenance and use extra memory.
Work processes, transient mounts, document sessions, the native picker, camera and microphone
access prevent reuse. Use `desktop set APP warm-start off` to restore normal teardown.

    transom doctor --hardware
    transom test desktop APP --output inventory.json
    transom test desktop APP --guided --output review.json

Use a fresh output path for each report. The first two commands describe detected capabilities.
Only the guided review asks for observed results. Use disposable files on the actual desktop.
Enter y, n or skip for each check. Quit leaves remaining checks untested. A failed observation
returns exit code 1 after writing the report. Reports stay local and do not change app defaults.
Review them before sharing. They include the runtime, recognized package, kernel and desktop
details. Repeat separately on each target shell and GPU.
