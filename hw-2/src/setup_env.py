import base64
import os
import secrets
from pathlib import Path


path = Path('.env')
text = path.read_text() if path.exists() else Path('.env.example').read_text()
lines = []
for line in text.splitlines():
    key, separator, value = line.partition('=')
    if separator and value == 'generate':
        value = (base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
                 if key == 'AIRFLOW_FERNET_KEY' else secrets.token_hex(24))
        line = f'{key}={value}'
    elif key == 'AIRFLOW_UID' and value == 'auto':
        line = f'{key}={os.getuid()}'
    lines.append(line)
new_text = '\n'.join(lines) + '\n'
if not path.exists():
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        stream.write(new_text)
elif text != new_text:
    path.write_text(new_text)
path.chmod(0o600)
Path('evidence').mkdir(exist_ok=True)
