![AirE2: muzyka z iPhone'a na dekoderze Enigma2](docs/baner.png)

![Ekran odtwarzacza](docs/ekran-1.png)

![Ekran z inną okładką](docs/ekran-2.png)

*Zrzuty ekranu z dekodera.*

## Instalacja

Przez SSH na dekoderze:

```sh
wget -O /tmp/install.sh https://raw.githubusercontent.com/Marinetboy/AirE2/main/install.sh
sh /tmp/install.sh
```

Skrypt pobiera paczkę z najnowszego wydania i instaluje ją tylko wtedy, gdy zgadza się suma SHA-256 podana przez GitHub.

Albo ręcznie: pobierz `.ipk` z zakładki Releases, wgraj do `/tmp` i wpisz:

```sh
opkg update
opkg install /tmp/enigma2-plugin-extensions-aire2.ipk
```

`opkg` sam doinstaluje `avahi-daemon`, `avahi-utils` i `libasound2` z feedu Twojego systemu. Potem zrestartuj GUI.

## Używanie

1. Uruchom **AirE2** z menu wtyczek. Bieżący kanał się zatrzyma.
2. Na iPhonie otwórz Centrum sterowania, dotknij ikony AirPlay i wybierz **Dekoder**.
3. **OK** lub **PLAY/PAUSE** zatrzymuje i wznawia, **strzałki w lewo i prawo** zmieniają utwór (jeśli telefon na to pozwala).
4. **EXIT** lub **RETURN** kończy i wraca do kanału.

Przy radiu i transmisjach zamiast suwaka jest napis **NA ŻYWO**.

Pod przyciskiem **MENU** jest zmiana nazwy odbiornika, ambilight, wybór wyjścia dźwięku, hasło, aktualizacje i zapis logu. Bez hasła puścić muzykę może każdy w Twojej sieci.

Ambilight ma trzy ustawienia: **lawa** (kolory okładki powoli płyną wokół niej), **zwykły** (nieruchoma poświata) i **wyłączony**. Gdy dekoder nie nadąża z lawą, wtyczka sama przechodzi na zwykły.

## Aktualizacje

Po otwarciu AirE2 sprawdza na GitHubie, czy jest nowsze wydanie, i pyta, czy je zainstalować. Potem trzeba zrestartować GUI. Gdy odpowiesz „nie”, o tę samą wersję już nie zapyta, ale możesz wybrać **MENU > Sprawdź aktualizację**. Sprawdzanie przy starcie da się wyłączyć w menu.

## Zgodność

| Sprzęt | Stan |
|---|---|
| Octagon SF8008 | Działa |
| Zgemma H17 Combo | Działa |
| inne ARM, ARM64, MIPS (mipsel) | skompilowane, nieprzetestowane |

Wymagane: glibc 2.25 lub nowsza i działające ALSA. Obrazy: tworzone z myślą o EGAMI, OpenATV i OpenPLi. Jeśli działa (lub nie) na Twoim modelu, załóż zgłoszenie i dołącz log (**MENU > Zapisz log do pliku**).

## Czego nie robi

To odbiornik dźwięku w klasycznym AirPlay. Nie ma klonowania ekranu, wideo ani AirPlay 2 (grupowania głośników).

## Gdy coś nie działa

- **Dekodera nie widać na iPhonie:** telefon i dekoder muszą być w tej samej sieci. Sprawdź `/etc/init.d/avahi-daemon start`.
- **iPhone pyta o hasło:** to hasło z MENU wtyczki. Puste pole je wyłącza.
- **Błąd certyfikatu przy aktualizacji:** sprawdź datę na dekoderze i wpisz `opkg install ca-certificates`.
- **Cisza:** wybierz inne wyjście w MENU.
- **Cokolwiek innego:** wybierz **MENU > Zapisz log do pliku** i dołącz go do zgłoszenia. Trafia na dysk, pendrive albo do `/tmp`. Jest w nim opis dekodera, nazwa telefonu i tytuły utworów, a nie ma hasła. Gdy problem jest trudny, najpierw włącz **Dokładny log** i powtórz to, co nie działa. Bieżący log leży w `/tmp/aire2/aire2.log`.

## Budowanie

```sh
pip install ziglang
sh build/build.sh arm        # aarch64, mipsel
sh build/ipk.sh
```

Potrzebne są też `autoconf automake libtool autopoint flex bison pkg-config git`.

### Nowe wydanie

1. Zmień numer w `plugin/AirE2/version.py`.
2. Uruchom `sh build/ipk.sh`.
3. Utwórz na GitHubie wydanie z tagiem takim jak numer (np. `v1.3.0`) i dołącz plik `dist/enigma2-plugin-extensions-aire2.ipk` bez zmiany nazwy.

Wtyczka pomija szkice i wydania oznaczone jako pre-release.

## Licencje

Kod wtyczki: MIT. W paczce są też [Shairport Sync](https://github.com/mikebrady/shairport-sync), [OpenSSL](https://github.com/openssl/openssl), [FFmpeg](https://github.com/FFmpeg/FFmpeg) (LGPL), [popt](https://github.com/rpm-software-management/popt), [libconfig](https://github.com/hyperrealm/libconfig) (LGPL), font [Inter](https://github.com/rsms/inter) (OFL) i [stb](https://github.com/nothings/stb). Teksty licencji leżą w `plugin/AirE2`, a wersje źródeł w `build/build.sh`.

Projekt nie jest związany z Apple. AirPlay i iPhone to znaki towarowe Apple Inc.
