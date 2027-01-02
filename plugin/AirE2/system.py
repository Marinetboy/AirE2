# -*- coding: utf-8 -*-
"""Rzeczy zależne od dekodera: architektura, pakiety, karta dźwiękowa, procesy."""
import os
import shutil
import signal
import stat
import struct
import time

DIR = os.path.dirname(os.path.abspath(__file__))
RUN = '/tmp/aire2'
PIDFILE = RUN + '/pid'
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


def make_executable():
    # kopia z zipa albo z aplikacji GitHub gubi prawo uruchamiania
    for name in ('shairport-sync', 'render'):
        path = os.path.join(bindir(), name)
        if not os.access(path, os.X_OK):
            os.chmod(path, 0o755)


def prepare_run_dir():
    """Katalog dostępny tylko dla nas, żeby nikt nie podstawił w /tmp swoich plików."""
    try:
        st = os.lstat(RUN)
    except OSError:
        st = None
    if st is not None:
        if not stat.S_ISDIR(st.st_mode):
            os.remove(RUN)
            st = None
        elif st.st_uid != os.geteuid():
            shutil.rmtree(RUN)
            st = None
    if st is None:
        os.mkdir(RUN, 0o700)
    os.chmod(RUN, 0o700)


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


def find_process(name):
    """Czy działa program o tej nazwie."""
    for pid in os.listdir('/proc'):
        if pid.isdigit():
            try:
                with open('/proc/%s/comm' % pid) as f:
                    if f.read().strip() == name[:15]:
                        return True
            except (IOError, OSError):
                pass
    return False


def clean_run_dir():
    """Po zamknięciu wtyczki w /tmp zostaje tylko log."""
    try:
        names = os.listdir(RUN)
    except OSError:
        return
    for name in names:
        if not name.startswith('aire2.log'):
            try:
                os.remove(os.path.join(RUN, name))
            except OSError:
                pass


def _is_receiver(pid):
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            return f.read().split(b'\0')[0].endswith(b'/AirE2/bin/%s/shairport-sync' % (arch() or '').encode('ascii'))
    except (IOError, OSError):
        return False


def signal_group(pid, sig):
    # odbiornik ma własną grupę procesów, a w niej także avahi-publish-service
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, sig)
        else:
            os.kill(pid, sig)
    except OSError:
        pass


def stop_stale_receiver():
    """Ubija odbiornik, który został po awarii interfejsu, i czeka, aż zwolni port."""
    try:
        with open(PIDFILE) as f:
            pid = int(f.read())
    except (IOError, OSError, ValueError):
        return
    if not _is_receiver(pid):
        return
    signal_group(pid, signal.SIGTERM)
    for _ in range(30):
        if not _is_receiver(pid):
            return
        time.sleep(0.1)
    signal_group(pid, signal.SIGKILL)
    time.sleep(0.2)
