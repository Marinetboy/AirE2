# -*- coding: utf-8 -*-
"""Rzeczy zależne od dekodera: architektura, pakiety, karta dźwiękowa."""
import os
import signal
import struct

DIR = os.path.dirname(os.path.abspath(__file__))
PIDFILE = '/tmp/aire2.pid'
MACHINES = {40: 'arm', 183: 'aarch64', 8: 'mipsel'}


def arch():
    # architektura programów w systemie, nie jądra (bywa 64-bit z 32-bit userlandem)
    with open('/bin/sh', 'rb') as f:
        header = f.read(20)
    if header[5:6] != b'\x01':
        return None
    return MACHINES.get(struct.unpack('<H', header[18:20])[0])


def bindir():
    return os.path.join(DIR, 'bin', arch() or 'unsupported')


def missing_packages():
    needed = []
    if not os.path.exists('/usr/sbin/avahi-daemon'):
        needed.append('avahi-daemon')
    if not os.path.exists('/usr/bin/avahi-publish-service'):
        needed.append('avahi-utils')
    libdirs = ('/lib', '/usr/lib', '/lib64', '/usr/lib64')
    if not any(os.path.exists(d + '/libasound.so.2') for d in libdirs):
        needed.append('libasound2')
    return needed


def audio_cards():
    cards = []
    try:
        with open('/proc/asound/cards') as f:
            for line in f:
                if '[' in line:
                    cards.append('sysdefault:CARD=' + line.split('[')[1].split(']')[0].strip())
    except IOError:
        pass
    return cards + ['default']


def stop_stale_receiver():
    """Ubija odbiornik, który został po awarii interfejsu."""
    try:
        with open(PIDFILE) as f:
            pid = int(f.read())
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            if b'shairport' in f.read():
                os.kill(pid, signal.SIGTERM)
    except (IOError, OSError, ValueError):
        pass
