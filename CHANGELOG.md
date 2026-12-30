# Changelog

Tutte le modifiche principali al progetto **NCR-CadastralGML** sono documentate in questo file.

## [2.0] - Versione attuale

### Novità
- **Modulo C – TAF & DIS**: supporto completo per il download dall'Agenzia delle Entrate e l'importazione locale di Punti Fiduciali (`.TAF`) e Distanze Misurate (`.DIS`), con selezione automatica o manuale del centro di emanazione Cassini-Soldner e collegamento alle Schede Monografiche PDF ufficiali.
- **Selettore CRS**: scelta tra riproiezione automatica per area geografica (`EPSG:25832` Nord-Ovest/Sardegna, `EPSG:25833` Centro-Sud/Est), CRS predefiniti (`EPSG:6706`, `EPSG:3857`) o qualsiasi CRS personalizzato tramite selettore QGIS.
- **Estrazione asincrona (`QgsTask`)**: elaborazione in background per il Modulo A (singolo comune, intera provincia o regione) senza bloccare l'interfaccia di QGIS.
- **Gestione cache**: aggiunto pulsante **Svuota Cache** nella finestra principale e rimozione dei fallback legacy.
- **Stili QML dedicati**: inclusi gli stili per particelle (`stile_particelle.qml`), fogli di mappa (`stile_fogli.qml`), punti fiduciali (`stile_taf.qml`) e distanze misurate (`stile_dis.qml`).

### Miglioramenti e compatibilità
- Ottimizzazione completa per **QGIS 4 / PyQt6** (`QMetaType`, `Qgis.MessageLevel`, `QgsMapLayer.StyleCategory`, `QgsVectorDataProvider.Capability`).
- Riproiezione thread-safe e pre-caricamento cache CRS sul thread principale.
- Banner di guida contestuale nella finestra dei filtri.
- Rinomina ufficiale del plugin in **NCR-CadastralGML**.
