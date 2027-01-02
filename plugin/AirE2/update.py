# -*- coding: utf-8 -*-
"""Sprawdzanie i pobieranie nowej wersji z wydań (Releases) na GitHubie."""
import hashlib
import json
import os
import re
import ssl
import threading

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
except ImportError:  # Python 2
    from urllib2 import Request, urlopen, HTTPError

from . import system
from .version import VERSION

REPO = 'Marinetboy/AirE2'
API = 'https://api.github.com/repos/%s/releases/latest' % REPO
ASSET = 'enigma2-plugin-extensions-aire2.ipk'
DOWNLOADS = 'https://github.com/%s/releases/download/' % REPO
PACKAGE = system.RUN + '/update.ipk'
MAX_PACKAGE = 60 * 1024 * 1024
CA_FILE = '/etc/ssl/certs/ca-certificates.crt'


class UpdateError(Exception):
    pass


class Job(threading.Thread):
    """Praca w tle. Ekran co chwilę sprawdza `done`, więc się nie przycina."""
    def __init__(self, kind, func, *args):
        threading.Thread.__init__(self)
        self.daemon = True
        self.kind, self.func, self.args = kind, func, args
        self.result = self.error = None
        self.done = False
        self.start()

    def run(self):
        try:
            self.result = self.func(*self.args)
        except UpdateError as e:
            self.error = str(e)
        except ssl.SSLError:
            self.error = 'błąd certyfikatu, sprawdź datę i pakiet ca-certificates'
        except Exception as e:
            if 'CERTIFICATE_VERIFY_FAILED' in str(e):
                self.error = 'błąd certyfikatu, sprawdź datę i pakiet ca-certificates'
            else:
                self.error = 'brak połączenia z GitHubem (%s)' % e.__class__.__name__
        self.done = True


def parse_version(text):
    m = re.match(r'[vV]?(\d+(?:\.\d+){0,3})$', text.strip())
    if not m:
        return None
    parts = [int(x) for x in m.group(1).split('.')]
    return tuple(parts + [0] * (4 - len(parts)))


def is_newer(candidate, current=VERSION):
    new, old = parse_version(candidate), parse_version(current)
    return bool(new and old and new > old)


def installed_version():
    """Wersja z dysku, bo po aktualizacji w pamięci zostaje stary moduł."""
    try:
        with open(os.path.join(system.DIR, 'version.py')) as f:
            m = re.search(r"^VERSION = '([^']+)'", f.read(), re.M)
        return m.group(1) if m else None
    except (IOError, OSError):
        return None


def _open(url):
    context = ssl.create_default_context()
    if os.path.exists(CA_FILE):
        context.load_verify_locations(CA_FILE)
    response = urlopen(Request(url, headers={'User-Agent': 'AirE2/' + VERSION}), timeout=20, context=context)
    if not response.geturl().startswith('https://'):
        raise UpdateError('przekierowanie na nieszyfrowany adres')
    return response


def check():
    """Zwraca opis nowszego wydania albo None."""
    try:
        release = json.loads(_open(API).read(1024 * 1024).decode('utf-8'))
    except HTTPError as e:
        if e.code == 404:
            raise UpdateError('brak wydań na GitHubie')
        if e.code in (403, 429):
            raise UpdateError('GitHub chwilowo odmawia, spróbuj za godzinę')
        raise UpdateError('GitHub odpowiedział błędem %d' % e.code)
    except ValueError:
        raise UpdateError('nieczytelna odpowiedź GitHuba')
    return pick(release)


def pick(release):
    tag = str(release.get('tag_name') or '')
    if parse_version(tag) is None:
        raise UpdateError('wydanie ma nieznany numer wersji')
    if not is_newer(tag):
        return None
    for asset in release.get('assets') or []:
        if asset.get('name') != ASSET:
            continue
        url = str(asset.get('browser_download_url') or '')
        digest = re.match(r'sha256:([0-9a-f]{64})$', str(asset.get('digest') or ''))
        if not url.startswith(DOWNLOADS):
            raise UpdateError('paczka ma nieoczekiwany adres')
        if not digest:
            raise UpdateError('GitHub nie podał sumy kontrolnej paczki')
        return {'version': tag.lstrip('vV'), 'url': url, 'sha256': digest.group(1)}
    raise UpdateError('w wydaniu %s nie ma pliku %s' % (tag, ASSET))


def download(info):
    """Pobiera paczkę i oddaje jej ścieżkę tylko wtedy, gdy zgadza się suma SHA-256."""
    remove_package()
    response = _open(info['url'])
    digest, size, part = hashlib.sha256(), 0, PACKAGE + '.part'
    try:
        with open(part, 'wb') as f:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_PACKAGE:
                    raise UpdateError('paczka jest za duża')
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != info['sha256']:
            raise UpdateError('suma kontrolna się nie zgadza, nic nie zainstalowano')
        os.rename(part, PACKAGE)
    except (IOError, OSError) as e:
        remove_package()
        raise UpdateError('pobieranie przerwane (%s)' % e.__class__.__name__)
    except UpdateError:
        remove_package()
        raise
    return PACKAGE


def remove_package():
    for path in (PACKAGE, PACKAGE + '.part'):
        try:
            os.remove(path)
        except OSError:
            pass
