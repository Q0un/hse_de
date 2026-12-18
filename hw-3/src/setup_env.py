import os
import secrets
from pathlib import Path

path = Path('.env')
original = path.read_text() if path.exists() else Path('.env.example').read_text()
lines = []
for line in original.splitlines():
    key, separator, value = line.partition('=')
    lines.append(f'{key}={secrets.token_hex(24)}' if separator and value == 'generate' else line)
content = '\n'.join(lines) + '\n'
if not path.exists():
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(content)
elif content != original:
    path.write_text(content)
path.chmod(0o600)
Path('evidence').mkdir(exist_ok=True)
Path('evidence').chmod(0o777)
