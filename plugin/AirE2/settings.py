# -*- coding: utf-8 -*-
"""Ustawienia wtyczki i plik konfiguracyjny odbiornika."""
import json
import os

CONF = '/etc/enigma2/aire2.json'
AMBIENT = ('lava', 'static', 'off')
DEFAULTS = {'name': u'Dekoder', 'ambient': u'lava', 'device': None, 'password': u'',
            'updates': True, 'skip': u'', 'debug': False}
# nazwa w sieci ma najwyżej 63 bajty, z czego 13 zajmuje identyfikator odbiornika
MAX_NAME = 50
MAX_PASSWORD = 32
TEXT = type(u'')


def to_text(value):
    return value.decode('utf-8', 'replace') if isinstance(value, bytes) else value


def clean_name(value):
    # % ma w Shairport Sync znaczenie specjalne
    value = u''.join(c for c in to_text(value) if c != u'%' and ord(c) >= 32).strip()
    # cięcie po bajtach, bez połówek znaków
    return value.encode('utf-8')[:MAX_NAME].decode('utf-8', 'ignore').strip()


def valid_password(value):
    return len(value) <= MAX_PASSWORD and all(33 <= ord(c) <= 126 for c in value)


def load_conf():
    conf = dict(DEFAULTS)
    try:
        with open(CONF) as f:
            saved = json.load(f)
    except (IOError, OSError, ValueError):
        return conf
    if not isinstance(saved, dict):
        return conf
    for key in ('updates', 'debug'):
        if isinstance(saved.get(key), bool):
            conf[key] = saved[key]
    for key in ('device', 'skip'):
        if isinstance(saved.get(key), TEXT) and saved[key]:
            conf[key] = saved[key]
    if saved.get('ambient') in AMBIENT:
        conf['ambient'] = saved['ambient']
    elif saved.get('ambi') is False:    # ustawienie z wersji 1.2 i starszych
        conf['ambient'] = u'off'
    if isinstance(saved.get('name'), TEXT):
        conf['name'] = clean_name(saved['name']) or conf['name']
    if isinstance(saved.get('password'), TEXT) and valid_password(saved['password']):
        conf['password'] = saved['password']
    return conf


def write_private(path, data):
    """Zapis przez plik tymczasowy: przerwany nie niszczy poprzedniej wersji."""
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as f:
        os.chmod(tmp, 0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.rename(tmp, path)


def save_conf(conf):
    try:
        write_private(CONF, json.dumps(conf).encode('utf-8'))
        return True
    except (IOError, OSError):
        return False


def quote(value):
    value = u''.join(c for c in to_text(value) if ord(c) >= 32)
    return u'"' + value.replace(u'\\', u'\\\\').replace(u'"', u'\\"') + u'"'


def receiver_config(conf, device, pipe):
    lines = [u'general = {', u'  name = %s;' % quote(conf['name']), u'  output_backend = "alsa";']
    if conf['password']:
        lines.append(u'  password = %s;' % quote(conf['password']))
    lines += [u'};',
              u'metadata = { enabled = "yes"; include_cover_art = "yes"; pipe_name = %s; };' % quote(pipe),
              u'alsa = { output_device = %s; };' % quote(device),
              u'diagnostics = { log_verbosity = %d; };' % (1 if conf['debug'] else 0), u'']
    return u'\n'.join(lines).encode('utf-8')
