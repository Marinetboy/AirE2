# -*- coding: utf-8 -*-
import os
import subprocess
import time
import traceback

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
from keymapparser import readKeymap

from . import settings, system, update
from .meta import MAX_COVER, parse
from .version import VERSION

DIR = system.DIR
PIPE = system.RUN + '/pipe'
COVER = system.RUN + '/cover'
OUT = system.RUN + '/cover.png'
LOG = system.RUN + '/aire2.log'
RECEIVER_CONF = system.RUN + '/receiver.conf'
BG = '#06070c'
MAX_LOG = 256 * 1024
MAX_READ = 2 * 1024 * 1024  # najwyżej tyle metadanych w jednym kroku
RENDER_TIMEOUT = 15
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
    # gotowe obrazki kropki są w trzech rozmiarach
    return max([d for d in (20, 30, 40) if d <= s(20)] or [20])

def clock(sec):
    return '%d:%02d' % divmod(int(max(sec, 0)), 60)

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
    dot = dot_size()
    return ('<screen position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="%s">' % (sx(1280), sy(720), BG)
        + '<widget name="cover" %s alphatest="off" zPosition="0" />' % pos(240, 0, 800, 490)
        + text('title', 60, 494, 1160, 54, 'APBold', 38)
        + text('artist', 60, 550, 1160, 40, 'APText', 25, '#c4c7d4')
        + '<widget name="line" %s backgroundColor="#a9adc0" zPosition="1" />' % pos(60, 614, 1160, 6)
        + '<widget name="dot" position="%d,%d" size="%d,%d" pixmap="%s/img/dot%d.png" alphatest="off" zPosition="3" />'
          % (sx(60), sy(617) - dot // 2, dot, dot, DIR, dot)
        + text('elapsed', 60, 636, 160, 34, 'APText', 22, align='left')
        + text('left', 1060, 636, 160, 34, 'APText', 22, align='right')
        + text('status', 240, 678, 800, 30, 'APText', 18, '#9094a0')
        + '</screen>')

class AirE2Screen(Screen):
    def __init__(self, session):
        self.skin = skin()
        Screen.__init__(self, session)
        for n in ('title', 'artist', 'line', 'elapsed', 'left', 'status'):
            self[n] = Label('')
        self['cover'] = Pixmap()
        self['dot'] = Pixmap()
        self.renderProc = None
        self['actions'] = ActionMap(['AirE2Actions', 'MenuActions'],
            {'close': self.close, 'menu': self.menu}, -1)
        self.conf = settings.load_conf()
        self.proc = self.fd = self.log = None
        self.job = None
        self.updating = False
        self.restarts = []
        self.buf = b''
        self.pending = {}
        self.track = None
        self.decoding = False
        self.loader = ePicLoad()
        self.loader.PictureData.get().append(self.coverReady)
        self.old = session.nav.getCurrentlyPlayingServiceReference()
        self.timer = eTimer()
        self.timer.callback.append(self.tick)
        self.onLayoutFinish.append(self.start)
        self.onClose.append(self.stop)

    def start(self):
        self.session.nav.stopService()
        self.loader.setPara((sx(800), sy(490), 1, 1, False, 1, '#00' + BG[1:]))
        self.clear()
        try:
            system.stop_stale_receiver()
            system.prepare_run_dir()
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

    def fail(self, e):
        traceback.print_exc()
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
            self.log = open(LOG, 'ab')
            self.log.truncate(0)
            # osobna grupa procesów, żeby zamknąć też avahi-publish-service
            self.proc = subprocess.Popen([system.bindir() + '/shairport-sync', '-c', RECEIVER_CONF],
                env=env, stdout=self.log, stderr=self.log, preexec_fn=os.setsid)
            settings.write_private(system.PIDFILE, str(self.proc.pid).encode('ascii'))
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
        self.proc = None
        if self.log:
            self.log.close()
            self.log = None

    def killGroup(self):
        try:
            os.killpg(self.proc.pid, system.signal.SIGKILL)
        except OSError:
            pass

    def watchReceiver(self):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            try:
                if os.fstat(self.log.fileno()).st_size > MAX_LOG:
                    self.log.truncate(0)
            except (IOError, OSError, ValueError):
                pass
            return
        code = self.proc.poll()
        self.stopReceiver()
        now = time.time()
        self.restarts = [t for t in self.restarts if now - t < 60]
        if len(self.restarts) < MAX_RESTARTS:
            self.restarts.append(now)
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
        self.coverData = None
        self.coverTime = 0
        self.coverDue = None
        self.dotX = None
        self.again = False
        self.pos = self.total = 0.0
        self.since = self.clearAt = None
        for n in ('cover', 'line', 'dot'):
            self[n].hide()
        for n in ('elapsed', 'left', 'status'):
            self[n].setText('')
        self.showText()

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
            self.clear()
        if self.coverDue and time.time() > self.coverDue:
            self.hideCover()
        if self.renderProc is not None:
            if self.renderProc.poll() is None and time.time() - self.renderStart > RENDER_TIMEOUT:
                self.renderProc.kill()
                self.renderProc.wait()
            if self.renderProc.poll() is not None:
                self.renderDone()
        if self.total:
            now = self.pos + (time.time() - self.since if self.since else 0)
            now = max(0, min(now, self.total))
            dot = dot_size()
            x = sx(60) + int((sx(1160) - dot) * now / self.total)
            if self.dotX is None:
                self['line'].show()
                self['dot'].show()
            if x != self.dotX:
                self.dotX = x
                self['dot'].instance.move(ePoint(x, sy(617) - dot // 2))
            sec = int(now)
            self.setIfNew('elapsed', clock(sec))
            self.setIfNew('left', '-' + clock(int(self.total) - sec))

    def handle(self, code, data):
        if code in ('pend', 'disc'):
            # chwila zwłoki, bo przy zmianie utworu strumień może ruszyć od nowa
            self.clearAt = time.time() + 2
            if self.since:
                self.pos += time.time() - self.since
                self.since = None
            return
        if code in ('pbeg', 'prsm', 'minm', 'PICT', 'prgr'):
            self.clearAt = None
        if code == 'mdst':
            self.pending = {}
        elif code in self.info:
            self.pending[code] = ' '.join(data.decode('utf-8', 'replace').split())
        elif code == 'mden':
            self.newText()
        elif code == 'PICT':
            self.newCover(data)
        elif code == 'prgr':
            try:
                start, cur, end = [int(x) for x in data.decode('ascii').split('/')]
            except ValueError:
                return
            self.pos = ((cur - start) % 2**32) / 44100.0
            if self.pos > 86400:
                self.pos = 0.0
            self.total = ((end - start) % 2**32) / 44100.0
            self.since = time.time()
            if not self.total:  # np. radio na żywo
                self.dotX = None
                for n in ('line', 'dot'):
                    self[n].hide()
                for n in ('elapsed', 'left'):
                    self.setIfNew(n, '')
        elif code in ('pfls', 'paus'):
            if self.since:
                self.pos += time.time() - self.since
                self.since = None
        elif code in ('prsm', 'pres') and not self.since:
            self.since = time.time()

    def newText(self):
        new, self.pending = self.pending, {}
        if 'minm' in new:
            # pełny opis utworu: czego w nim nie ma, tego nie zostawiamy po poprzednim
            self.info = dict((k, new.get(k, u'')) for k in self.info)
        else:
            self.info.update(new)
        self.showText()
        track = tuple(self.info[k] for k in ('minm', 'asar', 'asal'))
        if track != self.track:
            self.track = track
            # okładka przychodzi tuż przed opisem albo po nim; gdy jej nie ma, znika poprzednia
            if time.time() - self.coverTime > 3:
                self.coverDue = time.time() + 5

    def newCover(self, data):
        self.coverTime = time.time()
        self.coverDue = None
        if not data or len(data) > MAX_COVER:
            self.hideCover()
        elif data != self.coverData:
            self.coverData = data
            self.drawCover()

    def hideCover(self):
        self.stopRender()
        self.coverData = self.coverDue = None
        self.again = False
        self['cover'].hide()

    def drawCover(self):
        if not self.coverData:
            return
        if self.decoding or self.renderProc is not None:
            self.again = True
            return
        size = s(340)
        top = max((sy(490) - size) * 70 // 150, 0)
        try:
            with open(COVER, 'wb') as f:
                f.write(self.coverData)
            # liczone w tle, żeby ekran się nie przycinał
            self.renderStart = time.time()
            self.renderProc = subprocess.Popen([system.bindir() + '/render', COVER, OUT,
                str(sx(800)), str(sy(490)), str(size), str(top), '1' if self.conf['ambi'] else '0'])
        except (IOError, OSError):
            traceback.print_exc()
            self.renderProc = None
            self.hideCover()

    def renderDone(self):
        ok = self.renderProc.poll() == 0
        self.renderProc = None
        if ok:
            self.decoding = True
            ok = self.loader.startDecode(OUT) == 0
            if ok:
                return
            self.decoding = False
        if self.again:
            self.again = False
            self.drawCover()
        else:
            self.hideCover()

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
            self.drawCover()
            return
        pic = self.loader.getData()
        if pic:
            self['cover'].instance.setPixmap(pic)
            self['cover'].show()

    def menu(self):
        if self.updating:
            return
        ambi = 'Ambilight: włączony (wyłącz)' if self.conf['ambi'] else 'Ambilight: wyłączony (włącz)'
        password = 'Hasło: ustawione (zmień)' if self.conf['password'] else 'Hasło: brak (ustaw)'
        auto = 'Szukaj nowej wersji przy starcie: ' + ('tak (wyłącz)' if self.conf['updates'] else 'nie (włącz)')
        self.session.openWithCallback(self.menuDone, ChoiceBox, title='Ustawienia AirE2 ' + VERSION,
            list=[('Zmień nazwę odbiornika', 'name'), (ambi, 'ambi'), ('Wyjście dźwięku', 'audio'),
                  (password, 'password'), ('Sprawdź aktualizację', 'check'), (auto, 'updates')])

    def menuDone(self, choice):
        if not choice:
            return
        if choice[1] == 'ambi':
            self.conf['ambi'] = not self.conf['ambi']
            self.save()
            self.drawCover()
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
        self.restart()

    def audioDone(self, choice):
        if choice:
            self.conf['device'] = choice[1]
            self.restart()

    def save(self):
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
        self.loader.PictureData.get().remove(self.coverReady)
        self.stopReceiver()
        self.stopRender()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.old:
            self.session.nav.playService(self.old)
