# -*- coding: utf-8 -*-
"""Pilot: pauza i zmiana utworu na telefonie przez DACP, czyli sterowanie z klasycznego AirPlay."""
import re
import socket
import subprocess

from . import log
from .update import UpdateError

COMMANDS = {'playpause': 'playpause', 'next': 'nextitem', 'prev': 'previtem'}


def find_addresses(dacp_id, listing):
    """Szuka telefonu w wyniku avahi-browse -rpt. Zwraca [(adres, port)], najpierw IPv4."""
    found = []
    for line in listing.splitlines():
        part = line.split(';')
        if len(part) < 9 or part[0] != '=' or not part[8].isdigit():
            continue
        m = re.match(r'iTunes_Ctrl_([0-9A-Fa-f]+)$', part[3])
        if not m or int(m.group(1), 16) != int(dacp_id, 16):
            continue
        host = part[7]
        if host.lower().startswith('fe80:'):    # taki adres działa tylko z nazwą interfejsu
            host += '%' + part[1]
        item = (':' in host, host, int(part[8]))
        if item not in found:
            found.append(item)
    return [item[1:] for item in sorted(found)]


def browse():
    p = subprocess.Popen(['avahi-browse', '-rpt', '_dacp._tcp'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.communicate()[0].decode('utf-8', 'replace')


def request(host, port, command, token):
    s = socket.create_connection((host, port), 3)
    try:
        s.settimeout(3)
        name = host.split('%')[0]
        s.sendall(('GET /ctrl-int/1/%s HTTP/1.1\r\nHost: %s:%d\r\nActive-Remote: %s\r\n\r\n'
                   % (COMMANDS[command], '[%s]' % name if ':' in name else name, port, token)).encode('ascii'))
        return s.recv(256).decode('latin-1')
    finally:
        s.close()


def send(command, phone):
    """phone: daid (DACP-ID) i acre (Active-Remote) z metadanych odbiornika."""
    dacp_id, token = phone.get('daid', ''), phone.get('acre', '')
    if not (re.match(r'[0-9A-Fa-f]{1,16}$', dacp_id) and re.match(r'[0-9]{1,20}$', token)):
        raise UpdateError('telefon nie podał danych do sterowania')
    addresses = phone.get('addresses') or find_addresses(dacp_id, browse())
    if not addresses:
        raise UpdateError('telefon nie udostępnia sterowania')
    errors = []
    for host, port in addresses:
        try:
            answer = request(host, port, command, token)
        except (socket.error, socket.timeout) as e:
            errors.append('%s: %s' % (host, e))
            continue
        m = re.match(r'HTTP/1\.[01] (\d+)', answer)
        if m and m.group(1).startswith('2'):
            phone['addresses'] = [(host, port)]
            return m.group(1)
        raise UpdateError('telefon odmówił (%s)' % (m.group(1) if m else 'zła odpowiedź'))
    phone['addresses'] = None
    log.write('Pilot: ' + '; '.join(errors))
    raise UpdateError('brak połączenia z telefonem')
