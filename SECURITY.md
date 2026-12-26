# Security

Transom runs Windows programs as your user, inside a sandbox made with bubblewrap. This page says what that protects.
[docs/SECURITY-notes.md](docs/SECURITY-notes.md) has the full review, with each problem found and the test that covers it.

## What an app cannot do

- Browse your full home directory by default. Explicit file selections and folder grants are exceptions.
- Write anywhere but its own folder, your Downloads folder and what you share with it.
- Access the full session bus. A filter lets through desktop notices when permitted. Links and media keys go
  through Transom, which accepts only `http`, `https` and `mailto` links.
- Use the microphone or the camera, unless its setting allows it. Recipes can allow it: Aside's allows the microphone. An app
  with the microphone can also record what the computer plays.
- Load modules into the sound server. The real sound socket would let a sandboxed program create files outside
  the sandbox, so the app gets a filtered one.
- Use system calls that ordinary programs do not need (`bpf`, `io_uring`, `mount`, kernel modules and others).

## What an app can do

These follow from how desktop Linux works. Each one has a setting in the app's `app.json`.

- **Watch the screen and the keyboard of other X11 programs**, and type into them. Programs that run on Wayland natively are
  not affected. `"x11": "isolated"` together with `"network": false` closes this completely; `"isolated"` alone is
  not enough on desktops that let every local program of your user connect to X.
- **Read and change your Downloads folder.** `"downloads": "ro"` or `false`.
- **Reach the network, and services on this computer** (`localhost`): databases, development servers, and the ports of
  other Transom apps. `"network": false`.
- **Use your printers**, only with `"printers": true`. The print system gives an app the same rights as you.
- **Use the graphics driver directly**, which is a large piece of code.

## Desktop permissions

A Windows app can ask the host to show a file chooser. Treat the title, suggested filename and filters
as untrusted. Existing folder selections use the permissions of their mounts.
Outside those mounts, a selection requires the Documents portal and gives the app read and write access.
Selecting a folder includes its contents. A file passed through Open With can join an existing session using the
Documents portal. Permanent folder grants remain in effect until revoked. Avoid granting a parent
folder of anything you want to keep read-only.

Native Wayland connects the app directly to your compositor. Clipboard access and other protocols
depend on that compositor. The launcher leaves out the filesystem X socket and Xauthority cookie
in this mode. The network namespace still matters for abstract sockets. Tray icons, tooltips and
desktop notifications can contain misleading text supplied by the app.

See [Desktop integration](docs/DESKTOP.md) for settings, defaults and fallback behavior.

## Browsers: read this

Chromium browsers put each web page in a sandbox of their own. On Windows, the kernel enforces it. **In Wine it is not a
barrier**: the browser's page `chrome://sandbox` lists the pages as locked down, but Wine does not stop a page's process that has
been taken over from making Linux system calls.

So if a web page breaks out of the browser's page process, it can reach what the whole browser can: its cookies, saved
passwords and Downloads. Transom's sandbox still keeps it from the rest of your files. A browser made for Linux has both
walls. Keep the browser updated (that is what automatic updates are for), and think about using a native browser for your
bank.

Two copies of a browser that talks to its own helper on a local port, as Aside does, share that port. Do not keep two open.

## Updates

For apps with a recipe, the update must come from the servers named in the recipe, match the SHA-256 in the server's answer, and
carry the signature of the publisher whose key is in the recipe. The publisher's installer then runs inside the app's sandbox:
without network when the app is closed, and in the open app's sandbox, with its network, when the app is open.

The signature covers the package, not the version number that the server names. Someone who controls the update server could
therefore offer an old, genuine package under a new number. Transom counts an update as done only when a newer version is really there,
so the installed version stays. For a first install there is nothing to compare with.

Apps by name come from the public winget catalogue. Transom reads it over HTTPS from Microsoft's server. From there on, each step names the
SHA-256 of the next one, down to the installer, and Transom checks them all. Volunteers write the entries and Microsoft's
robots and moderators check them, so the catalogue vouches for an app, not Transom. The whole list is downloaded, so
looking for an app tells nobody what you look for; downloading its entry and its installer does. The installer runs in the
app's own sandbox.

Transom checks downloads against `SHA256SUMS` from the same release page. This detects corruption.
A compromised release page can supply a matching checksum. For releases with signed provenance,
[verify the installer](docs/RELEASE.md) independently, then use `--verify --version X.Y.Z` to
check the manifest against the expected repository, tagged workflow and GitHub-hosted runner.

## Report a problem

Please report it privately through "Report a vulnerability" on the Security page of the GitHub repository, not in a public issue.
