# -*- coding: utf-8 -*-
"""Jeden czytelny log: opis dekodera, zdarzenia wtyczki i komunikaty odbiornika."""
from __future__ import print_function
import os
import platform
import sys
import time
import traceback

from . import system
from .version import VERSION

PATH = system.RUN + '/aire2.log'
SESSIONS = 3            # tyle ostatnich uruchomień zostaje
MAX_SIZE = 512 * 1024
KEEP = 192 * 1024       # tyle końcówki zostaje po skróceniu

secrets = []            # hasła, które nie mogą trafić do pliku


def to_str(text):
    """Zwykły napis w Pythonie 2 i 3."""
    if isinstance(text, bytes):
        return text if str is bytes else text.decode('utf-8', 'replace')
    return text.encode('utf-8') if str is bytes else text


def read(path, limit=4096):
    try:
        with open(path, 'rb') as f:
            return to_str(f.read(limit)).replace('\0', ' ').strip()
    except (IOError, OSError):
        return ''


def write(text):
    text = to_str(text)
    for secret in secrets:
        text = text.replace(to_str(secret), '***')
    stamp = time.strftime('%d.%m %H:%M:%S')
    lines = ''.join('%s %s\n' % (stamp, line.rstrip()) for line in text.splitlines() if line.strip())
    try:
        with open(PATH, 'ab') as f:
            f.write(lines if str is bytes else lines.encode('utf-8', 'replace'))
            size = f.tell()
        if size > MAX_SIZE:
            shorten()
    except (IOError, OSError):
        pass


def shorten():
    with open(PATH, 'rb') as f:
        f.seek(-KEEP, 2)
        tail = f.read()
    with open(PATH, 'wb') as f:
        f.write(b'[... starsza czesc skrocona ...]\n' + tail.split(b'\n', 1)[-1])


def error():
    """Zapisuje pełny ślad bieżącego wyjątku."""
    traceback.print_exc()
    write('BŁĄD\n' + to_str(traceback.format_exc()))


def start():
    """Nowa sesja: poprzednie logi przesuwają się na .1 i .2"""
    for n in range(SESSIONS - 1, 0, -1):
        old = PATH if n == 1 else '%s.%d' % (PATH, n - 1)
        if os.path.exists(old):
            os.rename(old, '%s.%d' % (PATH, n))
    write('===== AirE2 %s: start =====' % VERSION)
    write(describe())


def _meminfo():
    values = dict(line.split(':', 1) for line in read('/proc/meminfo').splitlines() if ':' in line)
    return ', '.join('%s %s' % (name, ' '.join(values[key].split())) for name, key in
                     (('razem', 'MemTotal'), ('dostępne', 'MemAvailable'), ('wolne', 'MemFree')) if key in values)


def _free(path):
    try:
        st = os.statvfs(path)
        return '%d MB' % (st.f_bavail * st.f_frsize // 1048576)
    except OSError:
        return '?'


def describe():
    """Wszystko, o co trzeba by było dopytywać."""
    def item(name, func):
        try:
            value = func()
        except Exception as e:
            value = '? (%s)' % e.__class__.__name__
        return '%s: %s' % (name, value or '?')

    def model():
        names = [read('/proc/stb/info/' + n) for n in ('boxtype', 'vumodel', 'hwmodel', 'gbmodel', 'model')]
        return ', '.join(sorted(set(n for n in names if n))) or read('/etc/hostname')

    def image():
        text = read('/etc/image-version') or read('/etc/issue')
        return ' | '.join(line.strip() for line in text.splitlines() if line.strip())[:400]

    def screen():
        from enigma import getDesktop
        size = getDesktop(0).size()
        return '%dx%d' % (size.width(), size.height())

    def avahi():
        running = system.find_process('avahi-daemon')
        return ('działa' if running else 'NIE DZIAŁA') + (', brakuje: ' + ', '.join(system.missing_packages())
                                                          if system.missing_packages() else '')

    return '\n'.join([
        item('Model', model),
        item('Obraz', image),
        item('Procesor', lambda: '%s, %s, jądro %s' % (system.arch() or 'nieobsługiwany', platform.machine(), platform.release())),
        item('glibc', lambda: os.confstr('CS_GNU_LIBC_VERSION')),
        item('Python', lambda: sys.version.split()[0]),
        item('Ekran', screen),
        item('Pamięć', _meminfo),
        item('Miejsce', lambda: '/tmp %s, / %s' % (_free('/tmp'), _free('/'))),
        item('Karty dźwiękowe', lambda: ' | '.join(' '.join(l.split()) for l in read('/proc/asound/cards').splitlines())),
        item('avahi-daemon', avahi)])


def places():
    return [d for d in ('/media/hdd', '/media/usb') if os.path.ismount(d) and os.access(d, os.W_OK)] + ['/tmp']


def save():
    """Składa wszystkie sesje w jeden plik do wysłania. Zwraca jego ścieżkę."""
    parts = []
    for n in range(SESSIONS - 1, -1, -1):
        path = '%s.%d' % (PATH, n) if n else PATH
        if os.path.exists(path):
            with open(path, 'rb') as f:
                parts.append(f.read())
    for place in places():
        target = '%s/aire2-log-%s.txt' % (place, time.strftime('%Y%m%d-%H%M%S'))
        try:
            with open(target, 'wb') as f:
                f.write(b'\n'.join(parts))
            return target
        except (IOError, OSError):
            continue
    return None
