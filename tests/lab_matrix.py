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
    elif name in ('jq', 'yq', 'gojq'):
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
    elif name == 'coreutils':
        import hashlib
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        ok = any(line.lstrip('\\').startswith(digest + ' ') for line in run(source).splitlines())
    elif name == 'ruff':
        py = folder / 'sample.py'
        py.write_text(f'value="{text}"\n')
        run('format', '--isolated', prefix + r'\sample.py')
        ok = py.read_text() == f'value = "{text}"\n'
    elif name == 'pastel':
        colour = f'#12{attempt:02x}56'
        ok = colour in run('format', 'hex', colour).lower().splitlines()
    elif name == 'numbat':
        output = run('--pretty-print', 'never', '-e', f'({attempt} + 2) * 13')
        ok = str((attempt + 2) * 13) in output.splitlines()
    elif name == 'hexyl':
        ok = path.read_bytes().hex() in ''.join(run('--plain', source).split())
    elif name == 'diskus':
        # Windows Diskus measures allocated blocks. Use whole 64 KiB chunks.
        path.write_bytes(text.encode().ljust(65536 * (1 + attempt), b'x'))
        ok = str(path.stat().st_size) in run('--directories=excluded', prefix).splitlines()
    elif name == 'typos':
        path.write_text(f'teh code {attempt}\n')
        run('--isolated', '--write-changes', source)
        ok = path.read_text() == f'the code {attempt}\n'
    elif name == 'typst':
        path.write_text(f'= {text}\n')
        run('compile', source, prefix + r'\output.pdf')
        pdf = (folder / 'output.pdf').read_bytes()
        ok = pdf.startswith(b'%PDF-') and pdf.rstrip().endswith(b'%%EOF')
    elif name == 'pandoc':
        path.write_text(f'# {text}\n')
        ok = f'>{text}</h1>' in run('-f', 'markdown', '-t', 'html', source)
    elif name == 'glow':
        path.write_text(f'# {text}\n')
        ok = text in run('-s', 'notty', source)
    elif name == 'mdbook':
        src = folder / 'src'
        src.mkdir()
        (src / 'SUMMARY.md').write_text('# Summary\n\n- [First](first.md)\n')
        (src / 'first.md').write_text(f'# {text}\n')
        run('build', prefix)
        ok = text in (folder / 'book/first.html').read_text()
    elif name == 'dust':
        ok = 'sample.txt' in run('-c', '-f', prefix)
    elif name == 'dua':
        ok = 'sample.txt' in run('aggregate', source)
    elif name == 'task':
        job = folder / 'Taskfile.yml'
        job.write_text(f'version: "3"\ntasks:\n  probe{attempt}:\n    cmds: [echo ok]\n')
        ok = f'probe{attempt}' in run('--taskfile', prefix + r'\Taskfile.yml', '--list-all')
    elif name == 'zoxide':
        run('add', prefix)
        ok = prefix.lower() in run('query', '--list').lower()
    elif name == 'xh':
        # Render an HTTP request locally. No network connection.
        ok = text in run('--offline', '--print=H', 'GET', 'https://example.invalid/' + text)
    elif name == 'vivid':
        theme = ('molokai', 'one-dark')[attempt % 2]
        rules = run('generate', theme)
        ok = 'di=' in rules and 'ln=' in rules and '*.py=' in rules
    elif name == 'hyperfine':
        import json
        cmd = f'cmd /c echo {text}'
        run('--shell', 'none', '--runs', '1', '--export-json', prefix + r'\timing.json', cmd)
        try:
            timing, = json.loads((folder / 'timing.json').read_text())['results']
            sample, = timing['measurements']
            ok = timing['command'] == cmd and sample['exit_code'] == 0 and 'time_wall_clock' in sample
        except (TypeError, KeyError, ValueError):
            ok = False
    elif name == 'nushell':
        result = run('--no-config-file', '-c', f"'{text}' | str uppercase")
        ok = text.upper() in result.splitlines()
    elif name == 'gdu':
        files = run('--non-interactive', '--show-apparent-size', '--log-file', prefix + r'\report.log', prefix)
        ok = f'{path.stat().st_size} B sample.txt' in files
    else:
        raise ValueError('unknown command workflow')
    if not ok:
        raise RuntimeError(f'{name} returned unexpected results on attempt {attempt}')


def inputs(name, home, attempt):
    folder = home / 'Downloads'
    if name in ('notepad4', 'bowpad', 'gvim', 'litexl', 'notepad3', 'textadept'):
        path = folder / f'letter {attempt}.txt'
        path.write_text(f'sample {attempt}\n')
        args = ['-u', 'NONE', '-U', 'NONE', '--noplugin'] if name == 'gvim' else []
        entry = ['notepad3'] if name == 'notepad3' else []
        return [*entry, '--', *args, path.as_uri()]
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
    if name in ('libresprite', 'nomacs'):
        from PIL import Image
        path = folder / f'sprite {attempt}.png'
        Image.new('RGB', (128, 128), '#345678').save(path)
        return ['--', path.as_uri()]
    return []
