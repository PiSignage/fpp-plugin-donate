"""Durable, bounded replay ledger. Record before reporting receipt."""
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile

LIMIT = 4096
MAX_BYTES = 600000

class ReplayLedger:
    def __init__(self, directory, identity):
        self.directory = directory
        self.scope = hashlib.sha256(json.dumps(identity, separators=(',', ':')).encode()).hexdigest()

    def claim(self, event_id, expires, now):
        directory = self.directory
        s = directory.lstat()
        if not stat.S_ISDIR(s.st_mode) or stat.S_IMODE(s.st_mode) != 0o700:
            raise ValueError('unsafe replay directory')
        with os.fdopen(os.open(directory / 'replay.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), 'rb+') as lock:
            self.check(lock)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            path = directory / 'replay.json'
            try:
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
                    self.check(f)
                    raw = f.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES: raise ValueError('oversized ledger')
                    data = json.loads(raw)
            except FileNotFoundError:
                data = {'version': 1, 'high_water': now, 'entries': {}}
            if not isinstance(data, dict) or set(data) != {'version','high_water','entries'} or type(data['version']) is not int or data['version'] != 1 or type(data['high_water']) is not int or not isinstance(data['entries'], dict) or len(data['entries']) > LIMIT:
                raise ValueError('invalid ledger')
            entries = data['entries']
            for key, expiry in entries.items():
                if not re.fullmatch(r'[a-f0-9]{64}:[a-f0-9-]{36}', key) or type(expiry) is not int:
                    raise ValueError('invalid entry')
            # Refuse clock rollback rather than resurrect pruned events.
            if now < data['high_water']: return False
            entries = {k:v for k,v in entries.items() if v > now}
            key = self.scope + ':' + event_id
            if key in entries or len(entries) >= LIMIT or expires <= now: return False
            entries[key] = expires
            data.update(high_water=now, entries=entries)
            fd, name = tempfile.mkstemp(prefix='.replay-', dir=directory)
            try:
                with os.fdopen(fd, 'w') as f:
                    json.dump(data, f, separators=(',', ':'))
                    f.flush(); os.fsync(f.fileno())
                os.replace(name, path)
                dfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try: os.fsync(dfd)
                finally: os.close(dfd)
            finally:
                if os.path.exists(name): os.unlink(name)
            return True

    @staticmethod
    def check(f):
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode) != 0o600 or s.st_uid != os.geteuid():
            raise ValueError('unsafe replay file')
