# Linux desktop integration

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
video devices. Recording uses Transom's existing sound filter. This version has no live screen-sharing
bridge. The full session bus and PipeWire socket are never required for file dialogs.

## Login

    transom autostart enable editor
    transom autostart list
    transom autostart disable editor

Transom removes its own startup entry on uninstall. Applications cannot enable startup through their menu entries.
