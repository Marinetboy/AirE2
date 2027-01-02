# -*- coding: utf-8 -*-
"""Pytanie o restart E2 po instalacji paczki poza wtyczką (np. przez opkg)."""
import os

from enigma import eTimer
from Screens.MessageBox import MessageBox
from Screens.Standby import TryQuitMainloop

from . import update

FLAG = '/tmp/.aire2-restart'    # tworzy go skrypt postinst paczki


def remove_flag():
    try:
        os.remove(FLAG)
    except OSError:
        pass


class Watcher(object):
    def __init__(self, session):
        remove_flag()           # E2 właśnie wystartowało, nie ma o co pytać
        self.session = session
        self.timer = eTimer()
        self.timer.callback.append(self.check)
        self.timer.start(3000)

    def check(self):
        # okno można otworzyć tylko wtedy, gdy E2 nie jest w trakcie przełączania ekranów
        if not os.path.exists(FLAG) or not getattr(self.session, 'in_exec', True):
            return
        remove_flag()
        self.session.openWithCallback(self.answer, MessageBox,
            'Zainstalowano AirE2 %s.\nZrestartować teraz E2?' % (update.installed_version() or ''),
            MessageBox.TYPE_YESNO)

    def answer(self, yes):
        if yes:
            self.session.open(TryQuitMainloop, 3)


watcher = None


def session_start(reason=0, session=None, **kwargs):
    global watcher
    if session is not None:
        watcher = Watcher(session)
