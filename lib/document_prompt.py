"""Host-only Open With consent. Never accept a guest-supplied name or path."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import unicodedata


def _selection(T, app, rest, conf, rows):
    """Only inspect local file arguments accepted by the launcher."""
    import remember
    if rest[:1] == ['--display']:
        if len(rest) < 2 or rest[1] not in ('auto', 'x11', 'wayland'):
            raise ValueError('invalid display option')
        rest = rest[2:]
    if rest and rest[0] in conf.get('entries', {}):
        rest = rest[1:]
    if rest[:1] == ['--']:
        rest = rest[1:]
    shares = [Path(d).expanduser().resolve() for d in conf.get('share', ())]
    if dl := T.downloads(conf):
        shares.append(dl.resolve())
    selected = {}
    for arg in rest:
        if arg.startswith('file://'):
            path = T.documents.local_path(arg)
        elif arg.startswith('/') or not arg.startswith('-') and os.path.exists(arg):
            path = Path(arg).absolute()
        else:
            continue
        if not path.exists():
            if arg.startswith('file://') or path in rows:
                raise ValueError('selected document is missing')
            continue  # Nonexistent command arguments are never mounted.
        if any(path.is_relative_to(root) and path.resolve().is_relative_to(root) for root in shares):
            continue
        if path in rows:
            continue  # Preserve existing access, including stale-grant refusal.
        if path.is_dir():
            raise ValueError('grant access to this folder in Transom Manager first')
        if any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs') for c in str(path)):
            raise ValueError('choose a file without invisible control characters')
        selected[path] = remember._inspect(path, T.unsafe_share)
    return selected


def _snapshot(app):
    import remember
    info = app.dir.stat()
    return (info.st_dev, info.st_ino), app.conf, remember._load(app)


def verify(T, app):
    import remember
    snapshot, selected = app.document_review
    if _snapshot(app) != snapshot:
        raise ValueError('application or permissions changed during review. Open the document again.')
    for path, identity in selected.items():
        if remember._inspect(path, T.unsafe_share) != identity:
            raise ValueError('file changed during review. Check the document and open it again.')


def review(T, app, rest):
    import remember
    with T.runtime_lock(app.dir):
        snapshot = _snapshot(app)
        _, conf, rows = snapshot
        if conf.get('installing') or not conf.get('entries'):
            raise ValueError('finish application installation first')
        selected = _selection(T, app, rest, conf, rows)
        app.document_review = snapshot, selected
        if not selected:
            return True
        downloads = T.downloads()
        persist = not T.app_profiles.session_busy(app) and not (
            downloads and any(path.is_relative_to(downloads.resolve()) for path in selected))
        folder = next(iter(selected)).parent if persist and len(selected) == 1 else None
        if folder:
            roots = [Path(d).expanduser().resolve() for d in conf.get('share', ())]
            if dl := T.downloads():
                roots.append(dl.resolve())
            if (T.unsafe_share(folder) or any(p.is_relative_to(folder) for p in rows)
                    or any(folder.is_relative_to(r) or r.is_relative_to(folder) for r in roots)):
                folder = None
    # No lock while the user decides. Recheck on approval and again under the launch lock.
    choice = ask(app.name, selected, persist, folder)
    if choice == 'cancel':
        return False
    if choice == 'once':
        app.reviewed_files = selected
        return True
    if not persist or choice not in ('ro', 'rw', 'folder') or choice == 'folder' and not folder:
        raise ValueError('invalid document access decision')
    with T.runtime_lock(app.dir, exclusive=True):
        verify(T, app)
        if choice == 'folder':
            T.desktop.permit(conf, ['grant', str(folder)], T.unsafe_share)
            remember.check_folders(rows, conf, T.downloads())
            app.save(conf)
        else:
            remember.check_folders(selected, conf, T.downloads())
            for path, identity in selected.items():
                rows[path] = dict(access=choice, identity=identity, id=secrets.token_hex(12))
            remember._store(app, rows)
        app.document_review = _snapshot(app), selected
    return True


def ask(name, selected, persist, folder):
    payload = dict(name=name, paths=list(map(str, selected)), persist=persist,
                   folder=str(folder) if folder else None)
    try:
        prompt = subprocess.run([sys.executable, '-IB', __file__], input=json.dumps(payload),
                                text=True, stdout=subprocess.PIPE, check=True, timeout=300)
    except subprocess.TimeoutExpired:
        return 'cancel'
    except subprocess.CalledProcessError:
        raise ValueError('cannot confirm file access. Check the display and install GTK 4 and PyGObject.') from None
    return prompt.stdout.strip()


def dialog(name, paths, persist, folder):
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, GLib, Gdk
    if not Gtk.init_check() or not Gdk.Display.get_default():
        raise RuntimeError('no display')

    result = 'cancel'
    loop = GLib.MainLoop()

    def finish(value):
        nonlocal result
        result = value
        loop.quit()
        return False

    window = Gtk.Window(title='Transom — File access', modal=True, default_width=520)
    window.connect('close-request', lambda *_: finish('cancel'))
    keys = Gtk.EventControllerKey()
    keys.connect('key-pressed', lambda _, key, *_args: finish('cancel') if key == Gdk.KEY_Escape else False)
    window.add_controller(keys)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=20, margin_bottom=20,
                  margin_start=20, margin_end=20)
    window.set_child(box)
    title = Gtk.Label(label=f'Allow {name} to open these files?' if len(paths) > 1 else f'Allow {name} to open this file?',
                      xalign=0, wrap=True)
    title.add_css_class('title-3')
    box.append(title)
    files = Gtk.Label(label='\n'.join(paths), selectable=True, xalign=0, wrap=True, wrap_mode=2)
    files.add_css_class('monospace')
    box.append(Gtk.ScrolledWindow(child=files, max_content_height=160, propagate_natural_height=True,
                                  hscrollbar_policy=Gtk.PolicyType.NEVER))
    note = 'Access applies to every program in this Windows environment. Programs can keep copies.'
    if not persist:
        note += ' Remembering requires a closed app and files outside Downloads.'
    box.append(Gtk.Label(label=note, xalign=0, wrap=True))
    modes = [('once', 'Open once — allow changes until the app closes')]
    if persist:
        modes.extend([('ro', 'Remember read-only access'), ('rw', 'Remember access to edit, replace or delete')])
    if folder:
        modes.append(('folder', 'Share the entire folder permanently'))
    buttons = {}
    for key, label in modes:
        button = Gtk.CheckButton(label=label, name=key)
        if buttons:
            button.set_group(buttons['once'])
        buttons[key] = button
        box.append(button)
    buttons['once'].set_active(True)
    controls = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel = Gtk.Button(label='Cancel', name='cancel')
    cancel.connect('clicked', lambda *_: finish('cancel'))
    accept = Gtk.Button(label='Open', name='accept')
    if folder:
        confirm = Gtk.CheckButton(name='confirm-folder')
        confirm.set_child(Gtk.Label(label=f'Allow editing and deleting every file in {folder} and its subfolders.',
                                    xalign=0, wrap=True, wrap_mode=2))
        confirm.set_visible(False)
        box.append(confirm)

        def update(button):
            confirm.set_active(False)
            confirm.set_visible(button.get_active())
            accept.set_sensitive(not button.get_active())

        buttons['folder'].connect('toggled', update)
        confirm.connect('toggled', lambda check: accept.set_sensitive(check.get_active()))

    def submit(*_):
        for key, option in buttons.items():
            if option.get_active() and (key != 'folder' or confirm.get_active()):
                finish(key)

    accept.connect('clicked', submit)
    for button in (cancel, accept):
        controls.append(button)
    box.append(controls)
    window.set_default_widget(cancel)
    window.present()
    cancel.grab_focus()
    loop.run()
    window.destroy()
    return result


if __name__ == '__main__':
    try:
        print(dialog(**json.load(sys.stdin)))
    except (ImportError, ValueError, RuntimeError):
        sys.exit(1)
