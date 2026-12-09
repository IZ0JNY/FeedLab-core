# Per il progetto cm-FeedLab: Ferma + blocco banda + binding openEMS (0.9)

Fai in cm-FeedLab quello che mm-FeedLab fa con la PR mm #58. La parte comune è nella core #33
(già in main di FeedLab-core): NON riscriverla, usala. Niente Palace (solo PRO).

1. Submodule core su core main (contiene la core #33).
2. Binding openEMS da soli: in `app_openems._env_state()`, quando openEMS c'è, non trovi un Python
   funzionante e `own_support["ok"]` è vero, una sola volta per sessione (`S["oems_auto_bind_tried"]`):
   `env["py"] = openems_local.auto_bindings(own, inst)` dentro uno spinner
   «Collego openEMS a cm-FeedLab (binding Python, una volta dopo ogni aggiornamento)...» /
   «Connecting openEMS to cm-FeedLab (Python bindings, once after every update)...» (testo in texts.py).
   Se torna None restano l'avviso e il pulsante di sempre.
3. Blocco banda (app.py, sidebar): prima del menu Banda
   `_oems_busy = bool(S.get("band_sel")) and openems_stop.band_locked()`; `disabled=_oems_busy` sul menu
   Banda, sul campo «Altra frequenza» e su «Riparti dalla procedura guidata». Sotto il menu, se `_oems_busy`,
   chiama un fragment `st.fragment(run_every="5s")` che fa
   `if not openems_stop.render_band_lock(_st, key="band_lock"): _st.rerun()` (avviso
   «Simulazione in corso: attendi la fine o fermala» + ⏹️ Ferma; a fine simulazione il menu si sblocca da solo).
   Passa sempre lo streamlit vero (`_st`), non quello tradotto: i testi sono già IT/EN nel core.
4. ⏹️ Ferma in ② e ③: fragment `@_auto("3s") def _stop_bar(key): openems_stop.render_bar(_st, key=key)`,
   chiamato in cima a ② Nuova analisi (`"oems_stop_new"`) e in ③ Simulazioni dopo «Aggiorna lo stato»
   (`"oems_stop_jobs"`).
5. In ③: «Ferma la coda» → `openems_stop.stop_button(c[2], "qstop"+id, lambda qid=id: openems_local.stop_queue(qid), what="queue", state=_st.session_state)`;
   Ferma di ogni riga fuori dal menu ⋯ →
   `openems_stop.stop_button(c[3], "stop"+name, lambda d=dir: openems_local.stop_job(d), what="one", state=_st.session_state)`.
6. Anteprime PRIMA/DOPO IT/EN a Ivan prima di unire (modifica visiva). Riferimento:
   catture di mm nella PR https://github.com/IZ0JNY/FeedLab-mm/pull/58.
