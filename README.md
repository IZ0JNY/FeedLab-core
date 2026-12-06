# FeedLab-core

Motore comune dei programmi FeedLab di Ivan De Cesaris IZ0JNY: **mm-FeedLab** (24, 47, 76, 122, 134 e 241 GHz) e
**FeedLab cm** (1.3, 2.4, 3.4, 5.7 e 10 GHz).
Una correzione fatta qui arriva a tutti i programmi: ognuno include questo repository come
*git submodule* nella cartella `core/` e importa il pacchetto `feedlab_core`.

## Cosa contiene

| Area | Moduli |
|---|---|
| Geometria e feed | `geometry`, `horns`, `balanis`, `waveguide`, `wizard`, `explore`, `synth`, `materials` |
| Modelli RF | `patterns`, `modematch`, `reflector`, `efficiency`, `noise`, `cassegrain`, `illumination`, `farfield`, `dishes`, `measure` |
| openEMS | `openems_sim`, `openems_local`, `openems_step` (feed da file STEP), `sim_export`, `deep_analysis`, `spacemap` |
| Meccanica | `flanges`, `mounting`, `plate`, `production`, `costing`, `cnc_services`, `mount_minis`, `holes3d`, `section_marks`, `tolerance` |
| 3D, disegni, file | `view3d`, `assembly3d`, `cad` (STEP/STL), `drawing` (PDF), `report`, `project`, `compare`, `filenames` |
| Testi IT/EN | `i18n`, `i18n_catalog`, `openems_why` (perché verificare con openEMS, con il simbolo `openems_logo`) |
| Identità del programma | `product` |

Restano nei singoli programmi l'interfaccia Streamlit (`app.py` …), i crediti, le donazioni, gli
aggiornamenti, il pacchetto Windows/Linux, i manuali e la lista delle bande.

## Come lo usa un programma

```python
from feedlab_core import product
product.configure(name="mm-FeedLab", version="0.4", dirname="mm-FeedLab",
                  repo="IZ0JNY/FeedLab-mm", f_min_ghz=10.0, f_max_ghz=260.0)
from feedlab_core import geometry, plate, openems_local   # ...
```

`product` dà al motore il nome e la versione da scrivere su disegni, report e script esportati,
la cartella delle impostazioni (`<config>/<dirname>`, `Documenti/<dirname>`) e i nomi dei manuali.

Nel programma:

```
git submodule add https://github.com/IZ0JNY/FeedLab-core.git core
git submodule update --init      # dopo un clone
```

Per portare un programma all'ultima versione del motore: `git -C core pull origin main`, poi
commit del nuovo puntatore `core` nel programma.

## Regole

* openEMS: mesh sempre a 100 celle/λ, anche negli script esportati.
* Da 47 GHz in su le flange sono rotonde (UG-387/U).
* Unità: tutto in mm; doppia unità mm+inch solo su fori e viti.
* Testi dell'interfaccia sempre in italiano e in inglese (`i18n_catalog`).

Licenza GPL-3.0-or-later. © 2026 Ivan De Cesaris IZ0JNY.
