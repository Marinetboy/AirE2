# -*- coding: utf-8 -*-
from Plugins.Plugin import PluginDescriptor
from Screens.Console import Console
from Screens.MessageBox import MessageBox

from . import system


def main(session, **kwargs):
    if not system.arch():
        session.open(MessageBox, 'AirE2 nie obsługuje procesora tego dekodera.', MessageBox.TYPE_ERROR)
        return
    packages = system.missing_packages()
    if packages:
        def install(yes):
            if yes:
                session.open(Console, title='Instalacja',
                             cmdlist=['opkg update && opkg install ' + ' '.join(packages)])
        session.openWithCallback(install, MessageBox,
                                 'Brakuje pakietów: %s\nZainstalować teraz?' % ', '.join(packages),
                                 MessageBox.TYPE_YESNO)
        return
    from .screen import AirE2Screen
    session.open(AirE2Screen)


def Plugins(**kwargs):
    from enigma import getDesktop
    from .restart import session_start
    # lista wtyczek powiększa ikonę na ekranach Full HD, więc dajemy od razu większą
    icon = 'img/plugin-fhd.png' if getDesktop(0).size().height() >= 1080 else 'img/plugin.png'
    return [PluginDescriptor(name='AirE2', description='Muzyka z iPhone\'a na dekoderze', icon=icon,
                             where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
                             fnc=main),
            PluginDescriptor(where=PluginDescriptor.WHERE_SESSIONSTART, fnc=session_start)]
