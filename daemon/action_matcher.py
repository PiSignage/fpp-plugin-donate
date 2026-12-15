"""Stage 13.7.6C: choose a local action; never transmit or execute commands."""
import json
import logging
import os
from pathlib import Path
import re
import stat
import time

LOG = logging.getLogger(__name__)
MAX_BYTES = 65536
MAX_MINOR = 4294967295
CONFIG_KEYS = {'schema_version', 'enabled', 'demo_enabled', 'actions'}
ACTION_KEYS = {'id', 'name', 'enabled', 'currency', 'min_minor', 'max_minor', 'command', 'args', 'priority'}


def catalog():
    # The installer copies the exact same reviewed catalog alongside the daemon.
    path = Path(__file__).resolve().with_name('action_commands.json')
    if not path.is_file():
        path = path.parent.parent / 'lib' / 'action_commands.json'
    with path.open(encoding='utf-8') as file:
        return json.load(file)


def defaults():
    return {'schema_version': 1, 'enabled': False, 'demo_enabled': False, 'actions': []}


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def text(value, limit, blank=False):
    return (isinstance(value, str) and len(value.encode('utf-8')) <= limit
            and (blank or bool(value.strip(' \t\n\r\x00\x0b')))
            and re.search(r'[\x00-\x1f\x7f]', value) is None)


def validate(config):
    if (not isinstance(config, dict) or set(config) not in (CONFIG_KEYS, CONFIG_KEYS | {'execute_enabled'})
            or ('execute_enabled' in config and type(config['execute_enabled']) is not bool)
            or type(config['schema_version']) is not int or config['schema_version'] != 1
            or type(config['enabled']) is not bool or type(config['demo_enabled']) is not bool
            or not isinstance(config['actions'], list) or len(config['actions']) > 100):
        raise ValueError('invalid action configuration')
    commands = catalog()
    ids = set()
    for a in config['actions']:
        if (not isinstance(a, dict) or set(a) != ACTION_KEYS
                or not isinstance(a['id'], str) or not re.fullmatch(r'[a-f0-9]{32}', a['id']) or a['id'] in ids
                or not text(a['name'], 100) or type(a['enabled']) is not bool
                or not isinstance(a['currency'], str) or not re.fullmatch(r'[A-Z]{3}', a['currency'])
                or not integer(a['min_minor'], 1, MAX_MINOR)
                or (a['max_minor'] is not None and not integer(a['max_minor'], a['min_minor'], MAX_MINOR))
                or not text(a['command'], 100) or not integer(a['priority'], 0, 10000)
                or not isinstance(a['args'], list) or len(a['args']) > 20
                or any(not text(arg, 256, True) for arg in a['args'])):
            raise ValueError('invalid action fields')
        ids.add(a['id'])
        spec = commands.get(a['command'], {}).get('args')
        if spec is None or len(a['args']) > len(spec):
            raise ValueError('unsupported action command')
        for index, field in enumerate(spec):
            if index >= len(a['args']):
                if field['optional']:
                    continue
                raise ValueError('missing command argument')
            arg = a['args'][index]
            kind = field['type']
            if kind == 'bool':
                valid = arg in ('true', 'false')
            elif kind == 'int':
                valid = bool(re.fullmatch(r'(?:0|-?[1-9][0-9]{0,9})', arg)) and field.get('min', -2147483648) <= int(arg) <= field.get('max', 2147483647)
            elif kind in ('string', 'datalist'):
                valid = field.get('allowBlanks', False) or bool(arg.strip(' \t\n\r\x00\x0b'))
            else:
                valid = False
            if not valid:
                raise ValueError('invalid command argument')
    return config


def load(directory):
    """Read the current atomic snapshot; unsafe or corrupt files fail closed."""
    dfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        ds = os.fstat(dfd)
        if stat.S_IMODE(ds.st_mode) != 0o700 or ds.st_uid != os.geteuid():
            raise ValueError('unsafe action directory')
        try:
            fd = os.open('actions.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        except FileNotFoundError:
            return defaults()
        with os.fdopen(fd, 'rb') as file:
            fs = os.fstat(file.fileno())
            if not stat.S_ISREG(fs.st_mode) or stat.S_IMODE(fs.st_mode) != 0o600 or fs.st_uid != os.geteuid():
                raise ValueError('unsafe action file')
            raw = file.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError('oversized action configuration')
        return validate(json.loads(raw.decode('utf-8')))
    finally:
        os.close(dfd)


def match(config, amount, currency, demo):
    validate(config)
    if not integer(amount, 1, MAX_MINOR) or not isinstance(currency, str) or not re.fullmatch(r'[A-Z]{3}', currency) or type(demo) is not bool:
        raise ValueError('invalid donation amount, currency or mode')
    if not config['enabled'] or (demo and not config['demo_enabled']):
        return None
    best = None
    for a in config['actions']:
        if not a['enabled'] or a['currency'] != currency or amount < a['min_minor'] or (a['max_minor'] is not None and amount > a['max_minor']):
            continue
        if best is None or a['priority'] > best['priority']:
            best = a
    return best


def dry_run(directory, donation):
    """Called only after authentication, expiry and persistent replay checks."""
    delivery = donation['delivery_id']
    try:
        config = load(directory)
        result = match(config, donation['amount_minor'], donation['currency'], donation['demo'])
        if time.time() >= donation['expires_at']:
            LOG.info('Donation action match expired: %s', delivery)
            return None
        if result is None:
            LOG.info('Donation action dry run: no match (%s)', delivery)
        else:
            LOG.info('Donation action dry run: matched %s (%s), delivery %s; not executed',
                     result['id'], result['command'], delivery)
        return result
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        # Matching failure must not interrupt the independently persisted receipt.
        LOG.warning('Donation action configuration unavailable; skipped match (%s)', delivery)
        return None
