# -*- coding: utf-8 -*-
# Parser metadanych Shairport Sync
import base64, re, binascii

ITEM = re.compile(br'<item><type>([0-9a-f]{8})</type><code>([0-9a-f]{8})</code><length>\d+</length>\s*(?:<data encoding="base64">\s*([^<]*)</data>)?</item>')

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
    return out, buf[end:]
