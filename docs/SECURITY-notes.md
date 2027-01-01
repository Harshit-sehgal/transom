# Transom: security review of the sandbox

How this was done: the launcher (`transom`) and the sandbox it builds were attacked as a hostile Windows program
would, one that can also make Linux system calls directly and write any file in its own folders. Each finding is
**fixed** (with a test in `tests/test_transom.py` that fails without the fix) or **accepted** (with the reason, and
what a user can do about it).

## What an app is

An app runs in its own bubblewrap sandbox, as the user, with these folders of the host:

| in the sandbox | is | access |
|---|---|---|
| `prefix`, `home`, `data` of the app | the app's own files | read and write |
| `updates` of the app | the installer of an update | read only |
| Downloads | the user's Downloads folder | `"downloads": "rw"` (default), `"ro"` or `false` |
| `share` folders in `app.json` | what the user listed | read and write, checked (see S7) |
| files given to `transom run` | what the user opened | read and write |
| the runtime, `/usr`, `/etc`, `/sys` | the system | read only |

Everything else is not there: not the home folder, not `~/.ssh`, not the other apps, not `/run/user/UID`, not `/tmp`.
The sandbox has its own pid, ipc, uts (hostname `transom`), cgroup and user namespaces, no new user namespaces
(`--disable-userns`), `--new-session`, no capabilities and a system call filter (S9).

The launcher runs **outside** the sandbox with the user's rights. The danger is the places where it touches a file
that the app can influence: everything in `prefix`, `home` and `data` is the app's. The rule now: the launcher reads
and writes there only through `read_under`, `write_under`, `list_under` and `extract_zip` (one path component at a
time, `O_NOFOLLOW`, regular files only, size limits), never through a plain `open`, `copy` or `rglob`.
Its own files (`app.json`, `last-run.log`, icons, menu files, the updates folder) are in the app's folder but
not mounted into the sandbox, so the app cannot replace them with links.
The template for new Windows environments (`cache/prefix.zip`) is not mounted either. It is made before any program
of an app has run, and each environment made from it gets its own `MachineGuid`, so that apps cannot recognise each other.

## Findings

Severity: **high** = code runs or user files are read or changed outside the sandbox; **medium** = the sandbox is
weaker than it looks; **low** = nuisance, information, or needs the user to do something first.

### Fixed

**S1 (high) Links in the app's folders led the launcher to files of the user.**
`shutil.copy` to `prefix/drive_c/windows/system32/d3dcompiler_47.dll` (done at every `run` for some apps) and to
`Fonts/SegoeFluentIcons.ttf`, the portable copy, and zip extraction all followed a link that the app had put at the
destination, so the launcher overwrote any file the user can write. The font copy also read its source from the app's
stage folder: a link there to `~/.ssh/id_rsa` put a copy of the key where the app can read it.
Fix: `write_under` / `read_under` / `extract_zip`; a link at the destination is replaced, a link on the way is an error,
a link at the source is refused. Tests: `SafeFiles.test_security_*`, `test_security_zip`.

**S2 (high) `.desktop` injection.** `StartupWMClass=` came from the program name in the package manifest or a zip
(`Executable="a&#10;Exec=..."` makes a line break); titles only lost characters below 0x20. A package could add its own
`Exec=` and run on the host outside the sandbox when the user clicked the menu entry. Fix: every value is cut to one
line of plain text (`desktop_text`), the window class is limited to `[A-Za-z0-9._+-]`, ids of entries are cleaned, the
words of `Exec=` refuse control characters, the icon must be a PNG. Tests: `Menu.test_security_desktop_injection*`.

**S3 (medium) A link or file name could add a second command to the fifo.** `transom run APP file:///a%0Awine%20evil.exe`:
the check for a line break came before `%0A` was decoded, so a second line reached the sandbox's `eval` (inside the
sandbox, but a web page could trigger it through the registered link type). Fix: the check is after decoding, for all
control characters; `send_line` checks again and caps the length at 4000 bytes (a line must be written in one piece:
pipe writes up to 4096 bytes are atomic, longer ones from two callers could mix). Tests: `Run.test_security_fifo_injection_through_links`,
`Sandbox.test_security_fifo_lines`.

**S4 (medium) Link type hijack.** An installed app could register `http`, `https`, `mailto`, `file`, `ssh` or the
type of another program, and the menu entry then offered itself for it. Fix: only a recipe with `"browser": true` gets
`http`/`https` (and `text/html`), the types in `KEEP_SCHEMES` are never given, nor any type that another program (the
desktop's `mimeinfo.cache` files, flatpak, other transom apps) already opens. The user's chosen default is never
changed by transom. Tests: `Pure.test_security_scheme_hijack`, `Menu.test_security_scheme_*`.

**S5 (medium) The sandbox could call the desktop portal.** The D-Bus proxy let the app call
`org.freedesktop.portal.OpenURI.OpenURI` with any link. The app can do that without `xdg-open` (it talks to the socket
itself), and the portal then starts whatever program the desktop has for the link type. Fix: no `--call` rule. `shim/xdg-open`
writes the link to a pipe; the launcher reads it while the app is open, accepts only `http`, `https` and `mailto`
in plain characters, at most one a second, and calls the portal itself (`serve_links`). Tests: `Links.*`.

**S6 (medium) Icons and menu files read through links.** `find_icon` and `read_desktop` followed links, and the icon
was copied with `shutil.copy`: a link to a private file copied it elsewhere, a pipe stopped the launcher. Fix: safe
reads, PNG signature and size limit. Tests: `Menu.test_security_icon_*`, `SafeFiles.test_security_menu_files_of_the_app`,
`test_security_registered_schemes_reads_no_links` (a pipe in place of `user.reg` does not hang).

**S7 (medium) `share` folders at launch points.** A folder in `app.json` that contains or is `~/.local/bin`, the
menu folder, `~/.config/autostart`, `~/.bashrc`, the transom folder, the runtime dir (`/run/user/UID` holds the real D-Bus
socket) or the launcher itself lets the app plant code that the user starts later. Fix: `unsafe_share` refuses them
(also through links, also when the user opens such a file with `transom run`), with a message. Tests: `Cmdline.test_security_share_*`,
`Pure.test_unsafe_share`, `Run.test_security_files_that_could_plant_code_are_refused`.

**S8 (medium) The folder for updates.** The first plan was to download installers to `app.data/updates`. The app
owns `data`: it can put a link there, and the launcher (which writes the download, outside the sandbox) would write
through it. The installer is therefore kept in `app/updates` (beside `data`, not in it), which every sandbox gets read
only; it must exist when a sandbox starts so that an open sandbox sees files that come later. Tests:
`Updates.test_security_updates_folder_is_not_the_apps`, `Sandbox.test_security_updates_folder_is_read_only`.
The version folders are read with `list_under`: a link or an empty folder is not a version (`test_security_hostile_version_folders`).

**S9 (medium) Kernel attack surface.** `--disable-userns` (no nested user namespaces) and a hand-made BPF filter (x86-64)
that returns EPERM for `kexec_*`, `bpf`, `perf_event_open`, the key calls, `io_uring_*`, the mount API,
`mount`, `pivot_root`, `swapon`, module loading, `open_by_handle_at`, `settimeofday`, `reboot`... and for any other kind of system call than
x86-64 (32-bit and x32 would bypass the numbers; only `modify_ldt` and `set_thread_area` pass the 32-bit way, which Wine needs for 32-bit Windows programs), and for the `ioctl`s `TIOCSTI` and `TIOCLINUX` (typing into a terminal; also
stopped by `--new-session`). Not blocked, on purpose: `userfaultfd` (Wine calls it: found by running Wine under strace; the kernel setting `vm.unprivileged_userfaultfd` decides), `ptrace`, `process_vm_*`, `modify_ldt`, `clone3`, `personality` (Wine
and its debugger need them; the targets are only in the sandbox's own pid namespace). On other CPUs the filter is off
(`doctor` says so). Test: `Sandbox.test_security_no_new_user_namespaces_and_filtered_calls`.

**S10 (low) Environment and identity.** `--clearenv` already kept the user's variables out. Now also: `LANG=C` or a
non-UTF-8 locale becomes `C.UTF-8` (Wine needs UTF-8 for file names), the hostname inside is `transom` (it was the
real one), names of variables in `env` are checked, a nested X server gets no X cookie. Tests: `Cmdline.test_environment`,
`test_security_environment_of_the_user_does_not_leak`, `test_lang_c_gets_utf8`, `test_walls`.

**S11 (low) `/etc` secrets.** `/etc` is read only and shows what the system shows to every user. The folders that
may hold secrets a user could read (`ssh`, `NetworkManager`, `wireguard`, `openvpn`, `ssl/private`, `sudoers.d`, `cups`, ...)
are replaced by empty ones. Test: `Cmdline.test_etc_secrets_hidden`.

**S12 (low) Zip bombs and full disks.** A zip is checked against the free space and a limit before it is unpacked; the
install and each update need free space first; a full disk gives a clear message. Tests: `SafeFiles.test_zip_too_big_for_the_disk`,
`Install.test_low_disk_space`, `Install.test_disk_full_message`.

**S13 (low) Removing and stopping.** `remove` held no lock, so a start could run between stopping and deleting; it now holds
the app's lock until the folder is gone. A sandbox that ignores `wineserver -k` is ended through its launcher (the pid is
checked to be a transom process). Test: `Install.test_security_remove_while_running`, `test_stuck_wine_is_ended_by_stop`.

### Found by a second, independent review, and fixed

Tests: `Hostile.*`, `Cmdline.test_x11_isolated_has_no_host_display`, `tests/test_sound.py`, `tests/test_omaha.py`.

- **S28 (high)** The package name in a `--with` framework became a folder name without a check: `..` in it made the launcher unpack
  files anywhere in the user's folders. Only plain characters are allowed now.
- **S29 (medium)** Logs and titles were printed as the app wrote them, with terminal control codes (window title, clipboard, hidden lines).
  They are removed, and only the end of a big log is read.
- **S30 (medium)** The sandbox got the whole Xauthority file, with the cookies of other displays (`ssh -X`, VNC). It now gets the one
  of its own display.
- **S31 (low)** The lock of an app was released before its session files were deleted, so a start at that moment failed.
- **S32 (low)** The sound filter kept frames of 16 MB for up to 64 connections (now 1 MB each), and told the app about other programs' streams.
- **S33 (low)** An odd answer of one update server ended the updates of all apps. A manifest of any size was read into memory.
- **S34 (low)** An app could take the rights off a folder and so make `remove` fail halfway.
- **S35 (low)** `file://name` without a full path opened a file of the current folder. `mailto:` links could name a file to attach.
- **S36 (low)** `share` allowed settings folders such as `~/.config/fish` or `~/.local/share/systemd`. Folders in hidden folders of the home
  folder are now refused, as are the usual start-up files.
- **S37 (low)** `install.sh --local` checked files and then unpacked them from a folder that others might change. It works on a copy now;
  `--purge` refuses folders that are not Transom's.

### The winget catalogue and other additions of 0.2

- **Catalogue.** The index, the version lists and the manifests come over HTTPS from Microsoft's server. The index names the
  SHA-256 of each version list, the list that of each manifest, and the manifest that of the installer; a file with another sum is
  deleted. The index itself is only as safe as that HTTPS connection, because its package signature is not checked. Its text is
  untrusted all the same: names are shown without control characters and never become paths or shell words unquoted. What an
  installer does stays in the sandbox of its app. Tests: `Catalogue.test_security_*` in `tests/test_winget.py`.
- **Parts of Windows.** WebView2 and Microsoft's frameworks come from the same catalogue with the same checks, one copy for each app.
- **Printers.** `"printers"` gives the app the socket of the print service, through which it can see and send print jobs. It is off by default.
- **Fonts.** The app sees fonts of the system as links in `C:\windows\Fonts`. They point into `/usr`, which is read only.

### Settings that close what cannot be closed by default

| setting in `app.json` | for |
|---|---|
| `"downloads": "ro"` or `false` | the app can read (and by default write) everything in Downloads (S14) |
| `"network": false` | no network at all: closes the abstract sockets and the localhost services (S15, S16) |
| `"x11": "isolated"` | an X server of its own (Xephyr, or Xwayland on Wayland): the app cannot watch other windows or keys (S17) |
| `"notifications": false` | no desktop notices (S18) |
| `"camera": true` | the camera is off unless asked for (already so) |

### Accepted

**S14 Downloads is writable and readable (default `rw`).** Apps need to save files; every download of the user is in
that folder. Mitigation: `"ro"` or `false`. Test: `Sandbox.test_downloads_ro`, `Cmdline.test_downloads_modes`.

**S15 Abstract unix sockets with the host's network.** The sandbox does not unshare the network (apps need it), so
it shares the abstract socket namespace: the X server's `@/tmp/.X11-unix/X0` can be reached whatever is mounted. With an X
cookie this is the same access the app has anyway; without a cookie (`xhost +si:localuser:you`, the default on many desktops)
the app can connect to **the host X server even with `"x11": "isolated"`**. A session bus on an abstract address
would skip the proxy filter the same way. `transom doctor` tests the X socket and warns about both.
Mitigation: `"network": false` (a new network namespace has its own abstract sockets). Test: `Sandbox.test_security_abstract_sockets_with_shared_network`.

**S16 Services on `localhost` of the host** (databases, dev servers, CUPS, the D-Bus tcp...) are reachable, as is
`/proc/net` (the list of connections). Same remedy: `"network": false`.

**S17 X11.** Any X client can read every key and every window of the same server, and send keys to them (XTEST). This is
how X works; the default has to be the host display for the windows to be normal. `"x11": "isolated"` starts a nested
server: no other window can be seen, the clipboard is not shared, there is no window manager unless one is started
in it, and (S15) it is only as isolated as the network setting allows. Needs Xephyr (or Xwayland); not checked with Xwayland.
Test: `Sandbox.test_security_isolated_x`.

**S18 Notifications** (`org.freedesktop.Notifications` is allowed through the proxy): an app can show any text as a notice,
also one that looks like a notice of the system, and close the notices of others. The proxy cannot filter by content. `"notifications": false` removes it.

**S19 Sound and GPU.** The app never gets the real PulseAudio socket (it would give the microphone, other programs' sound
streams and modules that create files and ports outside the sandbox). It gets the socket of a filter (`lib/sound.py`) that passes on playback commands and, with `"microphone": true`, recording.
The launcher binds only that socket at `$XDG_RUNTIME_DIR/pulse/native`, read only. `/dev/dri` and `/dev/nvidia*` are the drivers' own attack surface; they are what makes graphics fast. Tests: `tests/test_sound.py`, `Cmdline.test_security_sound_only_through_the_filter`.
`/dev/video*` only with `"camera": true`. `/dev/ntsync` (locks and events, Linux 6.14 and later) is open to every user of the computer; `"ntsync": false` keeps it out.

**S20 `/sys`, `/proc`, `machine-id`.** `/sys` is read only and shows hardware (MAC addresses, DMI) that Wine and the GPU
stack look at; `/etc/machine-id` identifies the computer. `/proc` is the sandbox's own (pid namespace), except `/proc/net`
(S16). Nothing here lets the app change anything.

**S21 The fifo evaluates shell lines.** Whoever can write to it runs commands in the sandbox. Only the sandbox and
the launcher can: the app already has a shell there. No line from the fifo is ever run outside. The launcher writes to it
only lines it built (arguments quoted with `shlex.quote`, no control characters) and fixed media-button commands.

**S22 Opening a file gives the app write access to it** (`transom run APP FILE`, a file from the desktop): that is what
the user asked for. Folders such as the home folder, launch points (S7) and the runtime directory are refused.

**S23 `ptrace` and Yama.** Allowed in the sandbox: it only reaches processes of the sandbox's own pid namespace.

**S24 Disk, CPU, memory.** An app can fill the disk (its log is in the app's folder, written by bwrap's output), use all cores
or memory. No cgroup or quota is set. A user session with `systemd-run --user -p MemoryMax=...` can limit it.

**S25 The VC++ runtime appx** (`aka.ms` link) is downloaded over https without a hash (the shader compiler has one). The launcher
reads its manifest and unpacks it (S28); its code runs only in the sandbox. Accepted until Microsoft publishes a stable hash.

**S38 An app can stop its own updates** by making a version folder with a high number: the folders are the app's. It cannot stop those of
other apps.

**S26 Hard links.** An app cannot link to a file of the user: every folder it can write is its own bind mount, and a hard link
across mounts fails (`EXDEV`), as does one to a file it cannot see. Test: `Sandbox.test_security_no_hard_link_to_other_mounts`.

**S27 Two users on one computer.** The nested X server of `"x11": "isolated"` and the socket of the D-Bus proxy are in
places other users of the same machine could reach only when file permissions allow it (`/tmp/.X11-unix` is open
to all by X's design). Transom assumes one user per desktop.

## Not in scope here

The Wine build itself (`wine/`), `lib/omaha.py` (hash checks of the downloads) and the recipes are other parts. A
hostile program that Wine itself cannot contain can still do all that the user can do inside the folders in the table at
the top; that is what the sandbox is for.
