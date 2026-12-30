<div align="center">
  <img src="logo.png" alt="NCR-CadastralGML Logo" width="180"/>

  # NCR-CadastralGML

  **Plugin per QGIS 4 dedicato all'estrazione, decodifica e stilizzazione dei dati catastali italiani**

  [![QGIS](https://img.shields.io/badge/QGIS-4.0%2B-589632?logo=qgis&logoColor=white)](https://qgis.org/)
  [![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
  [![PyQt6](https://img.shields.io/badge/GUI-PyQt6-41CD52?logo=qt&logoColor=white)](https://www.riverbankcomputing.com/software/pyqt/)
  [![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)
</div>

---

**NCR-CadastralGML** legge i riferimenti catastali italiani (`INSPIREID_LOCALID`), ne ricava gli attributi territoriali tramite codice Belfiore/ISTAT e genera layer vettoriali pronti all'uso con stili QML dedicati. Supporta tre flussi di lavoro indipendenti: archivi GML regionali dell'Agenzia delle Entrate, layer vettoriali/WFS già caricati in QGIS e archivi **TAF / DIS** (Punti Fiduciali e Distanze Misurate).

> [!NOTE]
> I risultati prodotti dal plugin sono di supporto alla consultazione tecnica: non sostituiscono la documentazione catastale ufficiale né i rilievi topografici di legge.

---

## Panoramica dei moduli

| Caratteristica | Modulo A – GML Regionale | Modulo B – Layer Attivo | Modulo C – TAF / DIS |
|---|---|---|---|
| **Sorgente** | Archivi ZIP regionali INSPIRE (Agenzia delle Entrate) | Layer vettoriale attivo in QGIS (es. WFS `CP:CadastralParcel`) | File `.TAF` / `.DIS` locali o scaricati da AdE |
| **Selezione** | Regione, Provincia (o tutte) e Comune (o tutti) | Filtri a cascata (Comune, Sezione, Foglio, Allegato, Sviluppo, Particella) | Regione, Provincia, Comune e Centro Cassini-Soldner |
| **Output** | Particelle e Fogli di mappa (in background via `QgsTask`) | Particelle filtrate (layer separato) | Punti Fiduciali (TAF) e Distanze Misurate (DIS) |
| **Extra** | Gestione cache con pulsante *Svuota Cache* | Conserva gli attributi sorgente | Rilevamento centro Cassini-Soldner e link Monografie PDF AdE |
| **Uso offline** | Sì, se l'archivio regionale è già in cache | Dipende dal provider del layer | Sì, con file `.TAF` / `.DIS` locali o in cache |

---

## Requisiti

- **QGIS 4.0 o successivo** (con ambiente Python / PyQt6 incluso in QGIS).
- **Spazio su disco** adeguato per gli archivi ZIP regionali, i file temporanei e gli eventuali export GeoPackage.
- **Connessione Internet** per il download degli archivi regionali, dei file TAF/DIS dall'Agenzia delle Entrate e per l'aggiornamento dell'elenco comuni (`comuni_belfiore.json`).

---

## Installazione e avvio

1. Copiare o clonare l'intera cartella **`NCR-CadastralGML`** nella directory dei plugin del profilo QGIS in uso. Ad esempio su Windows:

   ```text
   %APPDATA%\QGIS\QGIS4\profiles\default\python\plugins\NCR-CadastralGML
   ```

   *(Su Linux: `~/.local/share/QGIS/QGIS4/profiles/default/python/plugins/NCR-CadastralGML`)*
2. Avviare QGIS e aprire **Plugin → Gestisci e installa plugin**.
3. Cercare **`NCR-CadastralGML`** e attivarlo.
4. Avviare il plugin dal menu **NCR-CadastralGML → Estrai dati catastali NCR-CadastralGML** oppure dall'icona nella barra degli strumenti.

---

## Guida all'interfaccia

La finestra principale è guidata da un banner contestuale ed è organizzata in tre aree:

1. **Sorgente dati (Schede Modulo A / Modulo B / Modulo C)**: scelta della modalità di estrazione e dei relativi parametri.
2. **Destinazione output e CRS**:
   - **Layer temporaneo in memoria** (lasciando vuoto il percorso GeoPackage);
   - **Esporta su GeoPackage** (`.gpkg`, con conferma prima della sostituzione di layer omonimi);
   - **Aggiorna / Unisci a layer esistente** già caricato nel progetto QGIS;
   - **Sistema di riferimento (CRS)**: scelta tra `Automatico (ETRS89 / UTM 32N o 33N per area)`, preset comuni (`EPSG:25833`, `EPSG:25832`, `EPSG:6706`, `EPSG:3857`) o un qualsiasi CRS personalizzato tramite il selettore QGIS.
3. **Azioni**: **Estrai e Salva** per avviare l'elaborazione, **Annulla** per chiudere la finestra.

---

## Dettaglio dei moduli

### Modulo A – Estrazione da archivio GML regionale

1. Selezionare la scheda **Modulo A: GML Regionale** e scegliere una **Regione**.
2. Premere **Scarica Regione** per scaricare l'archivio ZIP ufficiale dall'Agenzia delle Entrate (operazione annullabile in qualsiasi momento con **Annulla download**).
3. Scegliere una **Provincia** (oppure *Tutte le province*) e un **Comune** (o tutti i comuni dell'area selezionata).
4. Scegliere la destinazione e premere **Estrai e Salva**: l'elaborazione viene eseguita in background tramite `QgsTask` senza bloccare QGIS.

- Esclude automaticamente i file puntuali con suffisso `_pt.gml`.
- Separa le particelle valide dai perimetri dei **Fogli di mappa** (`IT.AGE.MAP.*`), applicando gli stili `stile_particelle.qml` e `stile_fogli.qml`.
- Il pulsante **🗑️ Svuota Cache** consente di liberare spazio rimuovendo gli archivi ZIP regionali scaricati in `cache_downloads/`.

### Modulo B – Estrazione dal layer attivo (WFS / Vettoriale)

1. Caricare e selezionare nel pannello dei layer un layer vettoriale (es. WFS `CP:CadastralParcel` o `CadastralParcel`) contenente il campo `INSPIREID_LOCALID` **prima** di aprire il plugin.
2. Selezionare la scheda **Modulo B: Layer Attivo**: il plugin legge i soli attributi (senza geometrie) per popolare i filtri a cascata.
3. Impostare facoltativamente **Comune**, **Sezione**, **Foglio**, **Allegato**, **Sviluppo** e **Particella**.
4. Premere **Estrai e Salva** per generare il nuovo layer senza alterare quello sorgente.

### Modulo C – Punti Fiduciali e Distanze (TAF / DIS)

1. Selezionare la scheda **Modulo C: TAF / DIS**.
2. Scegliere **Regione** e **Provincia** e cliccare **⬇️ Scarica TAF/DIS da AdE** (oppure selezionare manualmente file `.TAF`, `.DIS` o `.ZIP` locali).
3. Verificare il **Centro di emanazione Cassini-Soldner** (suggerito automaticamente in base alla provincia) e filtrare eventualmente per Comune.
4. Premere **Estrai e Salva** per generare i layer vettoriali dei Punti Fiduciali (`stile_taf.qml`) e delle Distanze Misurate (`stile_dis.qml`), completi di riferimento alle Schede Monografiche PDF ufficiali dell'Agenzia delle Entrate.

---

## Campi estratti e stili QML

Il parser normalizza i riferimenti `INSPIREID_LOCALID` (con o senza prefisso `IT.AGE.PLA.` / `IT.AGE.MAP.`, inclusi numeri tavolari e frazionati) e popola i seguenti attributi principali:

| Campo | Descrizione |
|---|---|
| `inspireid_localid` | Riferimento catastale originale letto dalla sorgente |
| `timestamp` | Data e ora locale dell'elaborazione |
| `codice_istat` | Codice ISTAT del comune (da elenco Belfiore) |
| `regione`, `provincia`, `comune` | Dati territoriali associati al codice Belfiore |
| `sezione`, `foglio` | Sezione censuaria e numero di foglio normalizzato |
| `allegato`, `sviluppo` | Eventuali codici di allegato e sviluppo |
| `particella` | Identificativo della particella (assente nel layer fogli) |

Nella cartella [`styles/`](styles/) sono inclusi quattro stili QML applicati automaticamente ai layer generati:
- [`stile_particelle.qml`](styles/stile_particelle.qml)
- [`stile_fogli.qml`](styles/stile_fogli.qml)
- [`stile_taf.qml`](styles/stile_taf.qml)
- [`stile_dis.qml`](styles/stile_dis.qml)

---

## Struttura del repository

```text
NCR-CadastralGML/
├── __init__.py                  # Entry point del plugin QGIS
├── ncr_plugin.py                # Classe principale, menu/toolbar e QgsTask Modulo A
├── metadata.txt                 # Metadati ufficiali del plugin QGIS
├── icon.png / logo.png          # Icona plugin e logo repository
├── core/
│   ├── archivi.py               # Gestione ZIP annidati in streaming/spooled temp
│   ├── belfiore.py              # Scaricamento, validazione e cache codici Belfiore/ISTAT
│   ├── constants.py             # URL AdE, opzioni CRS, mappature regioni e province
│   ├── downloader.py            # QgsTask asincrono per download archivi regionali
│   ├── parser.py                # Parser INSPIREID_LOCALID e filtro righe spurie
│   └── taf_dis.py               # Parser TAF/DIS, centri Cassini-Soldner e monografie PDF
├── gui/
│   └── dialog_filtro.py         # Finestra PyQt6 a schede (Moduli A/B/C, CRS, output)
├── processing/
│   ├── extractor_feature.py     # Estrazione Modulo B, deduplicazione e stili QML
│   ├── extractor_gml.py         # Lettura GML da ZIP regionali e riproiezione
│   └── extractor_taf_dis.py     # Generazione layer vettoriali TAF e DIS
├── styles/                      # Stili QML per particelle, fogli, TAF e DIS
├── CHANGELOG.md                 # Registro delle modifiche
└── LICENSE                      # Licenza GNU GPL v3.0 o successiva
```

---

## Risoluzione dei problemi

| Situazione | Cosa verificare |
|---|---|
| **«Scarica prima la Regione»** | L'archivio ZIP non è presente in `cache_downloads/`: scaricarlo tramite **Scarica Regione**. |
| **Modulo B non selezionabile** | Selezionare nel pannello dei layer di QGIS un layer `CP:CadastralParcel` / `CadastralParcel` con campo `INSPIREID_LOCALID` prima di aprire il plugin. |
| **Informazioni territoriali mancanti** | Verificare la connessione Internet per il download di `comuni_belfiore.json` o consultare il pannello log `NCR-CadastralGML`. |
| **Errore su destinazione esistente** | Verificare che il layer di destinazione non sia in modalità modifica, abbia CRS valido e geometria compatibile. |
| **Dettagli su scarti o errori** | Consultare il **Pannello messaggi di log** di QGIS nelle schede `NCR-CadastralGML`, `NCR-Downloader` o `NCR Parser`. |

---

## Licenza

Distribuito con licenza **Creative Commons Attribuzione 4.0 Internazionale ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/))** — vedere [LICENSE](LICENSE).

È richiesto di citare opportunamente l'autore (**Antonio Di Sipio**), fornire un link al repository (`https://github.com/AntonioDiSipio/NCR-CadastralGML`) e alla licenza, e indicare se sono state apportate modifiche.
