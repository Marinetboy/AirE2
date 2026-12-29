# -*- coding: utf-8 -*-
import json
import os
import subprocess
import time
import traceback

from enigma import eTimer, ePicLoad, ePoint, getDesktop, addFont
from Screens.Screen import Screen
from Screens.ChoiceBox import ChoiceBox
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from keymapparser import readKeymap

from . import system
from .meta import parse

DIR = system.DIR
PIPE = '/tmp/aire2.pipe'
COVER = '/tmp/aire2.cover'
OUT = '/tmp/aire2.png'
LOG = '/tmp/aire2.log'
CONF = '/etc/enigma2/aire2.json'
BG = '#06070c'

# EXIT i RETURN zamykają wtyczkę
readKeymap(DIR + '/keymap.xml')
addFont(DIR + '/fonts/Inter-SemiBold.ttf', 'APBold', 100, 0)
addFont(DIR + '/fonts/Inter-Medium.ttf', 'APText', 100, 0)

def load_conf():
    conf = {'name': u'Dekoder', 'ambi': True, 'device': None}
    try:
        with open(CONF) as f:
            conf.update(json.load(f))
    except (IOError, ValueError):
        pass
    return conf

def save_conf(conf):
    try:
        with open(CONF, 'w') as f:
            json.dump(conf, f)
    except IOError:
        pass

def s(v):
    return int(v * getDesktop(0).size().width() / 1280.0)

def clock(sec):
    return '%d:%02d' % divmod(int(max(sec, 0)), 60)

def show(text, limit=200):
    # unicode -> str (Python 2 i 3), długie napisy z wielokropkiem
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + u'\u2026'
    return text.encode('utf-8') if str is bytes else text

def skin():
    def pos(x, y, w, h):
        return 'position="%d,%d" size="%d,%d"' % (s(x), s(y), s(w), s(h))
    def text(name, x, y, w, h, font, size, color='#ffffff', align='center'):
        # nieprzezroczyste tło, inaczej napisy migają przy odświeżaniu
        return ('<widget name="%s" %s font="%s;%d" foregroundColor="%s" backgroundColor="%s" '
                'halign="%s" valign="center" noWrap="1" zPosition="2" />'
                % (name, pos(x, y, w, h), font, s(size), color, BG, align))
    dot = s(20) if s(20) in (20, 30, 40) else 20
    return ('<screen position="0,0" size="%d,%d" flags="wfNoBorder" backgroundColor="%s">' % (s(1280), s(720), BG)
        + '<widget name="cover" %s alphatest="off" zPosition="0" />' % pos(240, 0, 800, 490)
        + text('title', 60, 494, 1160, 54, 'APBold', 38)
        + text('artist', 60, 550, 1160, 40, 'APText', 25, '#c4c7d4')
        + '<widget name="line" %s backgroundColor="#a9adc0" zPosition="1" />' % pos(60, 614, 1160, 6)
        + '<widget name="dot" position="%d,%d" size="%d,%d" pixmap="%s/img/dot%d.png" alphatest="off" zPosition="3" />'
          % (s(60), s(617) - dot // 2, dot, dot, DIR, dot)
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
        self.conf = load_conf()
        self.proc = self.fd = self.log = None
        self.buf = b''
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
        self.loader.setPara((s(800), s(490), 1, 1, False, 1, '#00' + BG[1:]))
        self.clear()
        system.stop_stale_receiver()
        try:
            if os.path.exists(PIPE):
                os.remove(PIPE)
            os.mkfifo(PIPE)
            self.fd = os.open(PIPE, os.O_RDONLY | os.O_NONBLOCK)
            subprocess.call(['/etc/init.d/avahi-daemon', 'start'])
            self.startReceiver()
        except Exception as e:
            traceback.print_exc()
            self['status'].setText('Błąd: %s' % e)
        self.timer.start(250)

    def startReceiver(self):
        env = dict(os.environ, LD_LIBRARY_PATH=system.bindir())
        device = self.conf['device'] or system.audio_cards()[0]
        self.log = open(LOG, 'w')
        self.proc = subprocess.Popen([system.bindir() + '/shairport-sync', '-v', '-a', self.conf['name'].encode('utf-8'), '-M',
            '--metadata-pipename=' + PIPE, '-g', '-o', 'alsa', '--', '-d', str(device)],
            env=env, stdout=self.log, stderr=self.log)
        with open(system.PIDFILE, 'w') as f:
            f.write(str(self.proc.pid))

    def stopReceiver(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            for _ in range(20):
                if self.proc.poll() is not None:
                    break
                time.sleep(0.1)
            else:
                self.proc.kill()
        self.proc = None
        if self.log:
            self.log.close()
            self.log = None

    def clear(self):
        self.info = {'minm': u'', 'asar': u'', 'asal': u''}
        self.stopRender()
        self.coverData = None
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
        if self.proc is not None and self.proc.poll() is not None:
            self['status'].setText('Odbiornik się zatrzymał, szczegóły w ' + LOG)
        while self.fd is not None:
            try:
                chunk = os.read(self.fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            self.buf += chunk
        items, self.buf = parse(self.buf)
        for code, data in items:
            self.handle(code, data)
        if self.clearAt and time.time() > self.clearAt:
            self.clear()
        if self.renderProc is not None and self.renderProc.poll() is not None:
            self.renderDone()
        if self.total:
            now = self.pos + (time.time() - self.since if self.since else 0)
            now = max(0, min(now, self.total))
            x = s(60) + int((s(1160) - s(20)) * now / self.total)
            if self.dotX is None:
                self['line'].show()
                self['dot'].show()
            if x != self.dotX:
                self.dotX = x
                self['dot'].instance.move(ePoint(x, s(617) - s(20) // 2))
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
        if code in self.info:
            self.info[code] = data.decode('utf-8', 'replace')
            self.showText()
        elif code == 'PICT' and data and data != self.coverData:
            self.coverData = data
            self.drawCover()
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
        elif code in ('pfls', 'paus'):
            if self.since:
                self.pos += time.time() - self.since
                self.since = None
        elif code in ('prsm', 'pres') and not self.since:
            self.since = time.time()

    def drawCover(self):
        if not self.coverData:
            return
        if self.decoding or self.renderProc is not None:
            self.again = True
            return
        with open(COVER, 'wb') as f:
            f.write(self.coverData)
        ambi = '1' if self.conf['ambi'] else '0'
        # liczone w tle, żeby ekran się nie przycinał
        self.renderProc = subprocess.Popen([system.bindir() + '/render', COVER, OUT,
            str(s(800)), str(s(490)), str(s(340)), str(s(70)), ambi])

    def renderDone(self):
        ok = self.renderProc.poll() == 0
        self.renderProc = None
        if ok:
            self.decoding = True
            if self.loader.startDecode(OUT) != 0:
                self.decoding = False
        elif self.again:
            self.again = False
            self.drawCover()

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
        pic = self.loader.getData()
        if pic:
            self['cover'].instance.setPixmap(pic)
            self['cover'].show()
        if self.again:
            self.again = False
            self.drawCover()

    def menu(self):
        ambi = 'Ambilight: włączony (wyłącz)' if self.conf['ambi'] else 'Ambilight: wyłączony (włącz)'
        self.session.openWithCallback(self.menuDone, ChoiceBox, title='Ustawienia AirE2',
            list=[('Zmień nazwę odbiornika', 'name'), (ambi, 'ambi'),
                  ('Wyjście dźwięku', 'audio')])

    def menuDone(self, choice):
        if not choice:
            return
        if choice[1] == 'ambi':
            self.conf['ambi'] = not self.conf['ambi']
            save_conf(self.conf)
            self.drawCover()
        elif choice[1] == 'audio':
            self.session.openWithCallback(self.audioDone, ChoiceBox, title='Wyjście dźwięku',
                list=[(card, card) for card in system.audio_cards()])
        else:
            self.session.openWithCallback(self.nameDone, VirtualKeyBoard,
                title='Nazwa odbiornika', text=show(self.conf['name']))

    def nameDone(self, name):
        if name is None:
            return
        if isinstance(name, bytes):
            name = name.decode('utf-8', 'replace')
        name = name.replace(u'%', u'').strip()[:40]
        if not name:
            return
        self.conf['name'] = name
        self.restart()

    def audioDone(self, choice):
        if choice:
            self.conf['device'] = choice[1]
            self.restart()

    def restart(self):
        save_conf(self.conf)
        if self.fd is not None:
            self.stopReceiver()
            self.buf = b''
            self.clear()
            self.startReceiver()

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
