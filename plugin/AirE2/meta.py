# -*- coding: utf-8 -*-
# Parser metadanych Shairport Sync
import base64, re, binascii

MAX_COVER = 5 * 1024 * 1024
# nieskończony element dłuższy niż największa okładka w base64 jest wyrzucany
MAX_BUFFER = MAX_COVER * 3 // 2
ITEM = re.compile(br'<item><type>([0-9a-f]{8})</type><code>([0-9a-f]{8})</code><length>\d+</length>\s*(?:<data encoding="base64">\s*([^<]*)</data>)?</item>')

# w danych obrazu po FF jest zawsze 00 albo D0-D7, każdy inny znacznik kończy skan
MARKER = re.compile(br'\xff[^\x00\xd0-\xd7\xff]', re.S)

def trim_jpeg(data):
    """Ucina śmieci za końcem JPEG: iPhone dopełnia okładkę do równego rozmiaru.
    Zwraca (obraz, czy jest cały)."""
    if not data.startswith(b'\xff\xd8'):
        return data, True
    at = 2
    while at + 4 <= len(data):
        if data[at:at + 1] != b'\xff':
            break
        mark = bytearray(data[at + 1:at + 2])[0]
        if mark == 0xff:            # bajty wypełniające
            at += 1
            continue
        if mark == 0xd9:
            return data[:at + 2], True
        size = bytearray(data[at + 2:at + 4])
        at += 2 + size[0] * 256 + size[1]
        if mark == 0xda:            # po nagłówku skanu idą dane obrazu
            m = MARKER.search(data, at)
            if not m:
                break
            at = m.start()
    if data[at:at + 2] == b'\xff\xd9':
        return data[:at + 2], True
    return data, False

def parse(buf):
    out, end = [], 0
    for m in ITEM.finditer(buf):
        code = binascii.unhexlify(m.group(2)).decode('ascii', 'replace')
        try:
            data = base64.b64decode(m.group(3) or b'')
        except Exception:
            data = b''
        out.append((code, data))
        end = m.end()
    rest = buf[end:]
    return out, rest if len(rest) <= MAX_BUFFER else b''
