# Live Documents portal test

Run this test as an unprivileged user from the repository root. It needs Linux
with readable and writable `/dev/fuse`, private user and mount namespaces, and
permission to run bubblewrap inside the test namespace. On Ubuntu 24.04 the
required packages are `util-linux`, `bubblewrap`, `dbus-daemon`, `fuse3`,
`xdg-desktop-portal`, `python3-gi` and `gir1.2-glib-2.0`.

```sh
unshare --user --map-current-user --mount --propagation private --keep-caps \
    /usr/bin/python3 -IB tests/portal_live.py
```

Use `--libexec /path/to/usr/libexec` after the script name to test extracted
portal binaries. The default is `/usr/libexec`.

The outer namespace keeps the FUSE mount private. The test starts its own
D-Bus daemon with service activation disabled, permission store and Documents
portal. It supplies a disposable home, data and runtime directories. It drops
the namespace capabilities before starting a nested bubblewrap sandbox.
The sandbox receives only the app-specific Documents view and system tools.

The same sandbox stays open while the broker forwards an existing file, grants
a new save destination, and revokes both grants. The test checks an in-place
edit, creation, replacement of the original with a temporary file, denial of
an unshared neighbor, and failure to reopen either file after revocation. A
second probe grants one remembered file, checks replacement and reopening at
the same guest path across two independent portal sessions, then clears the
permission. A successful run prints `PASS` and exits zero. Missing prerequisites fail the test.

## Exercise Windows dialogs through GTK

Install Xvfb, xdotool, xclip, the x86-64 MinGW compiler and xdg-desktop-portal-gtk.
Choose a runtime with native picker support. A Windows application runs in its own
sandbox with Downloads disabled and no shared folders. A second virtual X display
hosts the GTK picker. The test opens and replaces a file, cancels Save As, selects
two files, saves a new Unicode filename and checks the resulting bytes on Linux.

```sh
unshare --user --map-current-user --mount --propagation private --keep-caps \
    /usr/bin/python3 -IB tests/portal_live.py --runtime /path/to/runtime --gtk
```

Omit `--gtk` to script the selection while still exercising Win32 dialogs and
the Documents mount. For a system without FUSE, use
`python3 -IB tests/picker.py /path/to/runtime x86_64` to check the shared-folder path.

## Check a picker patch before building all of Wine

The picker workflow builds the Unix bridge, Windows dialog DLLs and Explorer from the
pinned source tree. It combines them with a freshly unpacked copy of the matching
stable Wine release in a new directory. It runs both the GTK test above and the
shared-folder tests with 32-bit and 64-bit Windows clients. The 32-bit check
requires a kernel with i386 compatibility and the i686 MinGW compiler.

```sh
tests/picker-runtime.sh /tmp/transom-picker-build
python3 -IB tests/picker.py /tmp/transom-picker-build/runtime x86_64 i686
python3 -IB tests/tray.py /tmp/transom-picker-build/runtime
```

This test directory is disposable. Its mixed runtime is unsuitable for distribution.
The candidate workflow still builds all of Wine before release. See
[desktop testing](DESKTOP.md) for the remaining interactive checks.
