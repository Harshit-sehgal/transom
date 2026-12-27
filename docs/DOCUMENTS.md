# Remember one Linux file

By default, opening a document grants access for that session. Use a remembered
file when a Windows app needs the same document after restarting. A remembered
document has a stable Windows path, so the app can keep it in its recent files.
Transom never remembers a file automatically.

## Give an app access

Close the app. In **Transom Manager → Permissions**, choose **Remember file…**,
select an existing file and review its path. Leave **Allow changes to this file**
unchecked for read-only access. Check it only if you want this app to be able to
edit, replace or delete the file. Confirm with **Remember**.

The same operations are available from the terminal. For example, to let an
app named `editor` read one document, then allow edits and open it, run the
following commands.

    transom documents remember editor ro "$HOME/Documents/notes.txt"
    transom documents list editor
    transom documents remember editor rw "$HOME/Documents/notes.txt"
    transom run editor -- "$HOME/Documents/notes.txt"

The grant applies each time the app starts. Every entry in that Windows
environment can access the same file. Only the selected document is shared.
The app's existing permissions, including network access, still apply. Read-only
access prevents writes to the original through this grant. Apps can retain copies
of the contents in their own storage.

Select an original, regular file outside Downloads and existing shared folders.
Transom rejects symbolic links, files with multiple hard links, protected paths
and overlapping folder permissions. To move from sharing a folder to a single
file, revoke the folder grant first. A remembered file may still require a
second choice in the Windows app if the app stored a different path before the
file was remembered.

## Review, renew or revoke access

Choose **Review remembered files** in the Permissions tab. Each row gives the
local path, access mode and status. The CLI returns the same information as JSON.

| Status | Meaning |
| --- | --- |
| active | The file and parent still match the saved permission. |
| missing | The file or its folder is gone or disconnected. |
| changed | Its identity or metadata changed. |
| unavailable | The path is inaccessible, now a link, or protected. |

A changed, missing or unavailable file stays off the next launch's mount list.
External edits, an interrupted write session and reconnecting removable storage
can require renewal. Check the file first and use **Remember file…** again to
approve it. After a rename, revoke the previous path and choose the new one.
Transom does not search other folders for moved documents.

Choose **Revoke…** next to the file to end future access. You can also use its
original path even if it has been deleted or its drive is disconnected.

    transom documents revoke editor "$HOME/Documents/notes.txt"

Close the app before changing permissions. `transom permissions reset editor`
also clears remembered files and restores the other permission defaults.
Removing the app deletes the index. Backups exclude this host-only index and
the Linux documents themselves. Windows apps may still keep recent-file names
or document copies inside their own backed-up data.

## How saving works

With a working XDG Documents portal, a writable file receives a fresh temporary
grant at each launch. Editors can write a temporary file and rename it over the
original. That permission covers replacements at the selected name in the same
folder for the lifetime of the session. On normal exit the launcher records the
new identity and deletes the temporary grant. Forced termination may leave a
temporary portal entry until the service exits. A later launch uses a new
session identity.

Without the Documents portal, the launcher binds one file. In-place editing is
available, but Linux may refuse an editor's attempt to rename a temporary file
over the mount point. Use Save As in a dedicated writable share in that case.
Read-only files always use a read-only bind. For folder permissions and Linux
file-dialog options see [Desktop integration](DESKTOP.md).
