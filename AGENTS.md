# Zasady dla agentów – fork Curtain Studio (qvc00)

Fork integracji Home Assistanta `curtain_studio` (kurtyna LED Hello Fairy 20×20 po Bluetooth) od
`lucco669/ha-curtain-studio` v2.3.0. Kod i rozmowa po polsku, README po angielsku.

## Zasady bezwzględne

- **Repo jest publiczne.** Żadnych danych domu (adresy MAC, IP, nazwy osób i pokoi, zdjęcia, encje HA właściciela),
  żadnych prywatnych adresów e-mail. Commity tylko z tożsamością ustawioną w tym repo (`git config user.email` =
  adres `…@users.noreply.github.com`) – nie zmieniaj jej i nie commituj z innego klonu bez tej konfiguracji.
- `upstream` (autor) tylko do pobierania; push do autora jest wyłączony. Pull request do autora tylko za zgodą
  właściciela.
- `LICENSE` autora (MIT) zostaje bez zmian.
- Restart HA i aktualizacja w Marketplace tylko za zgodą właściciela.

## Praca

- Testy bez HA: `(for t in tests/test_*.py; do python3 "$t" || exit 1; done)` – kod 0 = wszystkie zielone
  (`break` dawał 0 także po czerwonym teście; moduły bez homeassistant ładuje `tests/kurtyna_cs.py` pod sztuczną nazwą
  pakietu). Logika padów (`frontend/pady.js`): `node tests/test_gry_pady.mjs` (kod 1 = błąd). Panel:
  `node --input-type=module --check < plik.js`. Makieta panelu Gry: `tools/gry_makieta.html` (`?pady=2` = dwa
  pady-atrapy na klawiaturze).
- Porównanie zamiany zdjęć (stara 2.3.0 | nowa): `python3 tools/zdjecie.py ZDJĘCIE…` → `~/kurtyna-podglad/` (zdjęć nie
  commituj).
- Nowa wersja: `version` w `custom_components/curtain_studio/manifest.json` **i** `VERSION` w `__init__.py`
  (`2.3.0+dk.N` → `+dk.N+1`; zmiana JS panelu bez nowej wersji nie przeładuje się w przeglądarce), testy, commit,
  `git push origin main`. HA: Marketplace → Curtain Studio (qvc00 fork) → Pobierz, restart (za zgodą).
- Nowość autora: `git fetch upstream --tags`, `git merge vX` (konflikty ręcznie, nasze zmiany zostają), testy, wersja
  `X+dk.1`, push.
