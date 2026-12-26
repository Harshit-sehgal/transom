# Contributing to Transom

Reports, fixes and ideas are welcome. For a large change, open an issue first, so that nobody works in vain.

## Report how an app behaves

This is the most useful help, and needs no code. Follow [docs/TESTING.md](docs/TESTING.md) and
[say how it went](https://github.com/Harshit-sehgal/transom/issues/new?template=report.yml), good or bad. Reports from AMD graphics cards, KDE,
and distributions other than Ubuntu and Pop!_OS are especially useful, because Transom was developed on one laptop.

Read `transom logs NAME` before you paste it: it can contain names of your files.

For a hole in the sandbox or the updater, do not open an issue. [SECURITY.md](SECURITY.md) says how to report it privately.

## Change the launcher

The launcher is the file `transom` and the folder `lib`. It is Python and uses the standard library only; please keep it so.

    ./transom doctor                        # runs your checkout with the runtime and the apps you have installed
    python3 -I -m unittest discover -s tests   # offline, about four minutes
    tests/e2e.sh --runtime ~/code/transom-build/runtime   # real PuTTY and 7-Zip

The automated suites allocate their own test homes and Xvfb displays. See [the runtime guide](docs/RUNTIMES.md)
for side-by-side comparisons, fixture hashes and local results.

When trying the launcher manually, set `TRANSOM_HOME` and `TRANSOM_MENU` to other folders. `TRANSOM_HOME` needs a `runtime` in it; a
link to `~/.local/share/transom/runtime` will do. A fix should come with a test in `tests` that fails without it.

## Change Wine

You need Docker and several gigabytes of disk space. The first build takes the longest; later ones compile only what changed.

    scripts/build-wine                      # source in ~/code/transom-build/src, result in ~/code/transom-build/runtime
    cd ~/code/transom-build/src
    git init -q && git add -A -f . && git commit -qm base

Change the source, run `scripts/build-wine` again and try the result with `tests/e2e.sh`. Then commit in `src` and write the
patch into your checkout of Transom, with the next free number:

    git format-patch -1 --start-number 152 -o PATH_TO_TRANSOM/wine/patches

- One fault, one patch. Say in the message which app showed the fault and what Windows does instead.
- Leave `wine/patches/TREE` to the maintainer. CI applies the series on pull requests and verifies
  the tree ID on pushes to main. Your name stays on the patch.
- `build-wine` replaces `src` when `TREE` changes, for example after `git pull`. Write your patch files first.
- A small program that shows the fault is welcome in `wine/checks`.
- Do not use leaked or disassembled Windows code. Public documentation and the behaviour of a test program are fine.

## Send it

Open a pull request against `main`. The tests and `shellcheck` run by themselves. Contributions are under the licence of the part that they
change: see [NOTICE.md](NOTICE.md).

Transom is written with heavy use of AI tools. You may use them too, if you understand and have tested what you send. The Wine project
does not accept code written by AI: do not send patches from here to it.
