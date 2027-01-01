# Open, remember or recover Linux files

By default, opening a document grants access for that session. Use a remembered
file when a Windows app needs the same document after restarting. A remembered
document has a stable Windows path, so the app can keep it in its recent files.
Transom never remembers a file automatically.

## Choose access when opening a file

Run a single host-side review with the following command. You can supply more
than one path.

    transom documents open editor "$HOME/Documents/notes.txt"

To ask whenever **Open With** or `transom run` would share a new file, close
the application and enable the per-app prompt. Disable the prompt to go back to
ordinary single-session access.

    transom permissions allow editor ask_documents
    transom permissions deny editor ask_documents

The prompt requires GTK 4 and PyGObject. It shows the application ID and the
actual local files before launching or forwarding. A cancellation, timeout or
missing dialog prevents the files from opening. Files already in Downloads or
other permitted folders and existing remembered files keep their current rights.
The Windows picker cannot request persistent access through this prompt.

| Choice | Effect |
| --- | --- |
| Open once | Permit changes for this app session only. |
| Remember read-only access | Use the file on future launches without allowing edits to it. |
| Remember access to edit, replace or delete | Let the app change this document on future launches. |
| Share the entire folder permanently | Requires a separate confirmation. Every file and subfolder becomes writable. |

One decision covers all newly selected files. Persistent choices require a closed
app and documents outside Downloads. The folder option is available only for a
single new document with an eligible parent. A changed document, replaced file,
new link or conflicting permission during approval cancels the affected request.
An existing app session needs a working Documents portal to accept additional
unshared documents. Close and reopen it if the portal is unavailable.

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

## Work safely without the Documents portal

If an editor needs a temporary file and rename, close it and open a private
working copy. Select a regular file outside the app's existing grants. This is
also useful when you want to compare the edited result before replacing anything.

    transom documents stage editor "$HOME/Documents/notes.txt"

Save normally, then close the app. The command prints a unique working-copy ID.
The app can create temporary files in its private working directory. This
operation never mounts the original or its neighboring files. The app keeps its
other permissions. Only one app session can use the copy, and the app must
finish before recovery.

**The original is never updated.** Recover the edited copy to a new name.
Use the ID from the first command or look it up with `pending`.

    transom documents pending
    transom documents recover ID "$HOME/Documents/notes-edited.txt"

`pending` shows the original's status and the files the editor left behind.
If a crash interrupted replacement, inspect the available names. An unfinished
temporary file may contain unsaved changes. To preserve it separately, use
its exact name.

    transom documents recover ID "$HOME/Documents/notes-partial.txt" --file .editor-save.tmp

Recovery refuses an existing destination or the original path, even if the
original was moved or deleted. Choose a destination on a local filesystem with
hard-link support. Recovery publishes a fresh private file atomically. Review
the contents before using them as you would any file produced by the app.

Working copies remain in `working-documents` under Transom's data directory,
including after an app crash, removal or reinstall. Only the specific staging
session mounts its own copy. The new installation never inherits it. Back up
anything important separately. To permanently delete a working copy and its
temporary files after verification, run the following command.

    transom documents discard ID --yes
