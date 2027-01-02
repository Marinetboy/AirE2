# -*- coding: utf-8 -*-
"""Animowane tło: osobny program rysuje klatki, tutaj tylko je odbieramy."""
import fcntl
import os
import subprocess

from Tools.LoadPixmap import LoadPixmap

from . import system
from .live import clock

PERIODS = (80, 120, 200)        # ms na klatkę: od 12 do 5 klatek na sekundę
START_LIMIT = 8                 # tyle sekund program ma na pierwszą odpowiedź
FRAME_LIMIT = 4
CHECK_EVERY = 50                # po tylu klatkach sprawdzamy, czy dekoder nadąża


class Lava(object):
    def __init__(self, size, side, top, folder):
        self.folder = folder
        self.cover = 0          # numer ostatnio wysłanej okładki
        self.ready = None       # (obraz, numer okładki) do pokazania
        self.asked = None       # od kiedy czekamy na klatkę
        self.buf = b''
        self.period = 0         # indeks w PERIODS
        self.load = self.draw = 0.0
        self.frames = 0
        self.last = None        # czas poprzedniego wywołania zegara
        self.spent = 0.0
        self.late = 0.0
        self.proc = subprocess.Popen([system.bindir() + '/render', 'lava', str(size[0]), str(size[1]), str(side), str(top), folder],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, preexec_fn=lambda: os.nice(10))
        out = self.proc.stdout.fileno()
        fcntl.fcntl(out, fcntl.F_SETFL, fcntl.fcntl(out, fcntl.F_GETFL) | os.O_NONBLOCK)

    def send(self, text):
        self.proc.stdin.write(text.encode('utf-8'))
        self.proc.stdin.flush()

    def set_cover(self, path):
        """Kolory następnej okładki. Zwraca jej numer, który wróci razem z klatką."""
        self.send('c %s\n' % path)
        self.cover += 1
        return self.cover

    def ask(self):
        if self.asked is None:
            self.send('n\n')
            self.asked = clock()

    def poll(self):
        """Zwraca (obraz, numer okładki) albo None. Zgłasza wyjątek, gdy program zawiódł."""
        if self.asked is None:
            return None
        try:
            self.buf += os.read(self.proc.stdout.fileno(), 4096)
        except OSError:
            pass
        if b'\n' not in self.buf:
            code = self.proc.poll()
            if code is not None:
                raise RuntimeError('program zakończył się z kodem %s' % code)
            if clock() - self.asked > (FRAME_LIMIT if self.frames else START_LIMIT):
                raise RuntimeError('program nie odpowiada')
            return None
        line, self.buf = self.buf.split(b'\n', 1)
        number, cover, ms = [int(x) for x in line.split()]
        self.asked = None
        path = '%s/lava-%d.png' % (self.folder, number)
        begin = clock()
        picture = LoadPixmap(path, cached=False)
        self.load += (clock() - begin) * 1000
        self.draw += ms
        self.frames += 1
        os.remove(path)
        if not picture:
            raise RuntimeError('E2 nie wczytało klatki')
        return picture, cover

    def pace(self):
        """Pilnuje, żeby tło nie zabierało czasu reszcie E2. Zwraca opis do logu, gdy jest co zapisać."""
        now = clock()
        if self.last is not None:
            self.spent += now - self.last
            self.late += max(0.0, (now - self.last) * 1000 - PERIODS[self.period])
        self.last = now
        if self.frames < CHECK_EVERY:
            return None
        load, draw, late = [v / self.frames for v in (self.load, self.draw, self.late)]
        text = '%.1f klatki/s, wczytanie %.0f ms, rysowanie %.0f ms, opóźnienie E2 %.0f ms' % (
            self.frames / max(self.spent, 0.001), load, draw, late)
        self.frames, self.load, self.draw, self.late, self.spent = 1, 0.0, 0.0, 0.0, 0.0
        if load + late > PERIODS[self.period] * 0.45 or draw > PERIODS[self.period] * 0.8:
            if self.period == len(PERIODS) - 1:
                raise RuntimeError('dekoder nie nadąża: ' + text)
            self.period += 1
            return 'zwalniam, ' + text
        return text

    def reset_pace(self):
        self.last = None

    def stop(self):
        for action in (self.proc.stdin.close, self.proc.kill, self.proc.wait, self.proc.stdout.close):
            try:
                action()
            except (IOError, OSError):
                pass
