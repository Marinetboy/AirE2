#!/bin/sh
# Instalator AirE2, uruchamiany na dekoderze
URL=https://github.com/Marinetboy/AirE2/releases/latest/download/enigma2-plugin-extensions-aire2.ipk
PKG=/tmp/aire2.ipk
wget -O $PKG "$URL" || { echo "Nie udało się pobrać paczki."; exit 1; }
opkg update
opkg install --force-reinstall $PKG || { echo "Instalacja nieudana. Komunikat opkg jest powyżej."; exit 1; }
rm -f $PKG
echo "Gotowe. Zrestartuj GUI (Menu > Restart GUI)."
