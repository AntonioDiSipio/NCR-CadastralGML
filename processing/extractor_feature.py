# NCR/processing/extractor_feature.py

import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from qgis.core import (QgsProject, QgsVectorLayer, QgsFeature, QgsFields, QgsFeatureRequest, QgsFeatureSink,
                     QgsField, QgsMessageLog, Qgis, NULL, QgsVectorFileWriter,
                     QgsCoordinateTransformContext, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                     QgsGeometry, QgsMapLayer, QgsVectorDataProvider)
from qgis.PyQt.QtWidgets import QApplication, QMessageBox, QProgressDialog, QWidget, QHBoxLayout, QProgressBar
from qgis.PyQt.QtCore import Qt, QEvent

try:
    from qgis.PyQt.QtCore import QMetaType
    FIELD_TYPE_STRING = QMetaType.Type.QString
except ImportError:
    from qgis.PyQt.QtCore import QMetaType
    FIELD_TYPE_STRING = QMetaType.Type.QString

from ..core.parser import parse_ncr, is_riga_spuria
from ..core.constants import CRS_OUTPUT, CRS_PER_REGIONE, NOMI_PROVINCE

CAMPO_INPUT = "INSPIREID_LOCALID"
CAMPI_OUTPUT = ["codice_istat", "regione", "provincia", "comune", "sezione", "foglio", "allegato", "sviluppo", "particella"]
CAMPI_DA_ELIMINARE = ["INSPIREID_NAMESPACE", "LABEL", "ADMINISTRATIVEUNIT", "nationalcadastralreference", "NATIONALCADASTRALREFERENCE", "INSPIREID_LOCALID"]

class ProgressDialogNCR(QProgressDialog):
    """Finestra di avanzamento non modale con pulsante Riduci a icona e barra nella status bar di QGIS."""

    def __init__(self, labelText, cancelButtonText, minimum, maximum, parent=None):
        super().__init__(labelText, cancelButtonText, minimum, maximum, parent)
        try:
            self.setWindowModality(Qt.WindowModality.NonModal)
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinimizeButtonHint)
        except AttributeError:
            self.setWindowModality(Qt.NonModal)
            self.setWindowFlags(self.windowFlags() | Qt.WindowMinimizeButtonHint)

        self._status_widget = None
        self._status_bar_prog = None
        self._main_window = parent

    def _crea_status_widget(self):
        if self._status_widget is not None or self._main_window is None:
            return
        status_bar = getattr(self._main_window, "statusBar", lambda: None)()
        if status_bar is None:
            return

        widget = QWidget()
        try:
            widget.setCursor(Qt.CursorShape.PointingHandCursor)
        except AttributeError:
            widget.setCursor(Qt.PointingHandCursor)
        widget.setToolTip("Clicca per riaprire la finestra di avanzamento")
        widget.mousePressEvent = lambda _event: self._ripristina_da_status()

        layout = QHBoxLayout(widget)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(0)

        self._status_bar_prog = QProgressBar()
        self._status_bar_prog.setFixedWidth(120)
        self._status_bar_prog.setFixedHeight(16)
        self._status_bar_prog.setRange(self.minimum(), self.maximum())
        self._status_bar_prog.setValue(self.value())

        try:
            transparent_attr = Qt.WidgetAttribute.WA_TransparentForMouseEvents
        except AttributeError:
            transparent_attr = Qt.WA_TransparentForMouseEvents
        self._status_bar_prog.setAttribute(transparent_attr, True)

        layout.addWidget(self._status_bar_prog)

        status_bar.insertWidget(0, widget)
        self._status_widget = widget

    @staticmethod
    def _tronca_testo(testo, max_len=45):
        testo = (testo or "").replace("\n", " ").strip()
        return testo if len(testo) <= max_len else testo[:max_len - 3] + "..."

    def _rimuovi_status_widget(self):
        if self._status_widget is not None and self._main_window is not None:
            status_bar = getattr(self._main_window, "statusBar", lambda: None)()
            if status_bar is not None:
                status_bar.removeWidget(self._status_widget)
            self._status_widget.deleteLater()
            self._status_widget = None
            self._status_bar_prog = None

    def _ripristina_da_status(self):
        self._rimuovi_status_widget()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event):
        try:
            ev_type = QEvent.Type.WindowStateChange
        except AttributeError:
            ev_type = QEvent.WindowStateChange
        if event.type() == ev_type and self.isMinimized():
            self.hide()
            self._crea_status_widget()
        super().changeEvent(event)

    def setValue(self, value):
        super().setValue(value)
        if self._status_bar_prog is not None:
            self._status_bar_prog.setValue(value)

    def setMaximum(self, maximum):
        super().setMaximum(maximum)
        if self._status_bar_prog is not None:
            self._status_bar_prog.setMaximum(maximum)

    def setLabelText(self, text):
        super().setLabelText(text)

    def closeEvent(self, event):
        self._rimuovi_status_widget()
        super().closeEvent(event)

    def close(self):
        self._rimuovi_status_widget()
        return super().close()

    def reset(self):
        self._rimuovi_status_widget()
        super().reset()


def aggiungi_layer_al_progetto(layer, categoria="Particelle"):
    """Aggiunge il layer al progetto QGIS inserendolo nei sottogruppi Categoria -> Regione -> Provincia."""
    progetto = QgsProject.instance()
    regione = provincia = None
    idx_reg = layer.fields().indexFromName("regione")
    idx_prov = layer.fields().indexFromName("provincia")

    if idx_reg != -1 and idx_prov != -1:
        for feat in layer.getFeatures():
            r = feat[idx_reg]
            p = feat[idx_prov]
            if r and p and r != NULL and p != NULL:
                regione, provincia = str(r).strip(), str(p).strip()
                break

    if not (regione and provincia):
        progetto.addMapLayer(layer)
        return

    progetto.addMapLayer(layer, False)
    root = progetto.layerTreeRoot()
    gruppo_cat = root.findGroup(categoria)
    if gruppo_cat is None:
        gruppo_cat = root.insertGroup(0, categoria) if categoria == "Fogli" else root.addGroup(categoria)
    gruppo_reg = gruppo_cat.findGroup(regione) or gruppo_cat.addGroup(regione)
    nome_provincia = NOMI_PROVINCE.get(provincia.upper(), provincia)
    gruppo_prov = gruppo_reg.findGroup(nome_provincia) or gruppo_reg.addGroup(nome_provincia)
    for nodo_esistente in list(gruppo_prov.findLayers()):
        if nodo_esistente.name() == layer.name():
            progetto.removeMapLayer(nodo_esistente.layerId())
    gruppo_prov.addLayer(layer)


def valida_layer_destinazione(layer, tipo_geometria, nomi_campi):
    if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
        raise ValueError("Il layer di destinazione non è un layer vettoriale valido.")
    if layer.geometryType() != tipo_geometria:
        raise ValueError(f"Il tipo di geometria del layer '{layer.name()}' non è compatibile con la sorgente.")
    if not layer.crs().isValid():
        raise ValueError(f"Il CRS del layer di destinazione '{layer.name()}' non è valido.")
    if layer.isEditable():
        raise ValueError(f"Salvare o annullare le modifiche e chiudere la modifica del layer '{layer.name()}' prima di continuare.")
    if layer.readOnly():
        raise ValueError(f"Il layer di destinazione '{layer.name()}' è in sola lettura.")
    provider = layer.dataProvider()
    if not provider or not provider.capabilities() & QgsVectorDataProvider.Capability.AddFeatures:
        raise ValueError(f"Il layer di destinazione '{layer.name()}' non consente l'aggiunta di feature.")
    mancanti = [nome for nome in nomi_campi if layer.fields().lookupField(nome) == -1]
    if mancanti and not provider.capabilities() & QgsVectorDataProvider.Capability.AddAttributes:
        raise ValueError(f"Il layer di destinazione '{layer.name()}' non consente di aggiungere i campi richiesti: {', '.join(mancanti)}.")

def conferma_sovrascritture(destinazioni, parent=None):
    esistenti = []
    for percorso, nome_layer in destinazioni:
        if not percorso or not os.path.exists(percorso):
            continue
        try:
            uri = Path(percorso).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as connessione:
                risultato = connessione.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name = ? COLLATE NOCASE",
                    (nome_layer,),
                ).fetchone()
        except sqlite3.Error as e:
            raise ValueError(f"Impossibile verificare il GeoPackage '{percorso}': {e}") from e
        if risultato:
            esistenti.append(f"{percorso}: {risultato[0]}")
    if not esistenti:
        return True
    testo = "I seguenti layer esistono già e saranno sostituiti:\n\n" + "\n".join(esistenti)
    testo += "\n\nContinuare?"
    risposta = QMessageBox.question(parent, "Conferma sovrascrittura GeoPackage", testo,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No)
    return risposta == QMessageBox.StandardButton.Yes

def risolvi_crs_output(crs_scelto, crs_sorgente=None, estensione=None, zip_filename=None, transform_context=None):
    """Determina il QgsCoordinateReferenceSystem di output (supporta 'AUTO' per UTM 32N/33N)."""
    if crs_scelto and crs_scelto != "AUTO":
        crs = QgsCoordinateReferenceSystem(crs_scelto)
        if not crs.isValid():
            crs = QgsCoordinateReferenceSystem.fromWkt(crs_scelto)
        if crs.isValid():
            return crs

    if crs_sorgente and crs_sorgente.isValid() and estensione and not estensione.isEmpty():
        try:
            crs_geo = QgsCoordinateReferenceSystem("EPSG:4326")
            ctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
            centro = estensione.center()
            if crs_sorgente != crs_geo:
                ct = QgsCoordinateTransform(crs_sorgente, crs_geo, ctx)
                centro = ct.transform(centro)
            lon = centro.x()
            if -180.0 <= lon <= 180.0:
                return QgsCoordinateReferenceSystem("EPSG:25832" if lon < 12.0 else "EPSG:25833")
        except Exception:
            pass

    if zip_filename:
        nome_reg = os.path.basename(zip_filename).upper().replace(".ZIP", "").replace("-", " ").replace("'", " ")
        for reg, epsg in CRS_PER_REGIONE.items():
            if reg.replace("-", " ").replace("'", " ") == nome_reg:
                return QgsCoordinateReferenceSystem(epsg)

    return QgsCoordinateReferenceSystem(CRS_OUTPUT)


def crea_trasformazione(crs_sorgente, crs_destinazione, transform_context=None):
    if not crs_sorgente.isValid() or not crs_destinazione.isValid():
        raise Exception("Impossibile riproiettare le geometrie: CRS sorgente o destinazione non valido.")
    if crs_sorgente == crs_destinazione:
        return None
    ctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
    return QgsCoordinateTransform(crs_sorgente, crs_destinazione, ctx)

def riproietta_geometria(geometria, trasformazione, riferimento):
    geometria = QgsGeometry(geometria)
    if trasformazione:
        try:
            esito = geometria.transform(trasformazione)
        except Exception as e:
            raise Exception(f"Errore di riproiezione della geometria '{riferimento}': {e}") from e
        if esito != 0:
            raise Exception(f"Errore di riproiezione della geometria '{riferimento}' (codice: {esito}).")
    return geometria

def applica_stile_qml(layer, nomi_stile=None, etichette=True):
    """Applica il file di stile QML forzando Simbologia ed Etichettatura dopo l'aggiunta a QGIS."""
    try:
        base_dir = os.path.dirname(os.path.dirname(__file__))
        # Cerca il file di stile con priorità
        possible_names = nomi_stile or ["stile_particelle.qml", "particelle_style.qml"]
        qml_path = None
        for name in possible_names:
            path = os.path.join(base_dir, "styles", name)
            if os.path.exists(path):
                qml_path = path
                break

        if qml_path:
            categories = QgsMapLayer.StyleCategory.Symbology | QgsMapLayer.StyleCategory.Labeling
            # Applica lo stile. Ignoriamo il valore di ritorno 'res' perché può essere
            # inaffidabile, riportando 'False' anche quando lo stile viene applicato.
            layer.loadNamedStyle(qml_path, categories)
            QgsMessageLog.logMessage(f"Tentativo di applicare lo stile QML da: {qml_path}", "NCR-CadastralGML", Qgis.MessageLevel.Info)
            
            if etichette:
                layer.setLabelsEnabled(True)
            layer.triggerRepaint()
        else:
            QgsMessageLog.logMessage(f"Nessun file di stile QML trovato nella cartella 'styles'. Stile ignorato.", "NCR-CadastralGML", Qgis.MessageLevel.Warning)
    except Exception as e:
        QgsMessageLog.logMessage(f"Errore durante l'applicazione dello stile QML: {str(e)}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)

def ottieni_layer_memoria_esistenti(layer_corrente_id):
    return [lyr for l_id, lyr in QgsProject.instance().mapLayers().items() 
            if l_id != layer_corrente_id and isinstance(lyr, QgsVectorLayer)]

def is_layer_cadastral_parcel(layer):
    if not isinstance(layer, QgsVectorLayer):
        return False
    nome_layer = layer.name().strip().casefold()
    return nome_layer in {"cadastralparcel", "cp:cadastralparcel"}

def aggiungi_features_veloce(provider, features):
    """Inserisce le feature in blocco con FastInsert (evita il recupero degli id, lento su GPKG)."""
    try:
        flag = QgsFeatureSink.Flag.FastInsert
    except AttributeError:
        flag = QgsFeatureSink.FastInsert
    esito = provider.addFeatures(features, flag)
    return esito[0] if isinstance(esito, tuple) else bool(esito)

def leggi_riferimenti_esistenti(layer, nome_campo, con_geometrie=False):
    """Legge i riferimenti già presenti leggendo solo i dati necessari."""
    idx = layer.fields().lookupField(nome_campo)
    riferimenti, geometrie = set(), set()
    richiesta = QgsFeatureRequest()
    if not con_geometrie:
        try:
            richiesta.setFlags(QgsFeatureRequest.Flag.NoGeometry)
        except AttributeError:
            richiesta.setFlags(QgsFeatureRequest.NoGeometry)
    richiesta.setSubsetOfAttributes([idx] if idx != -1 else [])
    for f in layer.getFeatures(richiesta):
        if idx != -1:
            val = f.attribute(idx)
            if val and val != NULL:
                riferimenti.add(str(val).strip().upper())
        if con_geometrie and f.hasGeometry():
            geometrie.add(bytes(f.geometry().asWkb()))
    return riferimenti, geometrie

def formatta_scarti(scarti, limite=500):
    """Elenco testuale 'riferimento: motivo' degli scarti per errore (troncato al limite)."""
    righe = [f"{rif}: {motivo}" for rif, motivo in scarti[:limite]]
    if len(scarti) > limite:
        righe.append(f"... altri {len(scarti) - limite} scarti (vedi il log NCR-CadastralGML)")
    return "\n".join(righe)

def assicura_campi_output(target_layer):
    prov = target_layer.dataProvider()
    campi_esistenti = [f.name().lower() for f in target_layer.fields()]
    campi_da_aggiungere = CAMPI_OUTPUT.copy()
    if "timestamp" not in campi_esistenti:
        campi_da_aggiungere.insert(0, "timestamp") # Aggiungiamo il timestamp se manca
    if "inspireid_localid" not in campi_esistenti:
        campi_da_aggiungere.insert(0, "inspireid_localid")
    nuovi = [QgsField(nome, FIELD_TYPE_STRING) for nome in campi_da_aggiungere if nome.lower() not in campi_esistenti]
    if nuovi:
        if not prov.addAttributes(nuovi):
            raise ValueError(f"Impossibile aggiungere i campi richiesti al layer '{target_layer.name()}'.")
        target_layer.updateFields()

def esegui_estrazione(source_layer, filtri):
    from qgis.utils import iface
    
    if not source_layer or not source_layer.isValid():
        raise Exception("Layer sorgente non valido o non specificato.")

    # Controllo bloccante: il Modulo B deve operare solo sul layer WFS dell'AdE
    if not is_layer_cadastral_parcel(source_layer):
        raise Exception("MODULO B: Selezionare il layer WFS dell'Agenzia delle Entrate (CP:CadastralParcel) prima di avviare l'estrazione.")

    comune_f = filtri.get("comune")
    sezione_f = filtri.get("sezione")
    foglio_f = str(filtri.get("foglio")) if filtri.get("foglio") is not None else None
    allegato_f = filtri.get("allegato")
    sviluppo_f = filtri.get("sviluppo")
    particella_f = filtri.get("particella")
    gpkg_path = filtri.get("gpkg_path")
    target_layer_selezionato = filtri.get("target_layer")
    if target_layer_selezionato and target_layer_selezionato.id() == source_layer.id():
        raise Exception("MODULO B: il layer di destinazione non può coincidere con il layer sorgente.")
    if target_layer_selezionato:
        valida_layer_destinazione(target_layer_selezionato, source_layer.geometryType(),
                                   ["inspireid_localid", "timestamp"] + CAMPI_OUTPUT)

    # --- Inizio Logica Modulo B ---

    # 1. Preparazione del layer temporaneo di staging
    transform_context = QgsProject.instance().transformContext()
    crs_destinazione = (target_layer_selezionato.crs() if target_layer_selezionato
                        else risolvi_crs_output(filtri.get("crs_output"), source_layer.crs(),
                                                source_layer.extent(), transform_context=transform_context))
    trasformazione = crea_trasformazione(source_layer.crs(), crs_destinazione, transform_context)
    geom_type = source_layer.geometryType()
    geom_str = "Polygon"
    if geom_type == Qgis.GeometryType.Point: geom_str = "Point"
    elif geom_type == Qgis.GeometryType.Line: geom_str = "LineString"
    
    temp_mem_layer = QgsVectorLayer(geom_str, "temp_extract", "memory")
    temp_mem_layer.setCrs(crs_destinazione)
    
    campi_sorgente_filtrati = [f for f in source_layer.fields() if f.name() not in CAMPI_DA_ELIMINARE]
    temp_mem_layer.dataProvider().addAttributes(campi_sorgente_filtrati)
    temp_mem_layer.updateFields()

    # Aggiunge il campo inspireid_localid in minuscolo
    temp_mem_layer.dataProvider().addAttributes([QgsField("inspireid_localid", FIELD_TYPE_STRING)])
    # Aggiunge il campo per il timestamp
    temp_mem_layer.dataProvider().addAttributes([QgsField("timestamp", FIELD_TYPE_STRING)])
    temp_mem_layer.updateFields()
    assicura_campi_output(temp_mem_layer)
    mappa_indici_output = {nome: temp_mem_layer.fields().lookupField(nome) for nome in CAMPI_OUTPUT}

    # 2. Controllo duplicati: crea un set di chiavi e geometrie già presenti
    riferimenti_gia_nel_target, geometrie_gia_nel_target = set(), set()
    if target_layer_selezionato:
        riferimenti_gia_nel_target, geometrie_gia_nel_target = leggi_riferimenti_esistenti(
            target_layer_selezionato, CAMPO_INPUT, con_geometrie=True)

    # 3. Ciclo di estrazione e filtraggio
    total = source_layer.featureCount()
    total = total if total > 0 else 0
    progress = ProgressDialogNCR("Modulo B: lettura e filtro delle particelle...", "Annulla", 0, total, iface.mainWindow())
    progress.setWindowTitle("NCR-CadastralGML - Estrazione Catastale")
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    progress.show()

    nuove_features = []
    numero_nuove = 0

    def salva_blocco_staging():
        if nuove_features:
            if not aggiungi_features_veloce(temp_mem_layer.dataProvider(), nuove_features):
                raise RuntimeError("Impossibile salvare le feature nel layer temporaneo di elaborazione.")
            nuove_features.clear()

    timestamp_elaborazione = datetime.now().isoformat(sep=' ', timespec='seconds')
    totale_scartati = 0
    scarti_errore = []
    idx_input_src = source_layer.fields().lookupField(CAMPO_INPUT)

    # Indici dei campi calcolati una sola volta, fuori dal ciclo
    campi_temp = temp_mem_layer.fields()
    mappa_campi_sorgente = [(s.name(), campi_temp.lookupField(s.name())) for s in campi_sorgente_filtrati]
    mappa_campi_sorgente = [(n, i) for n, i in mappa_campi_sorgente if i != -1]
    idx_inspire_out = campi_temp.lookupField("inspireid_localid")
    idx_timestamp_out = campi_temp.lookupField("timestamp")

    annullato = False
    for i, feat in enumerate(source_layer.getFeatures()):
        if i % 200 == 0:
            if total and i >= total:
                total = 0
                progress.setRange(0, 0)
            progress.setLabelText(f"Modulo B: {i} elementi letti...")
            if total:
                progress.setValue(i)
            QApplication.processEvents()
            if progress.wasCanceled():
                annullato = True
                break

        if is_riga_spuria(feat):
            totale_scartati += 1
            scarti_errore.append((str(feat[idx_input_src]) if idx_input_src != -1 else f"fid {feat.id()}", "riga tecnica/spuria"))
            continue

        ref = feat[idx_input_src] if idx_input_src != -1 else None
        ref_clean = str(ref).strip().upper() if ref and ref != NULL else ""
        is_speciale = any(k in ref_clean for k in ["STRADA", "ACQUA", "AREA", "FABBR"])
        if not is_speciale and ref_clean in riferimenti_gia_nel_target:
            totale_scartati += 1; continue

        parsed = parse_ncr(ref)
        if not parsed or not parsed.get('is_valid'):
            totale_scartati += 1
            scarti_errore.append((ref_clean or f"fid {feat.id()}", "riferimento catastale non valido"))
            continue

        if comune_f and parsed.get("comune") != comune_f: totale_scartati += 1; continue
        if sezione_f and parsed.get("sezione") != sezione_f: totale_scartati += 1; continue
        if foglio_f and str(parsed.get("foglio")) != foglio_f: totale_scartati += 1; continue
        if allegato_f and parsed.get("allegato") != allegato_f: totale_scartati += 1; continue
        if sviluppo_f and parsed.get("sviluppo") != sviluppo_f: totale_scartati += 1; continue

        if particella_f:
            p_dig = str(particella_f).lstrip('0').upper()
            p_eff = str(parsed.get("particella", "")).upper()
            if p_eff != p_dig: totale_scartati += 1; continue

        try:
            geometria = (riproietta_geometria(feat.geometry(), trasformazione, ref_clean or f"fid {feat.id()}")
                         if feat.hasGeometry() else None)
        except Exception:
            progress.close()
            raise
        geom_wkt = bytes(geometria.asWkb()) if geometria else b""

        if geom_wkt and geom_wkt in geometrie_gia_nel_target:
            totale_scartati += 1; continue

        nuova_feat = QgsFeature()
        nuova_feat.setFields(campi_temp)
        if geometria: nuova_feat.setGeometry(geometria)

        for nome_s, d_idx in mappa_campi_sorgente:
            nuova_feat.setAttribute(d_idx, feat.attribute(nome_s))
        
        nuova_feat.setAttribute(idx_inspire_out, ref)
        nuova_feat.setAttribute(idx_timestamp_out, timestamp_elaborazione)

        for campo_nome, valore in parsed.items():
            if campo_nome in CAMPI_OUTPUT:
                d_idx = mappa_indici_output.get(campo_nome, -1)
                if d_idx != -1: nuova_feat.setAttribute(d_idx, str(valore) if valore is not None else NULL)

        nuove_features.append(nuova_feat)
        numero_nuove += 1
        if len(nuove_features) >= 1000:
            try:
                salva_blocco_staging()
            except Exception:
                progress.close()
                raise
        if ref_clean: riferimenti_gia_nel_target.add(ref_clean)
        if geom_wkt: geometrie_gia_nel_target.add(geom_wkt)

    QApplication.processEvents()
    annullato = annullato or progress.wasCanceled()
    progress.close()
    if annullato:
        iface.messageBar().pushMessage("NCR-CadastralGML", "Operazione annullata dall'utente. Nessun dato salvato.",
                                       Qgis.MessageLevel.Warning, 5)
        return

    def mostra_risultato(titolo, testo):
        if scarti_errore:
            QgsMessageLog.logMessage("Scartati per errore:\n" + "\n".join(f"{r}: {m}" for r, m in scarti_errore), "NCR-CadastralGML", Qgis.MessageLevel.Warning)
        box = QMessageBox(QMessageBox.Icon.Information, titolo, testo + f"\nScartati per errore: {len(scarti_errore)}", parent=iface.mainWindow())
        if scarti_errore:
            box.setDetailedText(formatta_scarti(scarti_errore))
        box.exec()

    if not numero_nuove:
        mostra_risultato("Risultato", f"Nessuna nuova particella trovata con i filtri impostati.\nScartati/Duplicati: {totale_scartati}")
        return

    salva_blocco_staging()
    temp_mem_layer.updateExtents()

    # 4. Gestione dell'output finale
    parti_nome = []
    if comune_f: parti_nome.append(str(comune_f))
    if foglio_f: parti_nome.append(f"foglio {foglio_f}")
    if particella_f: parti_nome.append(f"particella {particella_f}")
    nome_layer_dinamico = "-".join(parti_nome) if parti_nome else "Estratto Catastale"

    # CASO 1: AGGIORNAMENTO LAYER ESISTENTE IN QGIS
    if target_layer_selezionato:
        assicura_campi_output(target_layer_selezionato)
        
        features_allineate = []
        campi_dest = target_layer_selezionato.fields()
        mappa_dest = [(c.name(), campi_dest.lookupField(c.name())) for c in temp_mem_layer.fields()]
        mappa_dest = [(n, i) for n, i in mappa_dest if i != -1]
        for nf in temp_mem_layer.getFeatures():
            feat_dest = QgsFeature(campi_dest)
            if nf.hasGeometry(): feat_dest.setGeometry(nf.geometry())
            for nome_c, idx_d in mappa_dest:
                feat_dest.setAttribute(idx_d, nf.attribute(nome_c))
            features_allineate.append(feat_dest)
            if len(features_allineate) >= 2000:
                if not aggiungi_features_veloce(target_layer_selezionato.dataProvider(), features_allineate):
                    raise Exception("Errore durante l'aggiunta delle feature al layer di destinazione; "
                                    "potrebbero essere presenti dati parziali.")
                features_allineate.clear()

        if features_allineate and not aggiungi_features_veloce(target_layer_selezionato.dataProvider(), features_allineate):
            raise Exception("Errore durante l'aggiunta delle feature al layer di destinazione; "
                            "potrebbero essere presenti dati parziali.")
        target_layer_selezionato.updateExtents()
        applica_stile_qml(target_layer_selezionato)
        dest_layer = target_layer_selezionato

    # CASO 2: SALVATAGGIO SU FILE GEOPACKAGE
    elif gpkg_path:
        if not conferma_sovrascritture([(gpkg_path, nome_layer_dinamico)], iface.mainWindow()):
            iface.messageBar().pushMessage("NCR-CadastralGML", "Operazione annullata dall'utente. Nessun dato salvato.",
                                           Qgis.MessageLevel.Warning, 5)
            return
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = nome_layer_dinamico
        # Se il file non esiste, lo creiamo. Se esiste, sovrascriviamo il layer al suo interno.
        if not os.path.exists(gpkg_path):
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
        else:
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer

        # La funzione restituisce una tupla, il codice di errore è il primo elemento.
        result_tuple = QgsVectorFileWriter.writeAsVectorFormatV3(temp_mem_layer, gpkg_path, transform_context, options)
        error_code = result_tuple[0]
        if error_code != QgsVectorFileWriter.WriterError.NoError:
            raise Exception(f"Errore nella scrittura del file GeoPackage (codice: {error_code}). Dettagli: {result_tuple[1]}")

        dest_layer = QgsVectorLayer(f"{gpkg_path}|layername={nome_layer_dinamico}", nome_layer_dinamico, "ogr")
        applica_stile_qml(dest_layer)
        aggiungi_layer_al_progetto(dest_layer)

    # CASO 3: LAYER IN MEMORIA TEMPORANEO
    else:
        temp_mem_layer.setName(nome_layer_dinamico)
        applica_stile_qml(temp_mem_layer)
        aggiungi_layer_al_progetto(temp_mem_layer)
        dest_layer = temp_mem_layer

    mostra_risultato(
        "Completato",
        f"Elaborazione Modulo B completata con successo!\n"
        f"Layer: '{dest_layer.name()}'\n"
        f"Particelle aggiunte: {numero_nuove}\n"
        f"Scartati/Duplicati: {totale_scartati}"
    )