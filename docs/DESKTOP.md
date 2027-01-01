# Linux desktop integration

Use an installed app name in place of putty. Close the app before changing permissions or its display.
The launcher and the Wine build can be upgraded separately. A runtime built from this tree advertises
`desktop_api=2` in BUILD-INFO. Native picker, Wayland, graphics selection, window identity,
clipboard, drag (`wayland_drag`, `x11_drag`) and tray capabilities are checked individually. Missing flags disable the corresponding feature.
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
  With patch 0192, a single-instance app's joining process relays that one-shot
  Wayland activation token through the prefix's private runtime directory (with
  a 15-second monotonic expiry) so foregrounding or restoring an existing
  minimized toplevel submits `xdg_activation_v1.activate` to the compositor.
* An explicit `wayland` request requires a local, user-owned Wayland socket
  and a compatible runtime with winewayland. Native Wayland uses the Transom app ID. X11 grouping by
  that ID is opt-in with `window-identity on`.
  Native mode mounts the compositor socket without the X socket or Xauthority cookie. This grants
  access to compositor protocols. Network access can still expose abstract X sockets.
* `x11` selects X11. Existing isolated X11 settings stay isolated. Close all windows of an app before
  changing backends. Entries sharing one prefix share the first launch's desktop identity until exit.
  Patch 0186 defers X11 focus assignment on restore until minimization clears, so restored windows
  can pass focus to child controls.
* Scaling accepts system, 100, 125, 150, 175 and 200. Overrides set the whole Wine prefix's DPI.
  Returning to system after an override restores the 96 DPI prefix default. On native Wayland,
  runtimes with patch 0157 also report each monitor's effective DPI to per-monitor-aware apps
  when the compositor supplies consistent physical and logical output sizes. Fixed overrides
  keep the same DPI on every output. The compositor may apply additional scaling.
  With patches 0173–0176 and system scaling, a normal per-monitor-aware window can receive
  `WM_DPICHANGED` when the compositor's preferred scale identifies a single output.
  Wayland supplies no global window position. Wine estimates the offset on the destination
  monitor and skips ambiguous moves. System-aware windows with title bars keep their
  logical size. The compositor scales their pixels, which can soften text.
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
video devices. Patch 0164 clears unowned media-type COM pointers so 32-bit DirectShow camera
enumeration does not crash. Recording uses Transom's existing sound filter. This version has no live screen-sharing
bridge. The full session bus and PipeWire socket are never required for file dialogs.

### Audio at startup

Even a silent video can make Wine look for audio devices. Transom passes
playback and permitted microphone input through its filtered PulseAudio
socket. The sandbox has no direct PipeWire socket. On affected versions of
the PipeWire ALSA plugin, probing that missing socket can hang startup.
Transom sets `PIPEWIRE_ALSA=alsa.deny=true` inside the sandbox to skip the
direct connection. An explicit `PIPEWIRE_ALSA` in the app's `env` still wins.
This leaves the host sound settings unchanged.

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
Patch 0162 adds support for receiving `application/rtf`, converting packed uncompressed
24/32-bit bitmaps and limiting incoming data to 64 MiB. Unsupported bitmap layouts and
incomplete data are rejected. File translation uses Downloads and explicit shares.
Dragging an unshared file grants no access. Use Open With for that file.

With patches 0165–0170, OLE targets can receive copies over the core Wayland data device
even when the compositor uses data control for the clipboard. The driver offers both
`text/rtf` and `application/rtf`. Move-only offers are refused. Patch 0177 lets a drag
return to its originating window without stalling while the same thread sends and receives.
Patch 0189 keeps this working when a Wayland target has already read some or
all of the offer. A target can read the selection while the pointer is over it,
before you release the button. Moving away cannot take those bytes back.

Patches 0180 and 0181 retry Wayland clipboard transfers for up to one second
when a Windows app holds the clipboard open. A new Linux copy or clear replaces
the pending one, even during a delayed read. A newer Windows copy takes
precedence. Up to 16 Linux paste requests can wait for the lock. Each request
is tied to the Windows copy it asked for. If that copy changes or the wait
expires, the paste receives no data.

On runtimes with patch 0156, drag a selection with the left mouse button from a Windows
app across the window edge into a Linux app. The source must support OLE copying. On Wayland
the compositor must support version 3 of the data device manager. On X11, runtimes with
`x11_drag` support direct XDND version 5 targets. Use a trusted X display. Other clients
on that display can request the selection during a drop. Transom offers shared
files or Unicode text and leaves the clipboard untouched. Paths through symbolic links and
private files are filtered out of file lists. A selection containing both shared and private
files transfers only the shared files. Drops never move or delete originals.

Patches 0183 and 0184 let the X11 and Wayland drivers exchange Unicode text
when Xwayland forwards only the other protocol's target name. On a shared X11
display the clipboard and file drops now use the same folder map as Wayland.
For example, copying a file from Downloads resolves the folder inside the app
and copying it back returns the Linux path. A file URI with an embedded NUL
is rejected.

Patch 0185 also lets an Xwayland app copy to native Wayland targets through
Mutter's XDND 5 proxy. This requires a recognized Mutter frame or guard window.
If the pointer stops there without finding a target, Wine cancels after four
seconds. On KWin 5.27 use the native Wayland driver for drops to Wayland apps.

**To abandon an X11 drag, move off the destination before releasing.** In tests
on nested Mutter 46, Escape sometimes failed to reach the X11 source once an
external drag started. Releasing over an accepting target could still copy the
selection. This also affected a GTK X11 source. Application cancellation and
destination refusal both prevented delivery.

An outbound drag can transfer up to 1 MiB of Windows selection data. For files, the limit
applies to the names. A pending transfer is cancelled after 60 seconds. This bridge
does not handle virtual files, custom drag images or app-specific formats.

## Verification

    python3 -I -m unittest discover -s tests -v
    python3 -I tests/open_with.py /path/to/runtime
    python3 -I tests/registration.py /path/to/runtime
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
  disabled and re-enabled. A new output then takes the same display index. The probe checks
  that the replacement does not inherit the old scale. It checks 96, 120, 144 and 192 DPI,
  moves a floating window to the 200% and 125% outputs and back, and checks the window DPI,
  monitor DPI and change messages. This requires the fractional scale protocol.
  No real display is changed.
* The graphics probe checks pixel readback and presentation using OpenGL and Direct3D 9 on
  Xvfb and headless Weston. It reports the OpenGL renderer. A software renderer such as
  llvmpipe verifies the graphics APIs only. Physical GPU drivers and actual monitor cables
  need separate hardware testing. Use only `x86_64` on kernels without i386 compatibility.

* The picker probe uses a scripted chooser with real Linux files and no Documents mount.
  It verifies editing by replacement, Save As, cancellation and multiple selections.
* The editor probe opens two Linux file URIs in Wine's Notepad through the launcher, invokes
  Save on the second window and checks both files on Linux. An unhandled Wine exception
  fails the check and prints executable load addresses with process and thread IDs.
* The registration probe compiles 64-bit and 32-bit Windows COM checks in a fresh prefix. It
  forces `CoRegisterClassObject` to fail while marshaling a local server, confirms that the
  class stays unregistered with zero cookie and unchanged factory references, and verifies
  that a subsequent registration and revoke succeed without an unhandled Wine exception.
* The desktop tests use private D-Bus services to verify file chooser requests, file descriptor
  transfer and grant cleanup. The [FUSE test](PORTAL-TEST.md) checks the real portal in a disposable mount namespace.
* The drop probe runs Weston with the X11 backend inside a private Xvfb. It needs the Weston
  desktop shell, xdotool, GTK3 with Python GObject bindings and Pillow with XCB support.
  A Windows program copies shared files and Unicode text into a GTK window on Wayland and
  X11. The X11 checks use both x86-64 and i686 MinGW for outbound copies. GTK also drops
  text and files onto a Windows OLE target on both displays. A malformed URI must not
  resolve to a second file. A large text drag leaves and returns to the same window,
  once without a preview and once after GTK reads all 90,000 bytes during motion.
  The tests check rejection, empty transfers, unshared files,
  symlinks, move-only drags and monitor DPI on two virtual outputs at different scales.
* The tray probe registers a watcher on a private session bus. It checks the Windows tooltip,
  clicks the icon and requests its context menu. Both clicks must reach the Windows callback
  with notifications enabled and disabled. Disabled notifications must stay off the bus.
* The clipboard probe needs KWin with its virtual backend, dbus-daemon, wl-copy and wl-paste.
  It sends text, HTML, PNG, file URIs, bitmaps and RTF to a Windows program and checks the
  echoed data on Linux. The Windows program holds the clipboard open when the HTML arrives.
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
When an open app already follows system appearance, opening another document
uses the running session's settings. If the listener stops or the settings
portal restarts, the launcher reads the settings again.
Programs using Windows colorization can pick up the accent. Custom toolkits can ignore it.
If a WPF window stays black, try `desktop set APP wpf-rendering software` and restart it.
Use `system` to remove Transom's override. See [framework testing](FRAMEWORKS.md).
Patch 0190 restores the active EGL binding after Vulkan driver discovery so 32-bit OpenGL
contexts keep working on Wayland when mixed graphics drivers are installed. Patch 0188
destroys WineD3D's temporary root GL window once the shared context is created so shutdown
does not stall waiting on `WM_QUERYENDSESSION`. Patch 0191 marshals local COM servers before
registering their class object so a failed marshal can be retried cleanly without leaving a
stale `RpcSs` registration on shutdown.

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
