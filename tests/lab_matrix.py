"""Reproducible workloads for the opt-in compatibility matrix."""
from pathlib import Path
import shutil
from zipfile import ZipFile


def standalone(spec, installer, root):
    """Copy only the pinned executable, never extract paths supplied by the archive."""
    target = root / Path(spec['tool']).name
    if spec['mode'] == 'zip':
        try:
            with ZipFile(installer) as archive, archive.open(spec['tool']) as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst)
        except KeyError as exc:
            raise ValueError('missing pinned executable in ' + spec['id']) from exc
    else:
        shutil.copyfile(installer, target)
    return target


def command(name, app, home, run, attempt):
    """Use fresh files on each restart so previously generated output cannot pass a check."""
    folder = home / 'Downloads' / f'run {attempt}'
    folder.mkdir()
    host = app / 'home/Downloads' / folder.name
    prefix = 'Z:' + str(host).replace('/', '\\')
    source = prefix + r'\sample.txt'
    text = f'input-{attempt}'
    match = f'transformed-{attempt}'
    path = folder / 'sample.txt'
    path.write_text(text + '\n')
    if name in ('zstd', 'lz4'):
        packed = source + '.packed'
        dest = [] if name == 'lz4' else ['-o']
        run('-q', source, *dest, packed)
        restored = prefix + r'\restored.txt'
        run('-dq', packed, *dest, restored)
        ok = (folder / 'restored.txt').read_bytes() == path.read_bytes() == (text + '\n').encode()
    elif name in ('jq', 'yq'):
        path.write_text('{"value":"' + text + '"}')
        ok = text in run('-r', '.value', source).splitlines()
    elif name == 'sd':
        run('input', 'transformed', source)
        ok = path.read_text().strip() == match
    elif name == 'difftastic':
        (folder / 'other.txt').write_text(match + '\n')
        output = run('--color', 'never', source, prefix + r'\other.txt')
        ok = text in output and match in output
    elif name == 'just':
        path.write_text(f'probe{attempt}:\n    echo ready\n')
        ok = f'probe{attempt}' in run('--justfile', source, '--summary').split()
    elif name == 'shellcheck':
        path.write_text('#!/bin/sh\necho "$HOME"\n')
        ok = '[]' in run('--format=json', source).splitlines()
    elif name == 'bat':
        ok = text in run('--plain', '--paging=never', source).splitlines()
    elif name == 'ripgrep':
        ok = text in run('input', source).splitlines()
    elif name == 'fd':
        ok = 'sample.txt' in run('sample', prefix)
    elif name == 'eza':
        ok = 'sample.txt' in run('--color=never', prefix).splitlines()
    else:
        raise ValueError('unknown command workflow')
    if not ok:
        raise RuntimeError(f'{name} returned unexpected results on attempt {attempt}')


def inputs(name, home, attempt):
    folder = home / 'Downloads'
    if name in ('notepad4', 'bowpad', 'gvim', 'litexl'):
        path = folder / f'letter {attempt}.txt'
        path.write_text(f'sample {attempt}\n')
        args = ['-u', 'NONE', '-U', 'NONE', '--noplugin'] if name == 'gvim' else []
        return ['--', *args, path.as_uri()]
    if name == 'sqlitebrowser':
        from contextlib import closing
        import sqlite3
        path = folder / f'items {attempt}.sqlite'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE records (value TEXT)')
            db.execute('INSERT INTO records VALUES (?)', (f'sample {attempt}',))
        return ['db-browser-for-sqlite', '--', path.as_uri()]
    if name == 'autohotkey':
        path = folder / f'example {attempt}.ahk'
        path.write_text(f'MsgBox "Demo", "Transom dialog {attempt}"\n')
        return ['autohotkey64', '--', path.as_uri()]
    if name in ('peazip', 'doublecmd', 'windirstat'):
        (folder / f'sample {attempt}.txt').write_text('sample')
        return ['--', folder.as_uri()]
    if name == 'libresprite':
        from PIL import Image
        path = folder / f'sprite {attempt}.png'
        Image.new('RGB', (128, 128), '#345678').save(path)
        return ['--', path.as_uri()]
    return []
