<p align="center">
  <img src="logo.png" alt="NCR Logo" width="200"/>
</p>

# NCR – Estrazione di dati catastali per QGIS

**NCR** è un plugin per QGIS che legge riferimenti catastali italiani, ne
ricava gli attributi territoriali e produce layer vettoriali di particelle.
Può lavorare su archivi regionali dell'Agenzia delle Entrate oppure su un
layer catastale già caricato in QGIS.

Il plugin offre due modalità alternative:

| | Modulo A – Archivio regionale | Modulo B – Layer attivo |
|---|---|---|
| Sorgente | Archivio ZIP regionale con dati GML | Layer vettoriale attivo in QGIS, ad esempio un WFS |
| Selezione | Regione, provincia e un comune | Filtri catastali facoltativi |
| Risultato | Particelle e, se presenti, fogli di mappa | Particelle corrispondenti ai filtri |
| Uso offline | Possibile se l'archivio è già in cache | Dipende dalla sorgente del layer |

I risultati sono di supporto alla consultazione: non sostituiscono la
documentazione catastale ufficiale né i rilievi tecnici.

## Requisiti

- **QGIS 4.0 o successivo**, con il supporto Python normalmente incluso in QGIS.
- Spazio su disco per gli archivi regionali, i file temporanei e gli eventuali
  GeoPackage. Gli archivi possono essere di grandi dimensioni.
- Connessione Internet per scaricare gli archivi regionali e aggiornare i dati
  dei comuni. Se disponibili, le copie in cache possono essere usate offline.
- Per il **Modulo B**, un layer vettoriale attivo con nome
  `CP:CadastralParcel` oppure `CadastralParcel` e campo `INSPIREID_LOCALID`.
  Il controllo del nome non distingue maiuscole e minuscole.

Il servizio remoto, la rete, il proxy o i permessi di accesso possono
influire sulla disponibilità dei download e dei layer WFS.

## Installazione e avvio

1. Copiare l'intera cartella **`NCR`** nella cartella dei plugin del profilo
   QGIS, ad esempio su Windows:

   ```text
   %APPDATA%\QGIS\QGIS4\profiles\default\python\plugins\NCR
   ```

   Se si utilizza un profilo diverso da `default`, usare la relativa cartella.
2. In QGIS aprire **Plugin → Gestisci e installa plugin**, cercare `NCR` e
   attivarlo.
3. Avviare **Estrai dati catastali NCR** dal menu **NCR** o dall'icona nella
   barra degli strumenti.

Se si modificano i file del plugin mentre QGIS è aperto, ricaricare il plugin
o riavviare QGIS. Dopo una rinomina della cartella può essere necessario
riattivarlo nel Gestore dei plugin.

## Interfaccia

La finestra è divisa in tre sezioni:

1. **Sorgente dati**: selezione del Modulo A, della regione, della provincia
   e del comune; da qui si avvia e si annulla il download regionale.
2. **Filtri di dettaglio**: selezione del Modulo B e, facoltativamente,
   comune, sezione, foglio, allegato, sviluppo e particella.
3. **Destinazione output**: scelta tra layer temporaneo, GeoPackage e
   aggiornamento di un layer già caricato.

I moduli sono alternativi: **i filtri di dettaglio si applicano al Modulo B**.
Nel Modulo A la selezione avviene invece tramite regione, provincia e comune.
Premere **Estrai e Salva** per avviare l'elaborazione o **Annulla** per
chiudere la finestra senza avviarla.

## Modulo A – Estrazione da archivio regionale

### Procedura

1. Selezionare **Modulo A** e scegliere una regione dall'elenco.
2. Se l'archivio non è già disponibile, premere **Scarica Regione**.
   Attendere il completamento: la barra mostra la percentuale quando il
   server comunica la dimensione, altrimenti resta indeterminata.
3. Scegliere una provincia oppure **Tutte le province**. Selezionare il
   comune dall'elenco; è possibile cercarlo digitando parte del nome.
4. Nella sezione **Destinazione output**, scegliere dove salvare le particelle
   e gli eventuali fogli di mappa.
5. Premere **Estrai e Salva** e attendere il riepilogo.

Il pulsante **Scarica Regione** scarica nuovamente la regione selezionata
anche se una copia è già presente. Un download valido completato sostituisce
la copia nella cache corrente; un download incompleto, non valido o annullato
non la sostituisce.

### Come vengono letti i dati

L'archivio regionale contiene ZIP provinciali e comunali, eventualmente con
ulteriori ZIP di foglio e file GML. Il plugin cerca il comune tramite il suo
codice Belfiore, legge i GML presenti nell'archivio comunale e negli ZIP dei
fogli, escludendo i file con suffisso `_pt.gml`. Se è stata selezionata una
provincia, la ricerca si limita a quella provincia.

Per ogni elemento letto viene esaminato `INSPIREID_LOCALID`:

- i riferimenti di particella validi con geometria non vuota alimentano il
  layer delle **particelle**;
- i riferimenti di foglio che iniziano con `IT.AGE.MAP.` alimentano, se validi
  e con geometria non vuota, un layer separato dei **fogli di mappa**;
- riferimenti mancanti o non validi e geometrie mancanti o vuote sono
  conteggiati o riportati tra gli scarti.

Per i fogli sono riconosciuti, ad esempio, sia
`IT.AGE.MAP.A345_000100` sia `IT.AGE.MAP.A345A000100`. Se non viene trovata
alcuna particella valida, il Modulo A interrompe l'operazione senza produrre
i layer.

L'elenco dei comuni viene ricavato dagli ZIP provinciali e il relativo indice
è riutilizzato durante la sessione QGIS; viene ricalcolato quando cambia
l'archivio. Gli ZIP annidati più grandi di 8 MiB usano file temporanei su
disco. Le feature sono elaborate a blocchi, ma i layer temporanei e gli indici
occupano comunque memoria proporzionale alla quantità di dati.

### Risultato

Il nome del layer particelle deriva dal codice e dal nome del comune
selezionato. Quando sono presenti fogli validi, viene creato o aggiornato
anche un layer distinto con suffisso **`- Fogli di mappa`**. Il riepilogo
riporta file GML, elementi letti, particelle valide, fogli, aggiunte,
eventuali duplicati e scarti.

## Modulo B – Estrazione dal layer attivo

### Preparazione e procedura

1. Caricare in QGIS il layer catastale, ad esempio dal servizio WFS, e
   selezionarlo nel pannello dei layer **prima di aprire NCR**. Il suo nome
   deve essere `CP:CadastralParcel` o `CadastralParcel` e deve contenere
   `INSPIREID_LOCALID`.
2. Aprire NCR e selezionare **Modulo B**. Il plugin legge gli attributi del
   layer per costruire gli elenchi dei filtri, senza caricare le geometrie
   in questa prima fase. La lettura è annullabile e può richiedere tempo per
   sorgenti WFS estese.
3. Impostare i filtri desiderati:
   - **Comune**;
   - **Sezione**;
   - **Foglio**;
   - **Allegato**;
   - **Sviluppo**;
   - **Particella**, inserita manualmente.
4. Scegliere la destinazione e premere **Estrai e Salva**.

I menu sono a cascata: le scelte precedenti restringono i valori disponibili
nei menu successivi. Le voci **Tutti/Tutte** non applicano quel filtro; lasciare
vuoto il campo particella per non filtrarla. È possibile annullare la lettura
dei filtri e riprovare.

Il Modulo B legge e filtra le feature del layer sorgente. Non aggiunge un
filtro spaziale basato sull'inquadratura della mappa: l'insieme disponibile
dipende dal layer e dal suo provider. Per sorgenti remote i tempi dipendono
anche dal servizio e dalla rete.

### Elaborazione e risultato

Il plugin controlla i riferimenti, esclude la riga tecnica
`A001_000100.ACQUA001` quando presente negli attributi e applica i filtri
selezionati. Crea un risultato separato: **non modifica il layer sorgente**.
Quando il numero di feature non è noto, la barra di avanzamento è
indeterminata.

Il nome del risultato usa, quando selezionati, comune, foglio e particella;
senza questi filtri viene usato **`Estratto Catastale`**. Il riepilogo mostra
le particelle aggiunte e il totale degli elementi scartati o duplicati.

## Riferimenti e campi prodotti

Il campo sorgente utilizzato è **`INSPIREID_LOCALID`**. Per le particelle sono
riconosciuti riferimenti con o senza prefisso INSPIRE, ad esempio
`IT.AGE.PLA.H320_000100.1` e `H320_000100.1`. Il parser normalizza il
riferimento per interpretarlo e ricava codice comunale, sezione, foglio,
allegato, sviluppo e particella. Sono riconosciuti anche valori particella
alfanumerici e alcune forme tavolari, comprese quelle frazionate.

I principali campi creati o aggiornati sono:

| Campo | Contenuto |
|---|---|
| `inspireid_localid` | Riferimento originale letto dalla sorgente |
| `timestamp` | Data e ora locali dell'elaborazione |
| `codice_istat` | Codice ISTAT del comune, se disponibile |
| `regione`, `provincia`, `comune` | Informazioni territoriali associate al codice Belfiore |
| `sezione`, `foglio` | Sezione e numero di foglio decodificati |
| `allegato`, `sviluppo` | Eventuali indicazioni di allegato e sviluppo |
| `particella` | Identificativo della particella; non presente nel layer fogli |

Foglio e particella numerica ordinaria vengono normalizzati rimuovendo gli
zeri iniziali. Le informazioni territoriali provengono dall'elenco dei comuni:
se non è disponibile o non contiene il codice, alcuni campi possono essere
vuoti e il comune può essere indicato con il codice Belfiore.

Nel Modulo B vengono conservati gli altri attributi della sorgente, esclusi
alcuni campi tecnici; `INSPIREID_LOCALID` viene riportato come
`inspireid_localid`. Nel Modulo A i layer sono costruiti con i campi indicati
nella tabella.

## Destinazioni e sistema di riferimento

### Layer temporaneo

Selezionare **Esporta su GeoPackage** e lasciare vuoto il percorso del file.
Il risultato viene aggiunto al progetto come layer temporaneo in memoria:
**salvarlo esplicitamente** se deve essere conservato oltre la sessione.

### Nuovo layer in GeoPackage

Selezionare **Esporta su GeoPackage** e indicare un file `.gpkg` tramite
**Sfoglia** o nel campo percorso. Il plugin crea il file se necessario e vi
scrive i layer risultanti. Se un layer con lo stesso nome è già presente nel
file, chiede conferma prima di sostituirlo. Nel Modulo A l'eventuale conferma
per particelle e fogli viene richiesta prima della scrittura.

**La sostituzione di un layer omonimo non è un accodamento.** Prima di
confermare, verificare il contenuto del GeoPackage e conservare una copia di
sicurezza quando necessario.

### Aggiornamento di un layer esistente

Caricare prima il layer nel progetto QGIS, selezionare **Aggiorna/Unisci a
layer esistente in QGIS** e scegliere la destinazione. Se la destinazione è
un layer in GeoPackage, caricarlo prima in QGIS e selezionarlo nell'elenco.

La destinazione deve essere valida, scrivibile, con CRS valido e geometria
compatibile; deve consentire l'aggiunta di feature e dei campi mancanti.
Salvare o annullare eventuali modifiche e chiudere la sessione di modifica
prima dell'operazione. Nel Modulo B non è possibile scegliere come
destinazione lo stesso layer sorgente.

Nel Modulo A le destinazioni di particelle e fogli devono essere distinte.
Se si lascia **Nuovo layer fogli (automatico)**, viene creato un layer per i
fogli; quando la destinazione delle particelle è un layer GeoPackage, il nuovo
layer fogli viene scritto nello stesso file. Per altre destinazioni viene
creato un layer temporaneo.

Durante l'aggiornamento il Modulo A confronta i riferimenti già presenti e
ignora quelli duplicati. Il Modulo B verifica riferimenti e geometrie già
presenti e quelli incontrati durante l'elaborazione; per alcuni riferimenti
speciali il confronto usa la geometria. Il risultato dipende dai dati e dai
campi disponibili nella destinazione: verificare sempre il riepilogo.

### CRS e stile

I **nuovi layer** di entrambi i moduli, compresi i fogli, sono riproiettati in
**EPSG:25833 – ETRS89 / UTM zone 33N**. I layer esistenti mantengono il proprio
CRS: le geometrie aggiunte vengono trasformate nel CRS della destinazione.
Il CRS della sorgente deve essere valido. Verificare che il sistema di
riferimento sia appropriato per l'area di lavoro e per gli altri dati del
progetto.

Il plugin tenta di applicare gli stili QML presenti nella cartella `styles`:
uno per le particelle e uno per i fogli. L'applicazione dello stile può
interessare anche un layer esistente scelto come destinazione. Eventuali
problemi di stile sono segnalati nel log di QGIS.

## Cache, rete e annullamento

### Archivi regionali

Gli archivi scaricati sono memorizzati in `NCR/cache_downloads`. Se non è
presente una copia nella cartella corrente, il plugin può usare un archivio
nella precedente posizione `plugins/cache_downloads`.

Il download usa un file temporaneo; prima di sostituire l'archivio controlla
la lunghezza ricevuta quando comunicata dal server e verifica che il file sia
uno ZIP. L'annullamento o il fallimento preservano l'eventuale copia
precedente. La verifica del contenitore ZIP non garantisce da sola che tutti
gli archivi annidati e i GML siano leggibili.

Per interrompere un download premere **Annulla download**. Se si tenta di
chiudere la finestra mentre il download è attivo, il plugin ne richiede
l'annullamento e occorre attendere che termini prima di chiudere.

### Dati dei comuni

All'inizializzazione il plugin tenta di scaricare l'elenco dei comuni da
[comuni_belfiore.json](https://raw.githubusercontent.com/AntonioDiSipio/codici_comuni/refs/heads/main/comuni_belfiore.json).
I dati vengono validati prima di aggiornare
`NCR/cache/comuni_belfiore_cache.json`. Se il download fallisce, viene usata
la cache valida; se anche questa non è disponibile, il plugin avvisa che le
informazioni territoriali possono essere incomplete.

### Annullamento delle estrazioni

- **Lettura filtri e Modulo B**: l'annullamento durante la lettura non salva
  risultati parziali nella destinazione.
- **Modulo A**: è possibile annullare fino all'inizio del salvataggio; una
  volta iniziata la scrittura non è interrompibile.
- In **entrambi i moduli**, un errore del provider durante la scrittura può
  lasciare dati parziali. Verificare le destinazioni prima di riprovare.

## Risoluzione dei problemi

| Situazione | Cosa verificare |
|---|---|
| «Scarica prima la Regione» | L'archivio non è disponibile nella cache: selezionare la regione e scaricarla. |
| Archivio illeggibile o nessun comune | Controllare il messaggio e il log `NCR`; verificare l'archivio e, se necessario, riscaricarlo. |
| Errore o risposta HTTP durante il download | Controllare disponibilità del servizio, connessione, proxy e permessi; riprovare senza cancellare preventivamente una cache utile. |
| Modulo B non selezionabile | Selezionare prima di aprire il plugin un layer vettoriale con il nome richiesto e verificare `INSPIREID_LOCALID`. |
| Nessun risultato | Controllare filtri, riferimenti, dati disponibili e duplicati; esaminare il riepilogo. |
| Destinazione non valida o non scrivibile | Controllare geometria, CRS, permessi, capacità del provider e chiusura della modifica del layer. |
| Informazioni territoriali mancanti | Controllare connessione e cache dei comuni; consultare il log `NCR`. |
| Icona o modifiche non visibili | Ricaricare il plugin o riavviare QGIS; verificare che la cartella si chiami `NCR`. |

I dettagli degli scarti sono disponibili nel riepilogo e, quando previsti,
nel **Pannello messaggi di log** di QGIS, schede `NCR` o `NCR Parser`.

## Verifica con i servizi

Per una verifica completa, provare il Modulo A scaricando una regione ed
estraendo un comune; quindi provare il Modulo B con un layer WFS attivo.
Controllare numero di particelle, presenza dei fogli, attributi, CRS e
posizione delle geometrie. Le prestazioni e la disponibilità possono variare
in base ai servizi e ai dati effettivamente pubblicati.

## Licenza

GNU General Public License v3.0 o successiva (GPL-3.0-or-later); vedere
[LICENSE](LICENSE).

## Esclusione di responsabilità

Il software è fornito «così com'è», senza garanzie. L'utente deve verificare
correttezza, aggiornamento e utilizzo dei risultati presso gli enti
competenti. Le elaborazioni non sostituiscono documentazione ufficiale,
verifiche amministrative o rilievi tecnici di legge.
