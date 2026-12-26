from pathlib import Path
import urllib.parse


def local_path(uri):
    """Decode desktop file URIs once. Reject ambiguous or nonlocal targets."""
    if any(ord(c) < 32 for c in uri):
        raise ValueError('control character in file URI')
    u = urllib.parse.urlsplit(uri)
    if (u.scheme != 'file' or u.netloc.lower() not in ('', 'localhost') or
            not u.path.startswith('/') or u.path.startswith('//') or u.query or u.fragment):
        raise ValueError('only local files are supported')
    path = urllib.parse.unquote(u.path, errors='strict')
    if any(ord(c) < 32 or c == '\\' for c in path):
        raise ValueError('invalid file name')
    return Path(path)
