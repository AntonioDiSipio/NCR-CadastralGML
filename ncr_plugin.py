# NCR/ncr_plugin.py

import os
from qgis.PyQt.QtWidgets import QMessageBox
from qgis.PyQt.QtGui import QAction, QIcon # noqa
from qgis.core import (
    Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsMessageLog, QgsProject, QgsVectorLayer, QgsFeatureRequest, QgsTask, NULL,
)
from qgis.utils import iface

from .core.parser import parse_ncr, is_riga_spuria
from .core.belfiore import MAPPA_COMUNI
from .gui.dialog_filtro import DialogFiltroCatastoAvanzato, indice_comuni_zip
from .processing.extractor_feature import (ottieni_layer_memoria_esistenti, esegui_estrazione, formatta_scarti,
                                           applica_stile_qml, aggiungi_layer_al_progetto)
from .processing.extractor_gml import (assicura_download_regione, costruisci_layer_da_zip_regionale,
                                       crea_progress, aggiorna_progress, ProcessoAnnullato)
from .processing.extractor_taf_dis import esegui_estrazione_taf_dis

def leggi_record_filtri(source_layer, progress=None):
    aggiorna_progress(progress, "Lettura dei filtri del layer selezionato...", None, 0)
    idx_inp = source_layer.fields().lookupField("INSPIREID_LOCALID")
    if idx_inp == -1:
        raise ValueError("Il layer selezionato non contiene il campo INSPIREID_LOCALID.")
    richiesta = QgsFeatureRequest()
    try:
        richiesta.setFlags(QgsFeatureRequest.Flag.NoGeometry)
    except AttributeError:
        richiesta.setFlags(QgsFeatureRequest.NoGeometry)
    record = []
    for i, feat in enumerate(source_layer.getFeatures(richiesta)):
        if i and i % 200 == 0:
            aggiorna_progress(progress, f"Lettura filtri: {i} elementi esaminati...", None, 0)
        if is_riga_spuria(feat):
            continue
        parsed = parse_ncr(feat[idx_inp])
        if parsed and parsed.get("is_valid"):
            record.append(parsed)
    aggiorna_progress(progress, "Lettura dei filtri completata.", None, 0)
    return record

class _SubProgressTask:
    """Adapter di avanzamento per mappare un singolo comune nell'intervallo del task padre."""

    def __init__(self, parent_task, idx, total):
        self._parent = parent_task
        self._start = (idx / total) * 100.0
        self._span = (1.0 / total) * 100.0

    def isCanceled(self):
        return self._parent.isCanceled()

    def setProgress(self, value):
        self._parent.setProgress(self._start + (max(0.0, min(100.0, value)) / 100.0) * self._span)


class EstrazioneNCRTask(QgsTask):
    """Task in background per il Modulo A (zero blocchi UI/mouse)."""

    def __init__(self, plugin, descrizione, zip_filename, codice_comune, nome_layer,
                 gpkg_path, target_layer, target_layer_fogli, provincia, crs_output=None):
        super().__init__(descrizione, QgsTask.Flag.CanCancel)
        self.plugin = plugin
        self.zip_filename = zip_filename
        self.codice_comune = codice_comune
        self.nome_layer = nome_layer
        self.gpkg_path = gpkg_path
        self.target_layer = target_layer
        self.target_layer_fogli = target_layer_fogli
        self.provincia = provincia
        self.crs_output = crs_output
        # Cattura il transformContext nel main thread per uso thread-safe in run()
        self.transform_context = QgsProject.instance().transformContext()
        # Pre-inizializza i CRS comuni nella cache sul main thread (evita race condition su QGIS 4)
        self._precarica_crs_cache(crs_output)
        self.report = None
        self.annullato = False
        self.errore = None
        self.traceback_str = None

    @staticmethod
    def _precarica_crs_cache(crs_extra=None):
        authids = ["EPSG:6706", "EPSG:4326", "EPSG:3857", "EPSG:25832", "EPSG:25833"]
        if crs_extra and crs_extra != "AUTO" and crs_extra not in authids:
            c_extra = QgsCoordinateReferenceSystem(crs_extra)
            if not c_extra.isValid():
                c_extra = QgsCoordinateReferenceSystem.fromWkt(crs_extra)
            if c_extra.isValid() and c_extra.authid():
                authids.append(c_extra.authid())
        corrotto = any(not QgsCoordinateReferenceSystem(a).toWkt() for a in authids)
        if corrotto:
            QgsCoordinateReferenceSystem.invalidateCache()
            QgsCoordinateTransform.invalidateCache()
            for a in authids:
                QgsCoordinateReferenceSystem(a).toWkt()

    def run(self):
        import traceback
        try:
            file_zip_regione = assicura_download_regione(self.zip_filename, self)
            if self.codice_comune == "ALL":
                indice = indice_comuni_zip(file_zip_regione, self.provincia)
                comuni_da_estrarre = sorted(
                    {c for p_code, lista in indice.items()
                     if not self.provincia or self.provincia == "ALL" or p_code == self.provincia
                     for c in lista},
                    key=lambda x: x[0]
                )
                if not comuni_da_estrarre:
                    raise Exception("Nessun comune trovato per la selezione corrente.")
                self.report = {
                    "file_gml": 0, "lette": 0, "senza_riferimento": 0, "non_valide": 0,
                    "fogli_mappa": 0, "fogli_non_validi": 0, "valide": 0, "duplicate": 0,
                    "aggiunte": 0, "layer_totale": None, "scarti": [],
                    "fogli_aggiunti": 0, "fogli_duplicati": 0,
                    "layers_da_aggiungere": [], "stili_da_applicare": [],
                }
                tot_comuni = len(comuni_da_estrarre)
                for idx, (label_c, cod_c) in enumerate(comuni_da_estrarre):
                    if self.isCanceled():
                        raise ProcessoAnnullato()
                    nome_p = label_c.split('(')[0].strip() if '(' in label_c else label_c
                    nome_l = f"{cod_c} - {nome_p}"
                    sub_progress = _SubProgressTask(self, idx, tot_comuni)
                    _, rep_c = costruisci_layer_da_zip_regionale(
                        file_zip_regione, cod_c, nome_l, self.gpkg_path,
                        self.target_layer, self.target_layer_fogli,
                        sub_progress, provincia=self.provincia, conferma_gia_chiesta=True,
                        aggiungi_al_progetto=False,
                        crs_output_authid=self.crs_output,
                        transform_context=self.transform_context
                    )
                    for k in ("file_gml", "lette", "senza_riferimento", "non_valide",
                              "fogli_mappa", "fogli_non_validi", "valide", "duplicate",
                              "aggiunte", "fogli_aggiunti", "fogli_duplicati"):
                        self.report[k] += rep_c.get(k, 0)
                    self.report["scarti"].extend(rep_c.get("scarti", []))
                    self.report["layers_da_aggiungere"].extend(rep_c.get("layers_da_aggiungere", []))
                    self.report["stili_da_applicare"].extend(rep_c.get("stili_da_applicare", []))
                    self.setProgress(((idx + 1) / tot_comuni) * 100.0)
                self.nome_layer = f"{tot_comuni} comuni ({self.nome_layer})"
            else:
                _, self.report = costruisci_layer_da_zip_regionale(
                    file_zip_regione, self.codice_comune, self.nome_layer, self.gpkg_path,
                    self.target_layer, self.target_layer_fogli,
                    self, provincia=self.provincia, conferma_gia_chiesta=True,
                    aggiungi_al_progetto=False,
                    crs_output_authid=self.crs_output,
                    transform_context=self.transform_context
                )
            return True
        except ProcessoAnnullato:
            self.annullato = True
            return False
        except Exception as e:
            self.errore = str(e)
            self.traceback_str = traceback.format_exc()
            return False

    def finished(self, result):
        if self in self.plugin._active_tasks:
            self.plugin._active_tasks.remove(self)
        if self.annullato:
            self.plugin.iface.messageBar().pushMessage(
                "NCR-CadastralGML", "Operazione annullata prima del salvataggio. Nessun dato salvato.",
                Qgis.MessageLevel.Warning, 8)
            return
        if not result:
            messaggio_errore = f"Si è verificato un errore: {self.errore}"
            QgsMessageLog.logMessage(f"{messaggio_errore}\n{self.traceback_str}", "NCR-CadastralGML", Qgis.MessageLevel.Critical)
            QMessageBox.critical(self.plugin.iface.mainWindow(), "Errore Plugin NCR-CadastralGML", messaggio_errore)
            return

        for layer, nomi_stile, etichette in self.report.get("stili_da_applicare", []):
            applica_stile_qml(layer, nomi_stile, etichette)
        for layer, nomi_stile, etichette, categoria in self.report.get("layers_da_aggiungere", []):
            # Verifica che il CRS del layer non abbia WKT vuoto in cache
            auth = layer.crs().authid()
            if auth and not layer.crs().toWkt():
                QgsCoordinateReferenceSystem.invalidateCache()
                QgsCoordinateTransform.invalidateCache()
                layer.setCrs(QgsCoordinateReferenceSystem(auth))
            applica_stile_qml(layer, nomi_stile, etichette)
            aggiungi_layer_al_progetto(layer, categoria=categoria)

        self.plugin._mostra_riepilogo_modulo_a(self.report, self.nome_layer, self.target_layer, self.target_layer_fogli)


class NCRPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self._active_tasks = []

    def initGui(self):
        icon_path = os.path.join(os.path.dirname(__file__), 'icon.png')
        self.action = QAction(QIcon(icon_path), "Estrai dati catastali NCR-CadastralGML", self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu("NCR-CadastralGML", self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        self.iface.removePluginMenu("NCR-CadastralGML", self.action)
        self.iface.removeToolBarIcon(self.action)

    def run(self):
        try:
            if not MAPPA_COMUNI:
                self.iface.messageBar().pushMessage(
                    "NCR-CadastralGML", "Dati dei comuni non disponibili: alcuni attributi territoriali potrebbero mancare. "
                    "Verificare la connessione e il log NCR-CadastralGML.", Qgis.MessageLevel.Warning, 10)
            # Nessuna esclusione: nel Modulo A anche il layer attivo può essere una destinazione valida
            layers_target = ottieni_layer_memoria_esistenti("")
            dialog = DialogFiltroCatastoAvanzato([], layers_target, self.iface.mainWindow(), leggi_record_filtri)
            
            if dialog.exec() == 1:
                sorgente_info = dialog.get_sorgente_info()
                filtri = dialog.get_filtri()

                if sorgente_info["tipo"] == "MODULO_A":
                    zip_filename = sorgente_info["zip_filename"]
                    codice_comune = sorgente_info["codice_comune"]
                    nome_layer = sorgente_info.get("nome_layer")

                    if not codice_comune or "---" in str(codice_comune):
                        raise Exception("Selezionare un Comune valido per il Modulo A!")

                    gpkg_path = filtri.get("gpkg_path")
                    target_layer = filtri.get("target_layer")
                    target_layer_fogli = filtri.get("target_layer_fogli")
                    if gpkg_path and os.path.exists(gpkg_path):
                        risp = QMessageBox.question(
                            self.iface.mainWindow(),
                            "Conferma sovrascrittura GeoPackage",
                            f"Il file GeoPackage esiste già:\n{gpkg_path}\n\n"
                            "Eventuali layer già presenti verranno sostituiti. Continuare?",
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                            QMessageBox.StandardButton.No
                        )
                        if risp != QMessageBox.StandardButton.Yes:
                            self.iface.messageBar().pushMessage(
                                "NCR-CadastralGML", "Operazione annullata prima del salvataggio. Nessun dato salvato.",
                                Qgis.MessageLevel.Warning, 8)
                            return

                    task = EstrazioneNCRTask(
                        self, f"NCR-CadastralGML - Estrazione {nome_layer}", zip_filename, codice_comune,
                        nome_layer, gpkg_path, target_layer, target_layer_fogli,
                        sorgente_info.get("provincia"),
                        crs_output=filtri.get("crs_output")
                    )
                    self._active_tasks.append(task)
                    QgsApplication.taskManager().addTask(task)
                    self.iface.messageBar().pushMessage(
                        "NCR-CadastralGML", f"Estrazione '{nome_layer}' avviata in background.", Qgis.MessageLevel.Info, 5)
                    return

                elif sorgente_info["tipo"] == "MODULO_B":
                    # MODULO B: Lavora sul layer attivo.
                    active_layer = self.iface.activeLayer()
                    if not active_layer or not isinstance(active_layer, QgsVectorLayer):
                        raise Exception("MODULO B: Nessun layer vettoriale/WFS selezionato in QGIS. Selezionare prima il layer attivo a schermo.")
                    esegui_estrazione(active_layer, filtri)

                elif sorgente_info["tipo"] == "MODULO_C":
                    esegui_estrazione_taf_dis(
                        taf_path=sorgente_info.get("taf_path", ""),
                        dis_path=sorgente_info.get("dis_path", ""),
                        cassini_id=sorgente_info.get("cassini_id", 14),
                        crs_output_authid=filtri.get("crs_output") or "AUTO",
                        gpkg_path=filtri.get("gpkg_path") or "",
                        comune_belfiore=sorgente_info.get("comune_belfiore", ""),
                    )

        except Exception as e:
            import traceback
            messaggio_errore = f"Si è verificato un errore: {str(e)}"
            QgsMessageLog.logMessage(f"{messaggio_errore}\n{traceback.format_exc()}", "NCR-CadastralGML", Qgis.MessageLevel.Critical)
            QMessageBox.critical(self.iface.mainWindow(), "Errore Plugin NCR-CadastralGML", messaggio_errore)

    def _mostra_riepilogo_modulo_a(self, report, nome_layer, target_layer, target_layer_fogli):
        if target_layer:
            intestazione = f"Aggiornamento del layer '{target_layer.name()}' completato."
        else:
            intestazione = f"Layer '{nome_layer}' creato con successo."
        righe = [
            intestazione,
            "",
            f"File GML elaborati: {report['file_gml']}",
            f"Particelle lette: {report['lette']}",
            f"Scartate (senza riferimento): {report['senza_riferimento']}",
            f"Perimetri fogli di mappa trovati: {report['fogli_mappa']}",
            f"Fogli scartati (riferimento non valido): {report['fogli_non_validi']}",
            f"Scartate (riferimento non valido): {report['non_valide']}",
            f"Valide: {report['valide']}",
        ]
        if target_layer:
            righe.append(f"Già presenti (ignorate): {report['duplicate']}")
        righe.append(f"Aggiunte: {report['aggiunte']}")
        if report.get("layer_fogli"):
            righe.append("")
            righe.append(f"Fogli di mappa - layer '{report['layer_fogli']}'")
            if target_layer_fogli:
                righe.append(f"Già presenti (ignorati): {report['fogli_duplicati']}")
            righe.append(f"Aggiunti: {report['fogli_aggiunti']}")
            righe.append(f"Totale nel layer fogli: {report['fogli_totale']}")
            righe.append("")
        righe.append(f"Scartate per errore: {len(report['scarti'])}")
        if report.get("layer_totale") is not None:
            righe.append(f"Totale nel layer di destinazione: {report['layer_totale']}")
        messaggio = "\n".join(righe)
        if report["scarti"]:
            QgsMessageLog.logMessage(
                "Scartate per errore:\n" + "\n".join(f"{r}: {m}" for r, m in report["scarti"]),
                "NCR-CadastralGML", Qgis.MessageLevel.Warning)
        QgsMessageLog.logMessage(messaggio, "NCR-CadastralGML", Qgis.MessageLevel.Info)
        box = QMessageBox(QMessageBox.Icon.Information, "Modulo A Completato", messaggio, parent=self.iface.mainWindow())
        if report["scarti"]:
            box.setDetailedText(formatta_scarti(report["scarti"]))
        box.exec()