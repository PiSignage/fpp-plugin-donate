"""FPP Donate lifecycle service; no payment operations."""
import argparse
import fcntl
import http.client
import json
import logging
import os
from pathlib import Path
import re
import signal
import ssl
import stat
import tempfile
import threading
import time
from urllib.parse import urlsplit

UUID = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')
TOKEN = re.compile(r'[0-9a-f]{64}')


def read(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode) != 0o600:
            raise ValueError('unsafe file')
        raw = f.read(65537)
        if len(raw)>65536: raise ValueError('oversized file')
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError('invalid object')
        return data


def origin(url):
    if not isinstance(url, str) or re.search(r'[\\\s\x00-\x1f]', url):
        raise ValueError('invalid origin')
    p = urlsplit(url)
    if p.scheme != 'https' or not p.hostname or p.username is not None or p.password is not None or p.path or '?' in url or '#' in url:
        raise ValueError('invalid origin')
    return p.hostname, p.port or 443


def snapshot(directory):
    private = directory / 'fpp-plugin-donate-private'
    s = private.lstat()
    if not stat.S_ISDIR(s.st_mode) or stat.S_IMODE(s.st_mode) != 0o700:
        raise ValueError('unsafe directory')
    with os.fdopen(os.open(private / 'storage.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), 'rb+') as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError('unsafe lock')
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        c = read(directory / 'plugin.fpp-plugin-donate.json')
        if type(c.get('schema_version')) is not int or c['schema_version'] != 1 or type(c.get('enabled')) is not bool:
            raise ValueError('invalid configuration')
        origin(c['server_url'])
        if not c['enabled']:
            return ('disabled', None)
        try:
            k = read(private / 'credentials.json')
        except FileNotFoundError:
            return ('unpaired', None)
        if k.get('server_url') != c['server_url'] or not UUID.fullmatch(k.get('controller_uuid', '')) or not TOKEN.fullmatch(k.get('token', '')):
            raise ValueError('invalid credentials')
        return ('ready', (c['server_url'], k['controller_uuid'], k['token']))


def verify(identity):
    url, uuid, token = identity
    host, port = origin(url)
    conn = http.client.HTTPSConnection(host, port, timeout=5, context=ssl.create_default_context())
    try:
        conn.request('GET', '/api/fpp/controller', headers={'Accept': 'application/json', 'Authorization': 'Bearer ' + token})
        r = conn.getresponse()
        if r.status == 401:
            return 'rejected'
        if r.status != 200:
            return 'unavailable'
        raw = r.read(65537)
        if len(raw) > 65536:
            return 'invalid_response'
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get('controller_uuid') != uuid or data.get('is_active') is not True or not isinstance(data.get('name'), str):
            return 'invalid_response'
        return 'verified'
    except (OSError, http.client.HTTPException):
        return 'unavailable'
    except (ValueError, TypeError):
        return 'invalid_response'
    finally:
        conn.close()


class Lifecycle:
    def __init__(self, load, request=verify):
        self.load, self.request = load, request
        self.previous = None
        self.state = 'starting'
        self.next = 0
        self.delay = 5

    def tick(self, now):
        try:
            current = self.load()
        except (OSError, ValueError, TypeError, KeyError):
            current = ('storage_error', None)
        if current != self.previous:
            self.previous, self.next, self.delay = current, 0, 5
            self.state = current[0]
        if current[0] != 'ready':
            return self.state
        if now >= self.next:
            result = self.request(current[1])
            # Discard an in-flight result if settings changed during the request.
            try:
                unchanged = self.load() == current
            except (OSError, ValueError, TypeError, KeyError):
                unchanged = False
            if not unchanged:
                self.previous = None
                self.state = 'starting'
                return self.state
            self.state = result
            wait = 60 if result in ('verified', 'rejected') else self.delay
            self.delay = 5 if result == 'verified' else min(60, self.delay * 2)
            self.next = now + wait
        return self.state


def publish(path, state, details=None):
    fd, name = tempfile.mkstemp(prefix='.status-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump({'state': state, 'updated_at': int(time.time()), **(details or {})}, f)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config-dir', type=Path, required=True)
    parser.add_argument('--status', type=Path, default=Path('/run/fpp-donate/status.json'))
    args = parser.parse_args()
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    import asyncio
    from reverb_client import supervise
    logging.getLogger('websockets').setLevel(logging.CRITICAL)
    asyncio.run(supervise(lambda: snapshot(args.config_dir),
                          lambda state: publish(args.status, state), stop, verify,
                          details=lambda state, data: publish(args.status,state,data),
                          replay_directory=args.config_dir / "fpp-plugin-donate-private"))


if __name__ == '__main__':
    main()
