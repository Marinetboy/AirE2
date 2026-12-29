# AirE2

Puszczasz muzykę z iPhone’a, dekoder z Enigma2 gra ją na amplitunerze albo telewizorze i pokazuje okładkę, tytuł oraz czas utworu.

![Ekran odtwarzacza](docs/ekran-1.png)

![Ekran z inną okładką](docs/ekran-2.png)

*Obrazy to podgląd układu z przykładowymi okładkami, nie zdjęcia z dekodera.*

## Instalacja

Przez SSH na dekoderze:

```sh
wget -qO- https://raw.githubusercontent.com/UZYTKOWNIK/aire2/main/install.sh | sh
```

Albo ręcznie: pobierz `.ipk` z zakładki Releases, wgraj do `/tmp` i wpisz:

```sh
opkg update
opkg install /tmp/enigma2-plugin-extensions-aire2_all.ipk
```

`opkg` sam doinstaluje `avahi-daemon`, `avahi-utils` i `libasound2` z feedu Twojego systemu. Potem zrestartuj GUI.

## Używanie

1. Uruchom **AirE2** z menu wtyczek. Bieżący kanał się zatrzyma.
2. Na iPhonie otwórz Centrum sterowania, dotknij ikony AirPlay i wybierz **Dekoder**.
3. **EXIT** lub **RETURN** kończy i wraca do kanału.

Pod przyciskiem **MENU** jest zmiana nazwy odbiornika, ambilight wokół okładki i wybór wyjścia dźwięku.

## Zgodność

| Sprzęt | Stan |
|---|---|
| Octagon SF8008 | odtwarzanie i okładki sprawdzone na wcześniejszej wersji |
| Zgemma H17 Combo | sprawdzone samo wyjście dźwięku |
| inne ARM, ARM64, MIPS (mipsel) | skompilowane, nieprzetestowane |

Wymagane: glibc 2.25 lub nowsza i działające ALSA. Obrazy: tworzone z myślą o EGAMI, OpenATV i OpenPLi. Jeśli działa (lub nie) na Twoim modelu, załóż zgłoszenie i dołącz model, obraz oraz `/tmp/aire2.log`.

## Czego nie robi

To odbiornik dźwięku w klasycznym AirPlay. Nie ma klonowania ekranu, wideo ani AirPlay 2 (grupowania głośników).

## Gdy coś nie działa

- **Dekodera nie widać na iPhonie:** telefon i dekoder muszą być w tej samej sieci. Sprawdź `/etc/init.d/avahi-daemon start`.
- **Cisza:** wybierz inne wyjście w MENU.
- **Cokolwiek innego:** `cat /tmp/aire2.log`.

## Budowanie

```sh
pip install ziglang
build/build.sh arm        # aarch64, mipsel
build/ipk.sh 1.0.0
```

## Licencje

Kod wtyczki: MIT. W paczce są też [Shairport Sync](https://github.com/mikebrady/shairport-sync), [OpenSSL](https://github.com/openssl/openssl), [popt](https://github.com/rpm-software-management/popt), [libconfig](https://github.com/hyperrealm/libconfig) (LGPL), font [Inter](https://github.com/rsms/inter) (OFL) i [stb](https://github.com/nothings/stb). Teksty licencji leżą w `plugin/AirE2`, a wersje źródeł w `build/build.sh`.

Projekt nie jest związany z Apple. AirPlay i iPhone to znaki towarowe Apple Inc.
