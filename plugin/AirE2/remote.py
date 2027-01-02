# -*- coding: utf-8 -*-
"""Pilot: pauza i zmiana utworu na telefonie przez DACP, czyli sterowanie z klasycznego AirPlay."""
import re
import socket
import subprocess

from .update import UpdateError

COMMANDS = {'playpause': 'playpause', 'next': 'nextitem', 'prev': 'previtem'}


def find_port(dacp_id, listing):
    """Szuka portu telefonu w wyniku avahi-browse -rpt."""
    for line in listing.splitlines():
        part = line.split(';')
        if len(part) < 9 or part[0] != '=':
            continue
        m = re.match(r'iTunes_Ctrl_([0-9A-Fa-f]+)$', part[3])
        if m and int(m.group(1), 16) == int(dacp_id, 16) and part[8].isdigit():
            return int(part[8])
    return None


def browse():
    p = subprocess.Popen(['avahi-browse', '-rpt', '_dacp._tcp'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.communicate()[0].decode('utf-8', 'replace')


def send(command, phone):
    """phone: adres, daid (DACP-ID) i acre (Active-Remote) z metadanych odbiornika."""
    host, dacp_id, token = phone.get('clip', ''), phone.get('daid', ''), phone.get('acre', '')
    if not (host and re.match(r'[0-9A-Fa-f]{1,16}$', dacp_id) and re.match(r'[0-9]{1,20}$', token)):
        raise UpdateError('telefon nie podał danych do sterowania')
    port = phone.get('port') or find_port(dacp_id, browse())
    if not port:
        raise UpdateError('telefon nie udostępnia sterowania')
    try:
        s = socket.create_connection((host, port), 4)
        try:
            s.settimeout(4)
            s.sendall(('GET /ctrl-int/1/%s HTTP/1.1\r\nHost: %s:%d\r\nActive-Remote: %s\r\n\r\n'
                       % (COMMANDS[command], host, port, token)).encode('ascii'))
            answer = s.recv(256).decode('latin-1')
        finally:
            s.close()
    except (socket.error, socket.timeout) as e:
        phone['port'] = None
        raise UpdateError('brak odpowiedzi telefonu (%s)' % e.__class__.__name__)
    m = re.match(r'HTTP/1\.[01] (\d+)', answer)
    if not m or not m.group(1).startswith('2'):
        raise UpdateError('telefon odmówił (%s)' % (m.group(1) if m else 'zła odpowiedź'))
    phone['port'] = port
    return m.group(1)
