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
successful run prints `PASS` and exits zero. Missing prerequisites fail the test.

This exercises the broker and FUSE directly. The graphical chooser, Windows
dialogs and desktop-specific behavior still need [desktop testing](DESKTOP.md).
