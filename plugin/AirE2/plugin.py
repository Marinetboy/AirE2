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
    from .restart import session_start
    return [PluginDescriptor(name='AirE2', description='Muzyka z iPhone\'a na dekoderze',
                             where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
                             fnc=main),
            PluginDescriptor(where=PluginDescriptor.WHERE_SESSIONSTART, fnc=session_start)]
