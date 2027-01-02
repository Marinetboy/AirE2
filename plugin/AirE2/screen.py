# -*- coding: utf-8 -*-
import fcntl
import os
import subprocess
import time

from enigma import eTimer, ePicLoad, ePoint, getDesktop, addFont
from Screens.Screen import Screen
from Screens.ChoiceBox import ChoiceBox
from Screens.Console import Console
from Screens.MessageBox import MessageBox
from Screens.Standby import TryQuitMainloop
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Tools.LoadPixmap import LoadPixmap
from keymapparser import readKeymap

from . import log, remote, restart, settings, system, update
from .lava import PERIODS, Lava
from .live import Progress
from .meta import MAX_COVER, parse, trim_jpeg
from .version import VERSION

DIR = system.DIR
PIPE = system.RUN + '/pipe'
COVER = system.RUN + '/cover'
OUT = system.RUN + '/cover.png'
LOG = log.PATH
RECEIVER_CONF = system.RUN + '/receiver.conf'
BG = '#06070c'
MAX_READ = 2 * 1024 * 1024  # najwyżej tyle metadanych w jednym kroku
RENDER_TIMEOUT = 15
DECODE_TIMEOUT = 5
COVER_TRIES = 5
SLIDE_MS = 40               # 25 ruchów suwaka na sekundę
PHASES = 8                  # kropka ma obrazki przesunięte o 1/8 piksela
RESTORE_LIMIT = 30 * 60     # po takiej przerwie nie przywracamy poprzedniego utworu
MAX_RESTARTS = 3

# EXIT i RETURN zamykają wtyczkę
readKeymap(DIR + '/keymap.xml')
addFont(DIR + '/fonts/Inter-SemiBold.ttf', 'APBold', 100, 0)
addFont(DIR + '/fonts/Inter-Medium.ttf', 'APText', 100, 0)

def sx(v):
    return int(v * getDesktop(0).size().width() / 1280.0)

def sy(v):
    return int(v * getDesktop(0).size().height() / 720.0)

def s(v):
    # czcionki i kwadratowa okładka: mniejsza skala, żeby nic nie wystawało
    return min(sx(v), sy(v))

def dot_size():
    return max([d for d in (20, 30, 40, 60) if d <= s(20)] or [20])

def clock(sec):
    return '%d:%02d' % divmod(int(max(sec, 0)), 60)

def cover_box():
    # bok okładki, odstęp od góry i promień rogów (taki sam liczy build/lava.h)
    side = s(340)
    return side, max((sy(490) - side) * 70 // 150, 0), max(side * 3 // 100, 1)

def picture_kind(data):
    for start, name in ((b'\xff\xd8', 'JPEG'), (b'\x89PNG', 'PNG'), (b'GIF8', 'GIF'), (b'RIFF', 'WebP')):
        if data.startswith(start):
            return name
    return 'HEIC' if data[4:8] == b'ftyp' else 'nieznany format %r' % data[:8]

def show(text, limit=200):
    # unicode -> str (Python 2 i 3), długie napisy z wielokropkiem
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + u'\u2026'
    return text.encode('utf-8') if str is bytes else text

def skin():
    def pos(x, y, w, h):
        return 'position="%d,%d" size="%d,%d"' % (sx(x), sy(y), sx(w), sy(h))
    def text(name, x, y, w, h, font, size, color='#ffffff', align='center'):
        # nieprzezroczyste tło, inaczej napisy migają przy odświeżaniu
        return ('<widget name="%s" %s font="%s;%d" foregroundColor="%s" backgroundColor="%s" '
                'halign="%s" valign="center" noWrap="1" zPosition="2" />'
                % (name, pos(x, y, w, h), font, s(size), color, BG, align))
    def box(name, x, y, w, h, z):
        return '<widget name="%s" position="%d,%d" size="%d,%d" alphatest="off" zPosition="%d" />' % (name, x, y, w, h, z)
    dot = dot_size()
    side, top, radius = cover_box()
    left = sx(240) + (sx(800) - side) // 2
    return ('<screen position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="%s">' % (sx(1280), sy(720), BG)
        + '<widget name="cover" %s alphatest="off" zPosition="0" />' % pos(240, 0, 800, 490)
        # lawa: ruchome tło, a na nim okładka w trzech częściach, bo rogi rysuje tło
        + box('ambient', sx(240), 0, sx(800), sy(490), 0)
        + box('covermid', left + radius, top, side - 2 * radius, side, 1)
        + box('coverleft', left, top + radius, radius, side - 2 * radius, 1)
        + box('coverright', left + side - radius, top + radius, radius, side - 2 * radius, 1)
        + text('title', 60, 494, 1160, 54, 'APBold', 38)
        + text('artist', 60, 550, 1160, 40, 'APText', 25, '#c4c7d4')
        + '<widget name="line" %s backgroundColor="#a9adc0" zPosition="1" />' % pos(60, 614, 1160, 6)
        + '<widget name="dot" position="%d,%d" size="%d,%d" pixmap="%s/img/dot%d-0.png" alphatest="off" zPosition="3" />'
          % (sx(60), sy(617) - dot // 2, dot + 1, dot, DIR, dot)
        + '<widget name="liveleft" %s backgroundColor="#a9adc0" zPosition="1" />' % pos(60, 614, 490, 6)
        + text('live', 550, 600, 180, 34, 'APBold', 20, '#c4c7d4')
        + '<widget name="liveright" %s backgroundColor="#a9adc0" zPosition="1" />' % pos(730, 614, 490, 6)
        + text('elapsed', 60, 636, 160, 34, 'APText', 22, align='left')
        + text('left', 1060, 636, 160, 34, 'APText', 22, align='right')
        + text('status', 240, 678, 800, 30, 'APText', 18, '#9094a0')
        + '</screen>')

PARTS = ('mid', 'left', 'right')
LAVA_WIDGETS = ('ambient',) + tuple('cover' + n for n in PARTS)
AMBIENT_NAMES = {'lava': 'lawa', 'static': 'zwykły', 'off': 'wyłączony'}

class AirE2Screen(Screen):
    def __init__(self, session):
        self.skin = skin()
        Screen.__init__(self, session)
        for n in ('title', 'artist', 'line', 'elapsed', 'left', 'status', 'liveleft', 'live', 'liveright'):
            self[n] = Label('')
        for n in ('cover', 'dot') + LAVA_WIDGETS:
            self[n] = Pixmap()
        self.renderProc = None
        self['actions'] = ActionMap(['AirE2Actions', 'MenuActions'],
            {'close': self.close, 'menu': self.menu,
             'playpause': lambda: self.remote('playpause'),
             'next': lambda: self.remote('next'), 'prev': lambda: self.remote('prev')}, -1)
        self.conf = settings.load_conf()
        self.proc = self.fd = None
        self.job = self.remoteJob = None
        self.phone = {}
        self.last = None
        self.statusUntil = None
        self.lava = None
        self.lavaBroken = False
        self.parts = None       # (numer okładki, części) czekające na klatkę w nowych kolorach
        self.updating = False
        self.restarts = []
        self.buf = b''
        self.pending = {}
        self.track = None
        self.decoding = False
        self.loader = None
        self.newLoader()
        self.dots = [LoadPixmap('%s/img/dot%d-%d.png' % (DIR, dot_size(), n)) for n in range(PHASES)]
        self.old = session.nav.getCurrentlyPlayingServiceReference()
        self.timer = eTimer()
        self.timer.callback.append(self.tick)
        self.slider = eTimer()
        self.slider.callback.append(self.slide)
        self.lavaTimer = eTimer()
        self.lavaTimer.callback.append(self.flow)
        self.onLayoutFinish.append(self.start)
        self.onClose.append(self.stop)

    def start(self):
        self.session.nav.stopService()
        self['live'].setText('NA ŻYWO')
        self.clear()
        try:
            system.stop_stale_receiver()
            system.prepare_run_dir()
            log.secrets[:] = [self.conf['password']] if self.conf['password'] else []
            log.start()
            log.write('Ustawienia: ' + ', '.join('%s=%s' % (k, show(u'%s' % self.conf[k])) for k in sorted(self.conf) if k != 'password')
                      + ', hasło ' + ('ustawione' if self.conf['password'] else 'brak'))
            system.make_executable()
            if os.path.exists(PIPE):
                os.remove(PIPE)
            os.mkfifo(PIPE, 0o600)
            self.fd = os.open(PIPE, os.O_RDONLY | os.O_NONBLOCK)
        except Exception as e:
            self.fail(e)
        else:
            self.startAvahi()
            self.startReceiver()
            if self.conf['updates']:
                self.job = update.Job('auto', update.check)
        self.timer.start(250)

    def newLoader(self):
        if self.loader is not None:
            self.loader.PictureData.get().remove(self.coverReady)
        self.loader = ePicLoad()
        self.loader.PictureData.get().append(self.coverReady)
        self.loader.setPara((sx(800), sy(490), 1, 1, False, 1, '#00' + BG[1:]))
        self.decoding = False

    def fail(self, e):
        log.error()
        self['status'].setText('Błąd: %s' % e)

    def startAvahi(self):
        try:
            subprocess.call(['/etc/init.d/avahi-daemon', 'start'])
        except OSError:
            pass  # w części obrazów avahi startuje inaczej i już działa

    def startReceiver(self):
        try:
            device = self.conf['device'] or system.audio_cards()[0]
            settings.write_private(RECEIVER_CONF, settings.receiver_config(self.conf, device, PIPE))
            env = dict(os.environ, LD_LIBRARY_PATH=system.bindir())
            # osobna grupa procesów, żeby zamknąć też avahi-publish-service
            self.proc = subprocess.Popen([system.bindir() + '/shairport-sync', '-c', RECEIVER_CONF],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
            out = self.proc.stdout.fileno()
            fcntl.fcntl(out, fcntl.F_SETFL, fcntl.fcntl(out, fcntl.F_GETFL) | os.O_NONBLOCK)
            self.output = b''
            settings.write_private(system.PIDFILE, str(self.proc.pid).encode('ascii'))
            log.write('Odbiornik uruchomiony (pid %d), wyjście dźwięku: %s' % (self.proc.pid, show(u'%s' % device)))
        except Exception as e:
            self.fail(e)
            self.stopReceiver()

    def stopReceiver(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                system.signal_group(self.proc.pid, system.signal.SIGTERM)
                for _ in range(30):
                    if self.proc.poll() is not None:
                        break
                    time.sleep(0.1)
            # także po awarii: w grupie mógł zostać avahi-publish-service
            self.killGroup()
            self.proc.wait()
            self.readOutput(True)
            self.proc.stdout.close()
            log.write('Odbiornik zatrzymany (kod %s)' % self.proc.returncode)
        self.proc = None

    def killGroup(self):
        try:
            os.killpg(self.proc.pid, system.signal.SIGKILL)
        except OSError:
            pass

    def readOutput(self, last=False):
        # komunikaty odbiornika trafiają do wspólnego logu
        try:
            chunk = os.read(self.proc.stdout.fileno(), 65536)
        except OSError:
            chunk = b''
        lines = (self.output + chunk).split(b'\n')
        self.output = b'' if last else lines.pop()[-4096:]
        text = '\n'.join('odbiornik: ' + ' '.join(log.to_str(line).split()) for line in lines if line.strip())
        if text:
            log.write(text)

    def watchReceiver(self):
        if self.proc is None:
            return
        self.readOutput()
        if self.proc.poll() is None:
            return
        code = self.proc.poll()
        self.stopReceiver()
        now = time.time()
        self.restarts = [t for t in self.restarts if now - t < 60]
        if len(self.restarts) < MAX_RESTARTS:
            self.restarts.append(now)
            log.write('Odbiornik sam się zakończył (kod %s), uruchamiam ponownie (%d z %d)' % (code, len(self.restarts), MAX_RESTARTS))
            self.buf = b''
            self.clear()
            self.startReceiver()
        else:
            self['status'].setText('Odbiornik się zatrzymał (kod %s), szczegóły w %s' % (code, LOG))

    def clear(self):
        self.info = {'minm': u'', 'asar': u'', 'asal': u''}
        self.pending = {}
        self.track = None
        self.stopRender()
        self.coverData = self.shownData = None
        self.coverTries = 0
        self.coverRetry = None
        self.again = False
        self.play = Progress()
        self.dotAt = None       # (piksel, przesunięcie), gdzie stoi kropka
        self.dotPos = None      # dokładna pozycja, płynnie doganiana
        self.clearAt = self.restoreAt = None
        self['cover'].hide()
        self.stopLava()
        self.showBar(None)
        self['status'].setText('')
        self.showText()

    def showBar(self, kind):
        # kind: 'slider', 'live' albo None
        self.bar = kind
        for names, on in ((('line', 'dot'), kind == 'slider'), (('liveleft', 'live', 'liveright'), kind == 'live')):
            for n in names:
                if on:
                    self[n].show()
                else:
                    self[n].hide()
        if kind == 'slider':
            self.slider.start(SLIDE_MS)
        else:
            self.slider.stop()
            self.dotAt = self.dotPos = None
            for n in ('elapsed', 'left'):
                self.setIfNew(n, '')

    def showText(self):
        playing = self.info['minm']
        # gdy nic nie gra, widać tylko nazwę odbiornika
        parts = [self.info['asar'], self.info['asal']]
        self.setIfNew('title', show(playing or self.conf['name'], 52))
        self.setIfNew('artist', show(u' \u2014 '.join(p for p in parts if p), 82))

    def setIfNew(self, name, value):
        # zapis tylko przy zmianie, żeby ekran nie migał
        if self[name].getText() != value:
            self[name].setText(value)

    def tick(self):
        # pytania dopiero wtedy, gdy nad ekranem nie ma otwartego menu
        if self.job is not None and self.job.done and getattr(self, 'execing', True):
            job, self.job = self.job, None
            self.jobDone(job)
        if self.updating:
            return
        self.watchReceiver()
        got = 0
        while self.fd is not None and got < MAX_READ:
            try:
                chunk = os.read(self.fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            got += len(chunk)
            self.buf += chunk
        items, self.buf = parse(self.buf)
        for code, data in items:
            self.handle(code, data)
        if self.clearAt and time.time() > self.clearAt:
            if self.info['minm']:
                self.last = (self.info, self.coverData, time.time())
            self.clear()
        if self.restoreAt and time.time() > self.restoreAt:
            self.restoreLast()
        if self.statusUntil and time.time() > self.statusUntil:
            self.statusUntil = None
            self['status'].setText('')
        if self.remoteJob is not None and self.remoteJob.done:
            self.remoteDone()
        self.watchCover()
        self.updateBar()

    def updateBar(self):
        was = self.play.live
        self.play.check()
        if self.play.live and not was:
            log.write('Na żywo: ' + self.play.reason)
        kind = None
        if self.play.live and self.info['minm']:
            kind = 'live'
        elif self.play.total and not self.play.live:
            kind = 'slider'
        if kind != self.bar:
            self.showBar(kind)
        if kind == 'slider':
            sec = int(min(self.play.now(), self.play.total))
            self.setIfNew('elapsed', clock(sec))
            self.setIfNew('left', '-' + clock(int(self.play.total) - sec))

    def slide(self):
        if self.bar != 'slider' or not self.play.total:
            return
        dot = dot_size()
        target = sx(60) + (sx(1160) - dot) * min(self.play.now() / self.play.total, 1.0)
        # po przewinięciu kropka dojeżdża, zamiast skakać
        self.dotPos = target if self.dotPos is None else self.dotPos + (target - self.dotPos) * 0.25
        step = int(round(self.dotPos * PHASES))
        at = divmod(step, PHASES)
        if at == self.dotAt:
            return
        if self.dotAt is None or at[1] != self.dotAt[1]:
            self['dot'].instance.setPixmap(self.dots[at[1]])
        if self.dotAt is None or at[0] != self.dotAt[0]:
            self['dot'].instance.move(ePoint(at[0], sy(617) - dot // 2))
        self.dotAt = at

    def handle(self, code, data):
        if self.conf['debug'] and code not in ('phb0', 'phbt'):
            log.write('metadane %s: %s' % (code, '%d bajtów' % len(data) if code == 'PICT' else repr(data[:80])))
        if code in ('pend', 'disc'):
            # chwila zwłoki, bo przy zmianie utworu strumień może ruszyć od nowa
            self.clearAt = time.time() + 4
            self.play.pause()
            log.write('Koniec odtwarzania' if code == 'pend' else 'Telefon rozłączony')
            return
        if code in ('pbeg', 'prsm', 'minm', 'PICT', 'prgr'):
            self.clearAt = None
        if code == 'pbeg':
            log.write('Początek odtwarzania')
            if self.last and not self.info['minm']:
                self.restoreAt = time.time() + 3
        if code == 'mdst':
            self.pending = {}
        elif code in self.info or code in ('astm', 'caps'):
            self.pending[code] = data
        elif code == 'mden':
            self.newText()
        elif code == 'PICT':
            self.newCover(data)
        elif code == 'prgr':
            try:
                start, cur, end = [int(x) for x in data.decode('ascii').split('/')]
            except ValueError:
                log.write('Nieczytelny postęp: %r' % data[:80])
                return
            live = self.play.live
            self.play.progress(start, cur, end)
            log.write('Postęp: %s z %s%s' % (clock(self.play.pos), clock(self.play.total),
                                             ', na żywo: ' + self.play.reason if self.play.live else
                                             ', koniec treści na żywo' if live else ''))
        elif code in ('pfls', 'paus'):
            self.play.pause()
        elif code in ('pbeg', 'prsm', 'pres'):
            self.play.play()
        elif code == 'clip':
            address = show(data.decode('ascii', 'replace'))
            if address != self.phone.get('clip'):
                log.write('Połączenie z ' + address)
            self.phone = dict(self.phone, clip=address, addresses=None)
        elif code in ('daid', 'acre'):
            self.phone[code] = data.decode('ascii', 'replace').strip()
        elif code in ('snua', 'sdsc', 'odsc', 'stal'):
            names = {'snua': 'Nadawca', 'sdsc': 'Format wejścia', 'odsc': 'Format wyjścia', 'stal': 'Zacięta transmisja metadanych'}
            log.write('%s: %s' % (names[code], show(data.decode('utf-8', 'replace'))))

    def newText(self):
        new, self.pending = self.pending, {}
        length = new.pop('astm', None)
        state = new.pop('caps', b'')
        new = dict((k, u' '.join(v.decode('utf-8', 'replace').split())) for k, v in new.items())
        if 'minm' in new:
            # pełny opis utworu: czego w nim nie ma, tego nie zostawiamy po poprzednim
            self.info = dict((k, new.get(k, u'')) for k in self.info)
        else:
            self.info.update(new)
        self.showText()
        track = tuple(self.info[k] for k in ('minm', 'asar', 'asal'))
        if track != self.track:
            self.track = track
            log.write('Utwór: %s' % show(u' | '.join(track)))
            was = self.play.live
            self.play.track(length)
            if self.play.live and not was:
                log.write('Na żywo: ' + self.play.reason)
        if state in (b'\x01', b'\x02'):
            self.play.state(state == b'\x01')

    def newCover(self, data):
        # okładka zostaje na ekranie, dopóki nie przyjdzie następna: pusta ramka wygląda gorzej
        if not data:
            log.write('Okładka: telefon przysłał pustą, zostaje poprzednia')
            return
        if len(data) > MAX_COVER:
            log.write('Okładka: za duża (%d KB), zostaje poprzednia' % (len(data) // 1024))
            return
        picture, whole = trim_jpeg(data)
        if picture == self.coverData:
            log.write('Okładka: ta sama co poprzednio')
            return
        log.write('Okładka: %s, %d KB%s' % (picture_kind(picture), len(picture) // 1024 + 1, '' if whole else ', plik jest ucięty'))
        self.coverData = picture
        self.coverTries = 0
        self.drawCover()

    def watchCover(self):
        now = time.time()
        if self.renderProc is not None:
            if self.renderProc.poll() is None and now - self.renderStart > RENDER_TIMEOUT:
                log.write('Okładka: rysowanie trwa za długo, przerywam')
                self.renderProc.kill()
                self.renderProc.wait()
            if self.renderProc.poll() is not None:
                self.renderDone()
        elif self.decoding:
            if now - self.decodeStart > DECODE_TIMEOUT:
                self.newLoader()
                self.coverFailed('E2 nie odpowiada przy wczytywaniu')
        elif self.parts is None and self.coverData and self.coverData is not self.shownData and self.coverRetry and now >= self.coverRetry:
            # okładka jest, a nie ma jej na ekranie
            self.drawCover()

    def coverFailed(self, why):
        self.coverRetry = time.time() + 1 if self.coverTries < COVER_TRIES else None
        log.write('Okładka: %s (próba %d z %d)' % (why, self.coverTries, COVER_TRIES))

    def restoreLast(self):
        # wznowienie po pauzie: telefon nie zawsze wysyła opis i okładkę drugi raz
        self.restoreAt = None
        info, cover, when = self.last
        if self.info['minm'] or time.time() - when > RESTORE_LIMIT:
            return
        log.write('Przywracam opis i okładkę sprzed przerwy')
        self.info = info
        self.track = tuple(info[k] for k in ('minm', 'asar', 'asal'))
        self.showText()
        if cover and not self.coverData:
            self.coverData = cover
            self.coverTries = 0
            self.drawCover()

    def drawCover(self):
        if not self.coverData:
            return
        if self.decoding or self.renderProc is not None or self.parts is not None:
            self.again = True
            return
        self.coverTries += 1
        self.coverRetry = None
        self.drawing = self.coverData
        size, top, _ = cover_box()
        self.mode = self.ambient()
        try:
            with open(COVER, 'wb') as f:
                f.write(self.coverData)
            # liczone w tle, żeby ekran się nie przycinał
            self.renderStart = time.time()
            self.renderProc = subprocess.Popen([system.bindir() + '/render', COVER, OUT,
                str(sx(800)), str(sy(490)), str(size), str(top), {'lava': '2', 'static': '1', 'off': '0'}[self.mode]])
        except (IOError, OSError):
            self.renderProc = None
            log.error()
            self.coverFailed('nie udało się uruchomić rysowania')

    def renderDone(self):
        code = self.renderProc.poll()
        self.renderProc = None
        if self.again:
            self.again = False
            self.drawCover()
        elif code != 0:
            self.coverFailed('obrazu nie da się narysować, kod %s' % code)
        elif self.mode == 'lava':
            self.startLavaCover()
        else:
            self.decoding = True
            self.decodeStart = time.time()
            if self.loader.startDecode(OUT) != 0:
                self.decoding = False
                self.coverFailed('E2 nie przyjęło obrazu')

    def stopRender(self):
        if self.renderProc is not None:
            if self.renderProc.poll() is None:
                self.renderProc.kill()
            self.renderProc.wait()
            self.renderProc = None

    def coverReady(self, info=None):
        self.decoding = False
        if not self.coverData:
            return
        if self.again:
            self.again = False
            self.coverTries = 0
            self.drawCover()
            return
        pic = self.loader.getData()
        if pic:
            self['cover'].instance.setPixmap(pic)
            self['cover'].show()
            self.stopLava()
            self.coverShown()
        else:
            self.coverFailed('E2 nie wczytało obrazu')

    def coverShown(self):
        if self.shownData is not self.drawing:
            log.write('Okładka: na ekranie po %.1f s' % (time.time() - self.renderStart))
        self.shownData = self.drawing

    def ambient(self):
        mode = self.conf['ambient']
        return 'static' if mode == 'lava' and self.lavaBroken else mode

    def startLavaCover(self):
        try:
            parts = [LoadPixmap('%s-%s.png' % (OUT, n), cached=False) for n in PARTS]
            if not all(parts):
                raise RuntimeError('E2 nie wczytało okładki')
            if self.lava is None:
                side, top, _ = cover_box()
                self.lava = Lava((sx(800), sy(490)), side, top, system.RUN)
            self.parts = (self.lava.set_cover(OUT + '.colors'), parts)
            self.lava.ask()
            self.lavaTimer.start(PERIODS[self.lava.period])
        except Exception as e:
            self.lavaFailed(e)

    def flow(self):
        # jedna klatka tła; okładka zmienia się razem z pierwszą klatką w jej kolorach
        if self.lava is None:
            return
        if not getattr(self, 'execing', True) and self.parts is None:
            self.lava.reset_pace()
            return      # pod menu tło stoi
        try:
            got = self.lava.poll()
            if got:
                picture, number = got
                self['ambient'].instance.setPixmap(picture)
                if self.parts is not None and number == self.parts[0]:
                    for n, part in zip(PARTS, self.parts[1]):
                        self['cover' + n].instance.setPixmap(part)
                    self.parts = None
                    for n in LAVA_WIDGETS:
                        self[n].show()
                    self['cover'].hide()
                    self.coverShown()
                    if self.again:
                        self.again = False
                        self.coverTries = 0
                        self.drawCover()
            self.lava.ask()
            period = self.lava.period
            text = self.lava.pace()
            if text and (self.lava.period != period or not self.lavaLogged or self.conf['debug']):
                self.lavaLogged = True
                log.write('Lawa: ' + text)
            if self.lava.period != period:
                self.lavaTimer.start(PERIODS[self.lava.period])
        except Exception as e:
            self.lavaFailed(e)

    def lavaFailed(self, e):
        log.write('Lawa: %s. Zostaje zwykły ambilight do zamknięcia wtyczki.' % e)
        self.lavaBroken = True
        # ostatnia klatka zostaje na ekranie, dopóki nie zastąpi jej zwykły ambilight
        self.endLava()
        self.again = False
        self.coverTries = 0
        self.drawCover()

    def endLava(self):
        self.lavaTimer.stop()
        self.parts = None
        if self.lava is not None:
            self.lava.stop()
            self.lava = None

    def stopLava(self):
        self.endLava()
        self.lavaLogged = False
        for n in LAVA_WIDGETS:
            self[n].hide()

    def remote(self, command):
        if self.updating or self.remoteJob is not None:
            return
        self.remoteJob = update.Job(command, remote.send, command, self.phone)

    def remoteDone(self):
        job, self.remoteJob = self.remoteJob, None
        log.write('Pilot: %s, %s' % (job.kind, job.error or 'przyjęte'))
        if job.error:
            self['status'].setText('Pilot: ' + job.error)
            self.statusUntil = time.time() + 4

    def menu(self):
        if self.updating:
            return
        ambient = 'Ambilight: ' + AMBIENT_NAMES[self.conf['ambient']]
        password = 'Hasło: ustawione (zmień)' if self.conf['password'] else 'Hasło: brak (ustaw)'
        auto = 'Szukaj nowej wersji przy starcie: ' + ('tak (wyłącz)' if self.conf['updates'] else 'nie (włącz)')
        self.session.openWithCallback(self.menuDone, ChoiceBox, title='Ustawienia AirE2 ' + VERSION,
            list=[('Zmień nazwę odbiornika', 'name'), (ambient, 'ambient'), ('Wyjście dźwięku', 'audio'),
                  (password, 'password'), ('Sprawdź aktualizację', 'check'), (auto, 'updates'),
                  ('Zapisz log do pliku', 'savelog'),
                  ('Dokładny log: ' + ('tak (wyłącz)' if self.conf['debug'] else 'nie (włącz)'), 'debug')])

    def menuDone(self, choice):
        if not choice:
            return
        if choice[1] == 'ambient':
            self.session.openWithCallback(self.ambientDone, ChoiceBox, title='Ambilight',
                list=[('Lawa: kolory powoli płyną wokół okładki', 'lava'), ('Zwykły: nieruchoma poświata', 'static'),
                      ('Wyłączony', 'off')])
        elif choice[1] == 'audio':
            self.session.openWithCallback(self.audioDone, ChoiceBox, title='Wyjście dźwięku',
                list=[(card, card) for card in system.audio_cards()])
        elif choice[1] == 'password':
            self.session.openWithCallback(self.passwordDone, VirtualKeyBoard,
                title='Hasło (puste wyłącza)', text=show(self.conf['password']))
        elif choice[1] == 'check':
            if self.job is None or self.job.kind != 'download':
                self.job = update.Job('manual', update.check)
                self['status'].setText('Sprawdzanie aktualizacji...')
        elif choice[1] == 'updates':
            self.conf['updates'] = not self.conf['updates']
            self.save()
        elif choice[1] == 'savelog':
            path = log.save()
            self.message('Log zapisany:\n%s\n\nJest w nim nazwa telefonu i tytuły utworów, nie ma hasła.' % path if path else
                         'Nie udało się zapisać logu.', MessageBox.TYPE_INFO if path else MessageBox.TYPE_ERROR)
        elif choice[1] == 'debug':
            self.conf['debug'] = not self.conf['debug']
            self.restart()
        else:
            self.session.openWithCallback(self.nameDone, VirtualKeyBoard,
                title='Nazwa odbiornika', text=show(self.conf['name']))

    def nameDone(self, name):
        if name is None:
            return
        name = settings.clean_name(name)
        if name:
            self.conf['name'] = name
            self.restart()

    def passwordDone(self, password):
        if password is None:
            return
        password = settings.to_text(password).strip()
        if not settings.valid_password(password):
            self.message('Hasło może mieć do %d znaków: litery bez ogonków, cyfry i znaki, bez spacji.'
                         % settings.MAX_PASSWORD, MessageBox.TYPE_ERROR)
            return
        self.conf['password'] = password
        if password:
            log.secrets.append(password)
        self.restart()

    def ambientDone(self, choice):
        if choice:
            self.conf['ambient'] = settings.to_text(choice[1])
            self.lavaBroken = False
            self.save()
            self.coverTries = 0
            self.drawCover()

    def audioDone(self, choice):
        if choice:
            self.conf['device'] = choice[1]
            self.restart()

    def save(self):
        log.write('Zmiana ustawień')
        if not settings.save_conf(self.conf):
            self.message('Nie udało się zapisać ustawień w %s' % settings.CONF, MessageBox.TYPE_ERROR)

    def message(self, text, kind):
        self.session.open(MessageBox, text, kind)

    def restart(self):
        self.save()
        if self.fd is not None and not self.updating:
            self.stopReceiver()
            self.restarts = []
            self.buf = b''
            self.clear()
            self.startReceiver()

    def jobDone(self, job):
        log.write('Aktualizacja (%s): %s' % (job.kind, job.error or (job.result and 'jest nowa wersja' if job.kind != 'download' else 'pobrana') or 'brak nowszej'))
        if job.kind == 'download':
            if job.error:
                self['status'].setText('')
                self.message('Aktualizacja nieudana: ' + job.error, MessageBox.TYPE_ERROR)
            else:
                self.installUpdate(job.result)
            return
        if job.kind == 'manual':
            self['status'].setText('')
            if job.error:
                self.message('Nie udało się sprawdzić aktualizacji: ' + job.error, MessageBox.TYPE_ERROR)
            elif not job.result:
                self.message('Masz najnowszą wersję (%s).' % VERSION, MessageBox.TYPE_INFO)
        if job.result and (job.kind == 'manual' or job.result['version'] != self.conf['skip']):
            self.askUpdate(job.result)

    def askUpdate(self, info):
        self.session.openWithCallback(lambda yes: self.updateAnswer(info, yes), MessageBox,
            'Jest nowa wersja AirE2: %s (masz %s).\nPobrać i zainstalować? Muzyka się zatrzyma.'
            % (info['version'], VERSION), MessageBox.TYPE_YESNO)

    def updateAnswer(self, info, yes):
        if yes:
            self.job = update.Job('download', update.download, info)
            self['status'].setText('Pobieranie wersji %s...' % info['version'])
        else:
            # o tę samą wersję zapyta już tylko "Sprawdź aktualizację" z menu
            self.conf['skip'] = settings.to_text(info['version'])
            self.save()

    def installUpdate(self, path):
        self.updating = True
        self.stopReceiver()
        self.buf = b''
        self.clear()
        self.session.openWithCallback(self.updateInstalled, Console, title='Aktualizacja AirE2',
            cmdlist=['opkg install ' + path])

    def updateInstalled(self, *args):
        update.remove_package()
        restart.remove_flag()
        log.write('Po instalacji na dysku jest wersja %s' % update.installed_version())
        if update.is_newer(update.installed_version() or ''):
            self.session.openWithCallback(self.restartGui, MessageBox,
                'Zainstalowano AirE2 %s.\nZrestartować teraz GUI dekodera?' % update.installed_version(),
                MessageBox.TYPE_YESNO)
            return
        self.updating = False
        self.restarts = []
        self.startReceiver()
        self.message('Instalacja się nie powiodła. Zostaje wersja %s.' % VERSION, MessageBox.TYPE_ERROR)

    def restartGui(self, yes):
        if yes:
            self.session.open(TryQuitMainloop, 3)
        else:
            self.close()

    def stop(self):
        self.timer.stop()
        self.slider.stop()
        self.endLava()
        self.loader.PictureData.get().remove(self.coverReady)
        self.stopReceiver()
        self.stopRender()
        log.write('Wtyczka zamknięta')
        system.clean_run_dir()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.old:
            self.session.nav.playService(self.old)
