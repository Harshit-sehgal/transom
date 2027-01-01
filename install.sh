#!/usr/bin/env bash
# Transom installer. Per user, no root: nothing outside your home folder is touched.
#
#   ./install.sh                     download the latest release from GitHub and install it
#   ./install.sh --version 0.1.3     install that release
#   ./install.sh --local DIR         install from files that scripts/make-release wrote into DIR (no network)
#   ./install.sh --verify --version X.Y.Z   require GitHub provenance for that release (online, requires gh)
#   ./install.sh --manager          also install the optional transom-manager command (requires GTK 4 to run)
#   ./install.sh --rollback          go back to the runtime and launcher that the last install replaced
#   ./install.sh --uninstall         remove runtime, launcher and the command; keeps your apps and their data
#   ./install.sh --uninstall --purge also delete the apps and everything in the Transom folder (asks you to type "purge")
#
# Result:  $TRANSOM_HOME/runtime   patched Wine (default ~/.local/share/transom/runtime)
#          $TRANSOM_HOME/lib       the launcher with its lib/, recipes/ and shim/
#          ~/.local/bin/transom    link to the launcher
#          *.prev                  the previous runtime and launcher, for --rollback
set -euo pipefail

# GitHub repository (owner/name) that publishes the releases. scripts/make-release can put another one into the copy in a release.
TRANSOM_REPO=${TRANSOM_REPO:-Harshit-sehgal/transom}
# TRANSOM_DOWNLOAD_URL and TRANSOM_API_URL replace the two GitHub addresses (for a mirror or for tests).

base=${TRANSOM_HOME:-$HOME/.local/share/transom}
bindir=${TRANSOM_BIN:-$HOME/.local/bin}
mode=install version='' local_dir='' purge=0 yes=0 manager=0 verify=0

https=(--proto '=https' --proto-redir '=https')
[ -n "${TRANSOM_DOWNLOAD_URL:-}${TRANSOM_API_URL:-}" ] && https=() # a mirror or a test server that you named yourself

die() { echo "install.sh: $*" >&2; exit 1; }
say() { echo "install.sh: $*"; }

while [ $# -gt 0 ]; do
  case $1 in
    --version) version=${2:?--version needs a number}; shift 2 ;;
    --local) local_dir=${2:?--local needs a folder}; shift 2 ;;
    --verify) verify=1; shift ;;
    --manager) manager=1; shift ;;
    --rollback) mode=rollback; shift ;;
    --uninstall) mode=uninstall; shift ;;
    --purge) purge=1; shift ;;
    --yes) yes=1; shift ;;
    -h|--help) [ -f "${BASH_SOURCE[0]:-}" ] || die "see https://github.com/$TRANSOM_REPO"
      sed -n '2,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option $1 (try --help)" ;;
  esac
done

if [ "$verify" = 1 ]; then
  [ "$mode" = install ] || die "--verify is for installing a release"
  [[ $version =~ ^[0-9][0-9A-Za-z.+-]*$ ]] || die "--verify requires --version X.Y.Z (without v)"
  [[ $TRANSOM_REPO =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || die "invalid repository identity"
  command -v gh >/dev/null || die "--verify needs a current GitHub CLI (gh attestation verify)"
fi

manager_link=$bindir/transom-manager
manager_tool=$base/lib/tools/transom-manager
owns_manager_link() {
  [ "$(readlink "$manager_link" 2>/dev/null || true)" = "$manager_tool" ]
}
# Record the choice inside each installed launcher so rollback restores it too.
sync_manager() {
  if [ -f "$base/lib/.manager-enabled" ] && [ -x "$manager_tool" ]; then
    if ! owns_manager_link; then
      ln -sT "$manager_tool" "$manager_link" || say "could not link $manager_link; launch $manager_tool directly"
    fi
  elif owns_manager_link; then
    rm -f "$manager_link"
  fi
  # An absolute Exec works even when ~/.local/bin is missing from the desktop PATH.
  python3 -I - "$manager_tool" "$base/lib/.manager-enabled" <<'PYTHON' || say "could not update the manager menu entry"
import os, pathlib, re, sys

tool, enabled = map(pathlib.Path, sys.argv[1:])
menu = pathlib.Path(os.environ.get('TRANSOM_MENU') or pathlib.Path.home() / '.local/share/applications')
entry = menu / 'org.transom.Manager.desktop'
if re.search(r'[\x00-\x1f\x7f]', str(tool)):
    sys.exit('invalid manager path')
command = re.sub(r'(["`$\\])', r'\\\1', str(tool.absolute())).replace('%', '%%').replace('\\', '\\\\')
text = ('[Desktop Entry]\nType=Application\nName=Transom Manager\nComment=Manage Windows apps\n'
        f'Exec="{command}"\nIcon=system-software-install\nTerminal=false\nCategories=System;Utility;\n')
if enabled.is_file() and tool.is_file() and os.access(tool, os.X_OK):
    menu.mkdir(parents=True, exist_ok=True)
    try:
        with entry.open('x') as f:
            f.write(text)
    except FileExistsError:
        pass  # Preserve entries from other installations or user edits.
elif not entry.is_symlink() and entry.is_file() and entry.read_bytes() == text.encode():
    entry.unlink()
# Only this version's optional Open With handler belongs to us. It is created
# by GTK after a separate opt-in and may outlive the helper during uninstall.
if not enabled.is_file() or not (tool.parents[1] / 'lib/installer.py').is_file():
    entry = menu / 'org.transom.Installer.desktop'
    expected = ('[Desktop Entry]\nType=Application\nName=Install with Transom\n'
                f'Exec="{command}" --open-installer %f\nIcon=system-software-install\n'
                'Terminal=false\nNoDisplay=true\nMimeType=application/vnd.microsoft.portable-executable;'
                'application/x-dosexec;application/x-msi;application/msix;application/msixbundle;'
                'application/appx;application/appxbundle;application/zip;\n').encode()
    if (not entry.is_symlink() and entry.is_file() and entry.stat().st_size == len(expected)
            and entry.read_bytes() == expected):
        entry.unlink()
        import shutil, subprocess
        if shutil.which('update-desktop-database'):
            subprocess.run(['update-desktop-database', str(menu)], capture_output=True, timeout=10)
PYTHON
}

# ---- an app running from the runtime must not be pulled away -------------------------------------------------------
running() { # the process number of an app or launcher that is running, or nothing
  # Read /proc in one process. Match whole arguments so spaces in paths work
  # and never print the command line (it may contain private document names).
  python3 -I - "$base" "$bindir" "$$" <<'PYTHON'
import os, sys

base, bindir, installer = map(os.fsencode, sys.argv[1:])
roots = {os.path.abspath(base), os.path.realpath(base)}
runtimes = tuple(os.path.join(root, d) for root in roots for d in (b'runtime/', b'runtimes/'))
launchers = {os.path.join(root, name) for root in roots for name in (b'lib/transom', b'lib/tools/transom-manager')}
launchers.update(os.path.join(bindir, name) for name in (b'transom', b'transom-manager'))
other = None
for pid in os.listdir(b'/proc'):
    if not pid.isdigit() or pid == installer or int(pid) == os.getpid():
        continue
    prefix = b'/proc/' + pid
    try:
        if os.readlink(prefix + b'/exe').startswith(runtimes):
            other = other or int(pid)
            continue
    except OSError:
        pass
    try:
        with open(prefix + b'/cmdline', 'rb') as f:
            args = f.read().split(b'\0')
            if not launchers.isdisjoint(args):
                if b'_prepare' in args:
                    print(int(pid))
                    break
                other = other or int(pid)
    except OSError:
        pass
else:
    if other is not None:
        print(other)
PYTHON
}
refuse_if_running() {
  local pid i
  for i in {1..20}; do
    # an earlier installation may still be at work on the apps: it stops after the one it is at
    if [ -x "$base/lib/transom" ]; then TRANSOM_HOME=$base "$base/lib/transom" _prepare stop >/dev/null 2>&1 || true; fi
    pid=$(running) || die "could not check for running apps"
    [ -n "$pid" ] || return 0
    [ ! -e "/proc/$pid" ] || grep -qzx _prepare "/proc/$pid/cmdline" 2>/dev/null || break
    sleep 0.5 # it has just ended, or _prepare had only just started
  done
  die "an app is still running (process $pid). Close the app or manager, then run this again."
}

# The first start of each app with another runtime would take many seconds: that work is done now, while nobody waits for it.
prepare_apps() {
  TRANSOM_HOME=$base setsid "$base/lib/transom" _prepare </dev/null >/dev/null 2>&1 &
}

# ---- uninstall and rollback --------------------------------------------------------------------------------------
if [ "$mode" = rollback ]; then
  refuse_if_running
  [ -d "$base/runtime.prev" ] && [ -d "$base/lib.prev" ] || die "no previous version to go back to"
  if [ ! -f "$base/lib.prev/lib/runtimes.py" ] && ! python3 -I - "$base/apps" <<'PYTHON'
import json, pathlib, sys
for path in pathlib.Path(sys.argv[1]).glob("*/app.json"):
    conf = json.loads(path.read_text())
    if "runtime_pending" in conf or conf.get("runtime_selection", "default") != "default":
        sys.exit(1)
PYTHON
  then
    die "the older launcher cannot handle per-app runtimes. Restore the default runtime for pinned apps before rolling back."
  fi
  python3 -I - "$base" <<'PYTHON'
import os, pathlib, sys

base = pathlib.Path(sys.argv[1])
moves = []
for component in ("runtime", "lib"):
    current = base / component
    previous = base / (component + ".prev")
    temp = base / (component + ".tmp")
    if not current.is_dir() or not previous.is_dir():
        sys.exit(f"missing current or previous {component}, cannot roll back")
    if os.path.lexists(temp):
        sys.exit(f"rollback blocked by existing {temp.name}")
    moves.extend(((current, temp), (previous, current), (temp, previous)))

completed = []
try:
    for src, dst in moves:
        src.rename(dst)
        completed.append((src, dst))
except (OSError, KeyboardInterrupt):
    for src, dst in reversed(completed):
        dst.rename(src)
    raise
PYTHON
  sync_manager
  prepare_apps
  say "rolled back; the replaced versions are kept as runtime.prev and lib.prev (run --rollback again to undo)"
  exit 0
fi
if [ "$mode" = uninstall ]; then
  refuse_if_running
  away() { # the menu entries and the update timer name the launcher that goes away
    [ -x "$base/lib/transom" ] || return 0
    TRANSOM_HOME=$base "$base/lib/transom" _menu off || true
    TRANSOM_HOME=$base "$base/lib/transom" auto-update off >/dev/null 2>&1 || true
  }
  if [ "$purge" = 1 ]; then
    if [ "$yes" != 1 ]; then
      echo "This deletes $base with every app, its Wine prefix and its data."
      printf 'Type "purge" to go on: '
      # piped into bash, this script itself is the standard input
      if [ -t 0 ]; then read -r answer; else read -r answer </dev/tty || die "no terminal to ask on: add --yes"; fi
      [ "$answer" = purge ] || die "not confirmed, nothing deleted"
    fi
    case $(readlink -f "$base") in /|"$(readlink -f "$HOME")") die "TRANSOM_HOME is $base: that is not a Transom folder" ;; esac
    [ -d "$base/runtime" ] || [ -d "$base/lib" ] || [ -d "$base/apps" ] || die "$base is not a Transom folder"
    away
    rm -rf "$base"
  else
    away
    rm -rf "${base:?}/runtime" "${base:?}/runtime.prev" "${base:?}/lib" "${base:?}/lib.prev" "${base:?}/fonts" "${base:?}/cache"
    [ -d "$base/apps" ] && say "kept your apps in $base/apps (add --purge to delete them)"
  fi
  [ "$(readlink "$bindir/transom" 2>/dev/null || true)" = "$base/lib/transom" ] && rm -f "$bindir/transom"
  sync_manager
  say "uninstalled"
  exit 0
fi

case $base in *%*|*$'\n'*) die "TRANSOM_HOME must not have a % or a line break: menu entries cannot name such a folder" ;; esac

# ---- checks ------------------------------------------------------------------------------------------------------
[ "$(uname -m)" = x86_64 ] || die "this release is for x86_64 PCs; this one is $(uname -m)"

pm=${TRANSOM_PM:-} # TRANSOM_PM=apt|dnf|pacman|zypper overrides the detection (used by tests)
if [ -z "$pm" ] && [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  ids=$( . /etc/os-release; echo "${ID:-} ${ID_LIKE:-}")
  for i in $ids; do
    case $i in
      debian|ubuntu) pm=apt ;; fedora|rhel|centos) pm=dnf ;; arch|manjaro) pm=pacman ;; opensuse*|suse|sles) pm=zypper ;;
    esac
    [ -n "$pm" ] && break
  done
fi
if [ -z "$pm" ]; then
  for c in apt-get dnf pacman zypper; do command -v "$c" >/dev/null 2>&1 && { pm=${c/apt-get/apt}; break; }; done
fi
# command -> package name for each package manager
pkg() {
  case $1:$pm in
    bwrap:*) echo bubblewrap ;;
    xdg-dbus-proxy:*) echo xdg-dbus-proxy ;;
    python3:pacman) echo python ;;
    python3:*) echo python3 ;;
    openssl:*|cabextract:*|zstd:*|curl:*|gzip:*) echo "$1" ;;
    awk:*) echo gawk ;;
    fc-match:*) echo fontconfig ;;
    tar:*) echo tar ;;
    sha256sum:*) echo coreutils ;;
  esac
}
need=(bwrap xdg-dbus-proxy python3 openssl cabextract zstd fc-match tar gzip awk sha256sum)
[ -z "$local_dir" ] && need+=(curl)
missing=() pkgs=()
for c in "${need[@]}"; do
  command -v "$c" >/dev/null 2>&1 && continue
  missing+=("$c"); pkgs+=("$(pkg "$c")")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "install.sh: missing programs: ${missing[*]}" >&2
  case $pm in
    apt) echo "  sudo apt update && sudo apt install ${pkgs[*]}" >&2 ;;
    dnf) echo "  sudo dnf install ${pkgs[*]}" >&2 ;;
    pacman) echo "  sudo pacman -S ${pkgs[*]}" >&2 ;;
    zypper) echo "  sudo zypper install ${pkgs[*]}" >&2 ;;
    *) echo "  install the packages that provide: ${missing[*]}" >&2 ;;
  esac
  exit 1
fi

# Ubuntu 24.04 and newer can forbid the user namespaces that bwrap needs. Explained, never changed from here.
if ! bwrap --unshare-user --ro-bind / / true 2>/dev/null; then
  cat >&2 <<'EOF'
install.sh: warning: bubblewrap cannot start a sandbox on this computer.
EOF
  if [ "$(cat "${TRANSOM_USERNS_SYSCTL:-/proc/sys/kernel/apparmor_restrict_unprivileged_userns}" 2>/dev/null || echo 0)" = 1 ]; then
    cat >&2 <<'EOF'
  Cause: kernel.apparmor_restrict_unprivileged_userns=1 (Ubuntu 24.04 default). It lets only programs with an AppArmor
  profile create user namespaces, and bwrap has none. Transom will not run apps until you allow it. Either, as root,
  give bwrap a profile (narrow; recommended):

    # /etc/apparmor.d/bwrap
    abi <abi/4.0>,
    include <tunables/global>
    profile bwrap /usr/bin/bwrap flags=(unconfined) {
      userns,
      include if exists <local/bwrap>
    }
    # then: sudo apparmor_parser -r /etc/apparmor.d/bwrap

  or switch the restriction off for the whole computer (until reboot): sudo sysctl kernel.apparmor_restrict_unprivileged_userns=0
  This installer changes no system setting.
EOF
  else
    echo "  Check that user namespaces are allowed (sysctl kernel.unprivileged_userns_clone, user.max_user_namespaces)." >&2
  fi
fi

# ---- get the files and check them ----------------------------------------------------------------------------------
work=$(mktemp -d "${TMPDIR:-/tmp}/transom-install.XXXXXX")
stage=''
trap 'rm -rf "$work" ${stage:+"$stage"}' EXIT
if [ -n "$local_dir" ]; then
  # a copy, so that what was checked is what is unpacked
  src=$work/dl
  mkdir "$src"
  cp "$local_dir"/{SHA256SUMS,BUILD-INFO} "$local_dir"/transom-*.tar.* "$src"/ || die "$local_dir does not hold a release"
else
  src=$work/dl
  mkdir "$src"
  [ -n "$TRANSOM_REPO" ] || [ -n "${TRANSOM_DOWNLOAD_URL:-}" ] ||
    die "this copy does not know where the releases are. Use the install.sh from a release page, set TRANSOM_REPO=owner/name, or use --local DIR"
  if [ -z "$version" ]; then
    version=$(curl -fsSL "${https[@]}" "${TRANSOM_API_URL:-https://api.github.com/repos/$TRANSOM_REPO/releases/latest}" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["tag_name"].lstrip("v"))') ||
      die "cannot find the latest release of $TRANSOM_REPO"
  fi
  url=${TRANSOM_DOWNLOAD_URL:-https://github.com/$TRANSOM_REPO/releases/download}/v$version
  say "downloading Transom $version from ${TRANSOM_DOWNLOAD_URL:-$TRANSOM_REPO}"
  curl -fsSL "${https[@]}" --retry 3 -o "$src/SHA256SUMS" "$url/SHA256SUMS" || die "no release v$version in $TRANSOM_REPO"
  curl -fsSL "${https[@]}" --retry 3 -o "$src/BUILD-INFO" "$url/BUILD-INFO"
fi
[ -f "$src/SHA256SUMS" ] && [ -f "$src/BUILD-INFO" ] || die "$src has no SHA256SUMS and BUILD-INFO"

if [ "$verify" = 1 ]; then
  ref=refs/tags/v$version
  GH_HOST=github.com gh attestation verify "$src/SHA256SUMS" --repo "$TRANSOM_REPO" \
    --cert-identity "https://github.com/$TRANSOM_REPO/.github/workflows/release.yml@$ref" \
    --source-ref "$ref" --deny-self-hosted-runners ||
    die "GitHub provenance verification failed for $TRANSOM_REPO $ref"
  say "verified release manifest for $TRANSOM_REPO $ref"
fi

# Use only exact, unambiguous release filenames, before using any in a URL
# or destination path. Other entries (such as reports) are not installed.
version=$(python3 -I - "$src" "$version" <<'PYTHON'
import pathlib, re, sys

src = pathlib.Path(sys.argv[1])
entries = {}
for line in (src / "SHA256SUMS").read_text().splitlines():
    match = re.fullmatch(r"([0-9a-f]{64}) [ *]([^/\\\s]+)", line)
    if not match or match[2] in entries:
        sys.exit("invalid or duplicate entry in SHA256SUMS")
    entries[match[2]] = match[1]
versions = [m[1] for name in entries if (m := re.fullmatch(r"transom-([0-9][0-9A-Za-z.+-]*)\.tar\.gz", name))]
if len(versions) != 1 or (sys.argv[2] and versions[0] != sys.argv[2]):
    sys.exit("launcher version does not match release")
version = versions[0]
runtime = f"transom-runtime-{version}-x86_64.tar.zst"
if [name for name in entries if name.startswith("transom-runtime-")] != [runtime] or "BUILD-INFO" not in entries:
    sys.exit("missing or mismatched runtime or BUILD-INFO")
for name in ("BUILD-INFO", runtime, f"transom-{version}.tar.gz"):
    (src / (name + ".sha256")).write_text(f"{entries[name]}  {name}\n")
print(version)
PYTHON
) || die "invalid release manifest"
rt_name=transom-runtime-$version-x86_64.tar.zst
lib_name=transom-$version.tar.gz
(cd "$src" && sha256sum --strict -c --quiet BUILD-INFO.sha256) ||
  die "checksum mismatch: BUILD-INFO does not match SHA256SUMS"
glibc_min=$(sed -n 's/^glibc_min=//p' "$src/BUILD-INFO")
glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')
[ -n "$glibc" ] || die "this computer does not use glibc, which the runtime needs"
[ "$(printf '%s\n%s\n' "$glibc_min" "$glibc" | sort -V | head -n 1)" = "$glibc_min" ] ||
  die "glibc $glibc is older than the $glibc_min this runtime was built with"

if [ -z "$local_dir" ]; then
  curl -fsSL "${https[@]}" --retry 3 -o "$src/$rt_name" "$url/$rt_name"
  curl -fsSL "${https[@]}" --retry 3 -o "$src/$lib_name" "$url/$lib_name"
fi
(cd "$src" && sha256sum --strict -c --quiet "$rt_name.sha256" "$lib_name.sha256") ||
  die "checksum mismatch: the files do not match SHA256SUMS, nothing was installed"
say "checksums ok"

# ---- install: unpack beside the target, then swap by renaming -----------------------------------------------------
if { [ -e "$bindir/transom" ] || [ -L "$bindir/transom" ]; } &&
   [ "$(readlink "$bindir/transom" 2>/dev/null || true)" != "$base/lib/transom" ]; then
  die "$bindir/transom belongs to another installation. Move it or choose a different TRANSOM_BIN."
fi
mkdir -p "$base" "$bindir"
stage=$(mktemp -d "$base/.stage.XXXXXX")
mkdir "$stage/runtime" "$stage/lib"
zstd -dc --long=27 "$src/$rt_name" | tar -x -C "$stage/runtime" --no-same-owner
tar -xzf "$src/$lib_name" -C "$stage/lib" --strip-components=1 --no-same-owner
echo "$version" > "$stage/lib/VERSION"
[ -x "$stage/runtime/bin/wine" ] && [ -x "$stage/lib/transom" ] || die "the archives do not hold what was expected"

if [ "$manager" = 1 ] && [ ! -x "$stage/lib/tools/transom-manager" ]; then
  die "this release does not include transom-manager"
fi
if [ -x "$stage/lib/tools/transom-manager" ] && { [ "$manager" = 1 ] || owns_manager_link; }; then
  touch "$stage/lib/.manager-enabled"
fi

put() { # put NAME: the staged NAME becomes $base/NAME, the old one becomes NAME.prev
  if [ -n "$again" ]; then rm -rf "${base:?}/$1" # the same version once more: .prev stays the version before it
  else
    rm -rf "$base/$1.prev"
    [ -e "$base/$1" ] && mv -T "$base/$1" "$base/$1.prev"
  fi
  mv -T "$stage/$1" "$base/$1"
}
refuse_if_running
again=''
[ "$(cat "$base/lib/VERSION" 2>/dev/null || true)" = "$version" ] && [ -d "$base/runtime.prev" ] && [ -d "$base/lib.prev" ] && again=1
put runtime
put lib
ln -sfn "$base/lib/transom" "$bindir/transom"
sync_manager
TRANSOM_HOME=$base "$base/lib/transom" _menu on || say "the menu entries of your apps could not be written again"
prepare_apps
say "installed Transom $version in $base"
case ":$PATH:" in *":$bindir:"*) ;; *) say "add $bindir to your PATH to run 'transom'" ;; esac
[ -d "$base/runtime.prev" ] && say "the previous version is kept for './install.sh --rollback'"
exit 0
