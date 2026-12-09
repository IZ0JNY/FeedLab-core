# Finestra di avvio di cm-FeedLab con il Chaparral 9 cm in alluminio

Da incollare nel progetto cm-FeedLab (lavoro preparato nel progetto mm, approvato da Ivan).

Obiettivo: nella finestra di avvio (splash) di cm-FeedLab sostituire l'icona 📡 + «avvio in corso…»
con la pagina mostrata in `cm_PRIMA_DOPO_it.png` / `cm_PRIMA_DOPO_en.png`.

File in /mnt/project-files/splash_normali/:
- `cm_splash_img_webp.b64`: il render (Chaparral 3.4 GHz in alluminio, Blender Cycles) già ritagliato, WebP con alpha in base64 (40 KB).
- `cm_splash_esempio_it.html`: la pagina completa di riferimento (CSS e struttura).
- `cm_chaparral_3.4GHz_alluminio.png`: il render originale 1600×1120.
- `make_chaparral_stl.py`, `render_feed_blender.py`: come rifarlo (geometria del core, `pip install bpy`).

Come farlo (come in mm-FeedLab PRO, file `feedlab/splash_pro.py` del repo FeedLab-mm, ramo della PR #52):
1. `feedlab/splash_img.py` con `IMG = "<contenuto di cm_splash_img_webp.b64>"`.
2. `feedlab/splash.py` con `html(name, tr)` che restituisce la pagina dell'esempio: titolo «**cm**-FeedLab»
   («cm» azzurro #8cc4f0), sottotitolo `tr("Illuminatori per bande centimetriche · 1.3–10 GHz")`, un solo riquadro
   con il logo openEMS (`feedlab_core.openems_logo.data_uri()`) e la scritta T-SOLVER / openEMS · FDTD,
   `tr("avvio in corso…")` con la barra animata.
3. In `feedlab/texts.py`: `('Illuminatori per bande centimetriche · 1.3–10 GHz', 'Centimetre-wave feeds · 1.3–10 GHz')`.
4. In `feedlab/desktop.py`, dopo `loading = i18n.tr(LOADING)...`: `loading = splash.html(APP["name"], i18n.tr)` dentro
   try/except (se fallisce resta la pagina semplice). La stringa «avvio in corso…» deve restare nella pagina:
   il messaggio «il server non è partito» la sostituisce.

# Icona di cm-FeedLab in alluminio (approvata da Ivan il 9/12)

Le icone prendono il metallo del feed della finestra di avvio: mm-FeedLab rame, FeedLab PRO oro, cm-FeedLab alluminio.
- `cm_feedlab.ico`: l'icona pronta (16–256 px), piastrella in alluminio, parabola e feed blu scuro, «cm-FeedLab» in alto
  («cm-» azzurro #1f6fb2), targhetta «cm». Va al posto dell'icona dell'app (installer, finestra, AppImage) e della favicon
  (PNG 64 px: `draw(64, mm=True, band="cm")`).
- `make_icon.py`: il generatore (lo stesso di mm-FeedLab): `python windows/make_icon.py feedlab_cm` scrive `feedlab_cm.ico`;
  nel repo cm basta rinominarlo nel nome usato dall'installer.
- Anteprima: /mnt/project-files/icone_metalli_PRIMA_DOPO.png
