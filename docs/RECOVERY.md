# Back up and restore an app

Use a backup to keep one working installation before changing a Windows app or moving to another Wine build. The archive contains the app's private files, registry, saved sign-ins, settings, permissions and Windows executables. **Only restore a trusted backup that you created.** Keep it on private storage. It is compressed and unencrypted.

## Save a copy

Close the app. Finish any update or runtime migration. Choose a new filename outside the apps directory on a filesystem with hard link support.

    transom backup putty "$HOME/putty.transom.tar.gz"

The launcher holds an exclusive app lock while copying. It never stops the app for you. A finished archive has owner-only permissions. Backup refuses existing destinations. The archive covers the current prefix, private home, app data, configuration and update state. Shared Linux folders, external documents, Wine runtimes, rollback snapshots, logs and the desktop's login settings need separate backups.

## Recover a missing installation

Restore only when the original app name is free, under the original Transom home path. Windows shortcuts and registry values can contain that absolute path. For a pinned runtime, make the same build available under the original ID first.

    transom restore putty "$HOME/putty.transom.tar.gz"
    transom diagnose putty
    transom permissions show putty

Restore checks the compressed stream and folder structure before making the app visible. A damaged archive or a name collision leaves the existing installation untouched. It recreates menu entries. Review permissions and the status of any external folders before opening the app. Use `transom repair putty` if menu creation was interrupted.

For a missing menu entry, start with `transom repair APP`. For an interrupted runtime change, use `transom runtime recover APP`. For a recent runtime switch with its original snapshot intact, use `transom runtime rollback APP`. A rollback restores the prefix as it was at the switch. [Runtime management](RUNTIMES.md) covers those choices.

## Prepare future installations

Run `transom prepare` to cache a clean Wine environment before installing apps. Normal installation can also build the template. It contains only files created before the first Windows installer or app runs. It lives outside the app sandbox. Each new installation receives independent writable files and fresh Windows identifiers. A changed runtime, launcher version, registry defaults, locale or timezone can invalidate the template. When the cache is unusable, installation initializes Wine directly.
