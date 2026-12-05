# FeedLab-core

Motore comune dei programmi FeedLab di Ivan De Cesaris IZ0JNY: **FeedLab mm** (24 GHz e oltre),
**FeedLab cm** (bande L, S e C: 23, 13, 9 e 6 cm) e, più avanti, FeedLab.
Una correzione fatta qui arriva a tutti i programmi: ognuno include questo repository come
*git submodule* nella cartella `core/` e importa il pacchetto `feedlab_core`.

## Cosa contiene

| Area | Moduli |
|---|---|
| Geometria e feed | `geometry`, `horns`, `balanis`, `waveguide`, `wizard`, `explore`, `synth`, `materials` |
| Modelli RF | `patterns`, `modematch`, `reflector`, `efficiency`, `noise`, `cassegrain`, `illumination`, `farfield`, `dishes`, `measure` |
| openEMS | `openems_sim`, `openems_local`, `sim_export`, `deep_analysis`, `spacemap`, `plate_opt` (piastrina λ/4 ottimizzata insieme al feed) |
| Meccanica | `flanges`, `mounting`, `plate`, `production`, `costing`, `cnc_services`, `mount_minis`, `holes3d`, `section_marks`, `tolerance` |
| 3D, disegni, file | `view3d`, `assembly3d`, `cad` (STEP/STL), `drawing` (PDF), `report`, `project`, `compare`, `filenames` |
| Testi IT/EN | `i18n`, `i18n_catalog` |
| Identità del programma | `product` |

Restano nei singoli programmi l'interfaccia Streamlit (`app.py` …), i crediti, le donazioni, gli
aggiornamenti, il pacchetto Windows/Linux, i manuali e la lista delle bande.

## Come lo usa un programma

```python
from feedlab_core import product
product.configure(name="FeedLab mm", version="1.0.0", dirname="FeedLab mm",
                  repo="IZ0JNY/FeedLab-mm", f_min_ghz=20.0, f_max_ghz=140.0)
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
