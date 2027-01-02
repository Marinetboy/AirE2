# -*- coding: utf-8 -*-
"""Pozycja w utworze i wykrywanie treści na żywo."""
import struct
import time

RATE = 44100.0
MAX_TOTAL = 12 * 3600       # dłuższy "utwór" to stacja na żywo
GRACE = 5                   # tyle sekund czekamy na dane o postępie
SHORT_GRACE = 2.5           # a tyle, gdy telefon nie podał nawet długości utworu
try:
    clock = time.monotonic  # zegar dekodera potrafi skoczyć po zsynchronizowaniu z satelitą
except AttributeError:
    clock = time.time


class Progress(object):
    def __init__(self):
        self.pos = self.total = 0.0
        self.since = None       # od kiedy gra bez przerwy
        self.live = False
        self.reason = ''
        self.range = None       # (start, koniec) ostatniego postępu
        self.overrun = None     # zakres, który już raz się skończył, a muzyka gra dalej
        self.stamp = None       # kiedy przyszedł ostatni postęp
        self.deadline = None    # do kiedy czekamy na postęp nowego utworu
        self.paused = False     # telefon zgłosił pauzę
        self.known = False      # utwór ma podaną długość, więc nie jest na żywo

    def now(self):
        value = self.pos + (clock() - self.since if self.since is not None else 0)
        return max(0.0, value)

    def play(self):
        if self.since is None:
            self.since = clock()
            if not self.total and not self.live and self.deadline is None:
                self.deadline = clock() + GRACE

    def pause(self):
        if self.since is not None:
            self.pos = self.now()
            self.since = None

    def state(self, playing):
        """Pole caps z opisu utworu: 1 gra, 2 pauza."""
        self.paused = not playing
        if playing:
            self.play()
        else:
            self.pause()

    def set_live(self, reason):
        self.live, self.reason, self.deadline = True, reason, None

    def progress(self, start, cur, end):
        """Wartości z licznika RTP, który zawija się po 32 bitach."""
        self.pos = ((cur - start) % 2**32) / RATE
        if self.pos > 86400:    # początek jeszcze przed nami
            self.pos = 0.0
        self.total = ((end - start) % 2**32) / RATE
        self.stamp = clock()
        self.since = None if self.paused else self.stamp
        self.range, self.deadline = (start, end), None
        if self.total < 1:
            self.set_live('zerowa długość')
        elif self.total > MAX_TOTAL:
            self.set_live('długość ponad 12 h')
        elif self.pos > self.total + 2:
            self.set_live('pozycja za końcem')
        elif self.range == self.overrun:
            self.set_live('utwór już się skończył, a gra dalej')
        else:
            self.live = False

    def track(self, length):
        """Nowy tytuł. length to surowe pole astm (długość w ms) albo None."""
        fresh = self.stamp is not None and clock() - self.stamp < 3
        ms = struct.unpack('>I', length)[0] if length is not None and len(length) == 4 else None
        self.known = bool(ms)
        if not fresh:
            if ms == 0:
                self.set_live('tytuł bez długości')
            else:
                if self.known or self.deadline is None:
                    self.deadline = clock() + (GRACE if self.known else SHORT_GRACE)
                if self.known:
                    self.live = False
                    self.total = 0.0    # postęp poprzedniego utworu już nie pasuje

    def check(self):
        if self.live or self.since is None:
            return
        if self.deadline is not None and clock() > self.deadline:
            self.deadline = None
            if not self.known:
                self.set_live('brak danych o postępie')
        elif self.total and self.now() > self.total + GRACE:
            self.overrun = self.range
            self.set_live('utwór się skończył, a gra dalej')
