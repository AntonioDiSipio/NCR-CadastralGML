# NCR/gui/dialog_filtro.py

import os
import zipfile 
from qgis.PyQt.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QCompleter, QCheckBox,
                             QComboBox, QLineEdit, QPushButton, QFormLayout, QTabWidget, QWidget,
                             QRadioButton, QFileDialog, QGroupBox, QLabel, QMessageBox, QButtonGroup, QProgressBar)
from qgis.PyQt.QtCore import Qt
from qgis.core import QgsMessageLog, Qgis, QgsApplication, QgsTask, QgsCoordinateReferenceSystem
from qgis.gui import QgsProjectionSelectionWidget
from qgis.utils import iface

from ..core.constants import DATASETS_REGIONI, BASE_URL_AE, CRS_OUTPUT
from ..core.belfiore import MAPPA_COMUNI, MAPPA_PROVINCIA
from ..core.taf_dis import (
    CASSINI_CENTERS, carica_province_ade, scarica_taf_dis_ade,
    suggerisci_centro_cassini, trova_file_cache_provincia,
)
from ..core.archivi import apri_zip_annidato
from ..core.downloader import DownloadTask, get_cache_dir, percorso_cache_regione
from ..processing.extractor_feature import is_layer_cadastral_parcel
from ..processing.extractor_gml import crea_progress, ProcessoAnnullato

_indici_comuni = {}

def indice_comuni_zip(zip_path, provincia=None):
    percorso = os.path.normcase(os.path.abspath(zip_path))
    stat = os.stat(zip_path)
    with zipfile.ZipFile(zip_path, "r") as main_zip:
        province_zips = [info for info in main_zip.infolist() if info.filename.lower().endswith(".zip")]
        firma = (stat.st_size, stat.st_mtime_ns,
                 tuple((info.filename, info.CRC, info.file_size, info.compress_size) for info in province_zips))
        precedente = _indici_comuni.get(percorso)
        comuni_per_provincia = precedente[1].copy() if precedente and precedente[0] == firma else {}

        da_aggiungere = {}
        for info in province_zips:
            prov_code = os.path.basename(info.filename)[:-4].upper()
            if provincia and provincia != "ALL" and prov_code != provincia:
                continue
            if prov_code in comuni_per_provincia:
                continue
            comuni = da_aggiungere.setdefault(prov_code, set())
            with apri_zip_annidato(main_zip, info) as prov_zip:
                for comune_file in prov_zip.namelist():
                    if comune_file.lower().endswith(".zip"):
                        nome_clean = os.path.basename(comune_file).replace(".zip", "").replace(".ZIP", "")
                        parti = nome_clean.split("_")
                        codice_belfiore = parti[0] if len(parti[0]) == 4 else nome_clean
                        nome_comune = " ".join(parti[1:]) if len(parti) > 1 else nome_clean
                        label = f"{nome_comune} ({codice_belfiore})" if len(parti) > 1 else nome_clean
                        comuni.add((label, codice_belfiore))
        stat_finale = os.stat(zip_path)
        if (stat.st_size, stat.st_mtime_ns) != (stat_finale.st_size, stat_finale.st_mtime_ns):
            raise OSError(f"L'archivio regionale è cambiato durante la lettura: {zip_path}")
    comuni_per_provincia.update(da_aggiungere)
    _indici_comuni[percorso] = (firma, comuni_per_provincia)
    return comuni_per_provincia

class DialogFiltroCatastoAvanzato(QDialog):
    def __init__(self, record_estratta, layer_destinazione_disponibili, parent=None, carica_record=None):
        super().__init__(parent)
        self.setWindowTitle("NCR-CadastralGML - Selezione e Filtro Particelle Catastali")
        self.resize(650, 580)
        self.setStyleSheet("""
            QDialog {
                background-color: #f8fafc;
            }
            QTabWidget::pane {
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                background-color: #ffffff;
                padding: 6px;
            }
            QTabBar::tab {
                background-color: #e2e8f0;
                color: #334155;
                padding: 8px 14px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: 600;
            }
            QTabBar::tab:selected {
                background-color: #ffffff;
                color: #1b4965;
                border: 1px solid #cbd5e1;
                border-bottom: 2px solid #1b4965;
            }
            QTabBar::tab:hover:!selected {
                background-color: #f1f5f9;
            }
            QGroupBox {
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 10px;
                background-color: #ffffff;
                font-weight: 600;
                color: #1e293b;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
            }
            QLineEdit {
                padding: 5px 8px;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                background-color: #ffffff;
            }
            QLineEdit:focus {
                border: 1px solid #1b4965;
            }
            QPushButton {
                padding: 6px 12px;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                background-color: #ffffff;
                color: #1e293b;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
            }
            QPushButton#btnPrimary {
                background-color: #1b4965;
                color: #ffffff;
                border: none;
                padding: 8px 18px;
                font-weight: 700;
            }
            QPushButton#btnPrimary:hover {
                background-color: #266085;
            }
        """)
        
        self.records = record_estratta
        self.carica_record = carica_record
        self.layer_destinazione_disponibili = layer_destinazione_disponibili
        
        layout = QVBoxLayout()
        layout.setSpacing(10)
        layout.setContentsMargins(14, 14, 14, 14)

        # Banner procedura guidata
        self.label_guida = QLabel()
        self.label_guida.setWordWrap(True)
        self.label_guida.setStyleSheet(
            "QLabel { background-color: #eef5fc; border: 1px solid #b8d4f0; "
            "border-radius: 4px; padding: 8px; color: #163a5f; font-weight: 500; }"
        )
        layout.addWidget(self.label_guida)

        # Raggruppa i radio button per renderli mutuamente esclusivi
        self.sorgente_button_group = QButtonGroup(self)
        self.sorgente_button_group.setExclusive(True)
        self.download_task = None


        self.tabs_moduli = QTabWidget()
        tab_a = QWidget()
        layout_sorgente = QVBoxLayout(tab_a)

        self.radio_modulo_a = QRadioButton("Modulo A: Download Bulk da Agenzia delle Entrate (Regione -> Comune)")
        self.radio_modulo_a.setChecked(True)

        form_mod_a = QFormLayout()
        
        # Layout riga Regione + Pulsante Download
        regione_layout = QHBoxLayout()
        self.combo_regione = QComboBox()
        for nome_display, zip_filename in DATASETS_REGIONI.items():
            self.combo_regione.addItem(nome_display, zip_filename)
            
        self.btn_download_regione = QPushButton("⬇️ Scarica Regione")
        self.btn_download_regione.clicked.connect(self.avvia_download_regione)
        self.btn_svuota_cache = QPushButton("🗑️ Svuota Cache")
        self.btn_svuota_cache.setToolTip("Elimina gli archivi ZIP regionali scaricati in cache")
        self.btn_svuota_cache.clicked.connect(self.svuota_cache_downloads)
        regione_layout.addWidget(self.combo_regione)
        regione_layout.addWidget(self.btn_download_regione)
        regione_layout.addWidget(self.btn_svuota_cache)

        self.combo_provincia = QComboBox()
        self.combo_comune_bulk = QComboBox()
        # Rende il QComboBox ricercabile
        self.combo_comune_bulk.setEditable(True)
        self.combo_comune_bulk.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completer = QCompleter()
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.combo_comune_bulk.setCompleter(completer)

        form_mod_a.addRow("1. Seleziona Regione:", regione_layout)
        self.stato_download = QLabel()
        self.stato_download.setWordWrap(True)
        self.stato_download.hide()
        self.progresso_download = QProgressBar()
        self.progresso_download.hide()
        self.btn_annulla_download = QPushButton("Annulla download")
        self.btn_annulla_download.clicked.connect(self.annulla_download_regione)
        self.btn_annulla_download.hide()
        progresso_layout = QHBoxLayout()
        progresso_layout.addWidget(self.progresso_download)
        progresso_layout.addWidget(self.btn_annulla_download)
        form_mod_a.addRow(self.stato_download)
        form_mod_a.addRow(progresso_layout)
        form_mod_a.addRow("2. Provincia:", self.combo_provincia)
        form_mod_a.addRow("3. Comune da estrarre:", self.combo_comune_bulk)

        layout_sorgente.addWidget(self.radio_modulo_a)
        layout_sorgente.addLayout(form_mod_a)
        self.sorgente_button_group.addButton(self.radio_modulo_a)
        self.tabs_moduli.addTab(tab_a, "Modulo A: GML Regionale")

        self.radio_modulo_a.toggled.connect(self.gestisci_toggle_sorgente)

        # =====================================================================
        # === SEZIONE 2: FILTRI CATASTALI DI DETTAGLIO ===
        # =====================================================================
        tab_b = QWidget()
        form_filtri = QFormLayout(tab_b)
        
        self.combo_comune = QComboBox()
        self.combo_sezione = QComboBox()
        self.combo_foglio = QComboBox()
        self.combo_allegato = QComboBox()
        self.combo_sviluppo = QComboBox()
        self.input_particella = QLineEdit()
        self.input_particella.setPlaceholderText("Es. 101 (vuoto per tutte)")

        self.radio_modulo_b = QRadioButton("Modulo B: Usa Layer vettoriale attivo in QGIS (WFS/Canvas)")
        form_filtri.addRow(self.radio_modulo_b)
        self.sorgente_button_group.addButton(self.radio_modulo_b)
        form_filtri.addRow("Comune (Filtro):", self.combo_comune)
        form_filtri.addRow("Sezione:", self.combo_sezione)
        form_filtri.addRow("Foglio:", self.combo_foglio)
        form_filtri.addRow("Allegato:", self.combo_allegato)
        form_filtri.addRow("Sviluppo:", self.combo_sviluppo)
        form_filtri.addRow("Particella:", self.input_particella)

        self.tabs_moduli.addTab(tab_b, "Modulo B: Layer Attivo")

        self.radio_modulo_b.toggled.connect(self.gestisci_toggle_sorgente)

        # =====================================================================
        # === SEZIONE 2B: MODULO C (TAF / DIS) ===
        # =====================================================================
        tab_c = QWidget()
        form_taf = QFormLayout(tab_c)
        self.radio_modulo_c = QRadioButton("Modulo C: Importa file TAF / DIS locali")
        self.sorgente_button_group.addButton(self.radio_modulo_c)
        self.radio_modulo_c.toggled.connect(self.gestisci_toggle_sorgente)

        taf_layout = QHBoxLayout()
        self.input_taf_path = QLineEdit()
        self.input_taf_path.setPlaceholderText("Seleziona file .TAF...")
        self.btn_browse_taf = QPushButton("Sfoglia...")
        self.btn_browse_taf.clicked.connect(self._seleziona_file_taf)
        taf_layout.addWidget(self.input_taf_path)
        taf_layout.addWidget(self.btn_browse_taf)

        dis_layout = QHBoxLayout()
        self.input_dis_path = QLineEdit()
        self.input_dis_path.setPlaceholderText("Opzionale: file .DIS...")
        self.btn_browse_dis = QPushButton("Sfoglia...")
        self.btn_browse_dis.clicked.connect(self._seleziona_file_dis)
        dis_layout.addWidget(self.input_dis_path)
        dis_layout.addWidget(self.btn_browse_dis)

        self.combo_cassini = QComboBox()
        for cid, (clabel, _) in sorted(CASSINI_CENTERS.items()):
            self.combo_cassini.addItem(clabel, cid)
        idx_14 = self.combo_cassini.findData(14)
        if idx_14 >= 0:
            self.combo_cassini.setCurrentIndex(idx_14)

        ade_layout = QHBoxLayout()
        self.combo_regione_ade = QComboBox()
        self.combo_prov_ade = QComboBox()
        self._province_ade_data = []
        try:
            self._province_ade_data = carica_province_ade()
            regioni_ade = sorted({p.get("regione", "") for p in self._province_ade_data if p.get("regione")})
            for reg in regioni_ade:
                self.combo_regione_ade.addItem(reg, reg)
        except Exception:
            self.combo_regione_ade.addItem("Catalogo non disponibile", None)
        self.combo_regione_ade.currentIndexChanged.connect(self._aggiorna_province_ade)
        self.combo_prov_ade.currentIndexChanged.connect(self._on_prov_ade_changed)
        self.btn_scarica_taf_ade = QPushButton("⬇️ Scarica TAF/DIS da AdE")
        self.btn_scarica_taf_ade.clicked.connect(self._scarica_taf_dis_da_ade)
        ade_layout.addWidget(self.combo_regione_ade, 1)
        ade_layout.addWidget(self.combo_prov_ade, 1)
        ade_layout.addWidget(self.btn_scarica_taf_ade)

        self.combo_comune_taf = QComboBox()
        self.combo_comune_taf.setEditable(True)
        self.combo_comune_taf.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completer_taf = QCompleter()
        completer_taf.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer_taf.setFilterMode(Qt.MatchFlag.MatchContains)
        completer_taf.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.combo_comune_taf.setCompleter(completer_taf)

        form_taf.addRow(self.radio_modulo_c)
        form_taf.addRow("Scarica da AdE (Regione / Prov.):", ade_layout)
        form_taf.addRow("File TAF (o ZIP):", taf_layout)
        form_taf.addRow("File DIS (opz.):", dis_layout)
        form_taf.addRow("Filtro Comune (opz.):", self.combo_comune_taf)
        form_taf.addRow("Centro Cassini-Soldner:", self.combo_cassini)
        self.tabs_moduli.addTab(tab_c, "Modulo C: TAF / DIS")
        self.tabs_moduli.currentChanged.connect(self._on_tab_moduli_changed)
        layout.addWidget(self.tabs_moduli)

        # =====================================================================
        # === SEZIONE 3: DESTINAZIONE OUTPUT ===
        # =====================================================================
        box_output = QGroupBox("Destinazione Output")
        form_out = QFormLayout()

        self.radio_nuovo = QRadioButton("Esporta su GeoPackage (vuoto per layer temporaneo):")
        self.radio_aggiorna = QRadioButton("Aggiorna/Unisci a layer esistente in QGIS (anche GeoPackage):")
        self.radio_nuovo.setChecked(True)

        gpkg_layout = QHBoxLayout()
        self.input_gpkg_path = QLineEdit()
        self.input_gpkg_path.setPlaceholderText("Percorso file GeoPackage...")
        self.btn_browse_gpkg = QPushButton("Sfoglia...")
        self.btn_browse_gpkg.clicked.connect(self.seleziona_file_gpkg)
        gpkg_layout.addWidget(self.input_gpkg_path)
        gpkg_layout.addWidget(self.btn_browse_gpkg)

        self.combo_layer_target = QComboBox()
        self.combo_layer_target.setEnabled(False)

        if self.layer_destinazione_disponibili:
            for lyr in self.layer_destinazione_disponibili:
                self.combo_layer_target.addItem(lyr.name(), lyr)
        else:
            self.radio_aggiorna.setEnabled(False)
            self.combo_layer_target.addItem("Nessun layer idoneo trovato", None)

        # Destinazione dei fogli di mappa (solo Modulo A), stessa logica delle particelle
        self.combo_layer_fogli = QComboBox()
        self.combo_layer_fogli.setEnabled(False)
        self.combo_layer_fogli.addItem("Nuovo layer fogli (automatico)", None)
        for lyr in self.layer_destinazione_disponibili or []:
            self.combo_layer_fogli.addItem(lyr.name(), lyr)
            if lyr.name().lower().endswith("fogli di mappa"):
                self.combo_layer_fogli.setCurrentIndex(self.combo_layer_fogli.count() - 1)

        crs_layout = QHBoxLayout()
        self.check_crs_auto = QCheckBox("Automatico (25832/25833)")
        self.check_crs_auto.setChecked(True)
        self.check_crs_auto.setToolTip(
            "Sceglie automaticamente ETRS89 / UTM 32N (EPSG:25832) o 33N (EPSG:25833) in base alla longitudine dell'area"
        )
        self.crs_selector = QgsProjectionSelectionWidget()
        self.crs_selector.setCrs(QgsCoordinateReferenceSystem(CRS_OUTPUT))
        self.crs_selector.setEnabled(False)
        self.check_crs_auto.toggled.connect(self._aggiorna_stato_crs)
        crs_layout.addWidget(self.check_crs_auto)
        crs_layout.addWidget(self.crs_selector, 1)

        self.radio_nuovo.toggled.connect(self.gestisci_toggle_output)

        form_out.addRow(self.radio_nuovo)
        form_out.addRow("File GPKG:", gpkg_layout)
        form_out.addRow("CRS di output:", crs_layout)
        form_out.addRow(self.radio_aggiorna, self.combo_layer_target)
        form_out.addRow("Layer fogli di mappa (Modulo A):", self.combo_layer_fogli)

        box_output.setLayout(form_out)
        layout.addWidget(box_output)

        btn_layout = QHBoxLayout()
        self.btn_ok = QPushButton("Estrai e Salva")
        self.btn_ok.setObjectName("btnPrimary")
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel = QPushButton("Annulla")
        self.btn_cancel.clicked.connect(self.reject)
        
        btn_layout.addWidget(self.btn_ok)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

        self.setLayout(layout)

        # Signals
        self.combo_regione.currentIndexChanged.connect(self.aggiorna_province_bulk)
        self.combo_provincia.currentIndexChanged.connect(self.aggiorna_comuni_bulk)
        self.combo_comune_bulk.currentIndexChanged.connect(self.aggiorna_guida)

        self.combo_comune.currentIndexChanged.connect(self.aggiorna_sezioni)
        self.combo_sezione.currentIndexChanged.connect(self.aggiorna_fogli)
        self.combo_foglio.currentIndexChanged.connect(self.aggiorna_allegati)
        self.combo_allegato.currentIndexChanged.connect(self.aggiorna_sviluppi)

        self.popola_comuni()
        self.aggiorna_province_bulk()
        self._aggiorna_province_ade()
        self.combo_comune_bulk.completer().setModel(self.combo_comune_bulk.model())
        self.gestisci_toggle_sorgente()

        self.aggiorna_guida()

    def aggiorna_guida(self):
        """Aggiorna il banner della procedura guidata in base allo stato corrente."""
        if not hasattr(self, "label_guida"):
            return
        if self.radio_modulo_a.isChecked():
            zip_filename = self.combo_regione.currentData()
            zip_path = percorso_cache_regione(zip_filename) if zip_filename else ""
            if not zip_path or not os.path.exists(zip_path):
                self.label_guida.setText(
                    "👉 Passo 1 di 3: Seleziona la Regione e clicca '⬇️ Scarica Regione' "
                    "per scaricare l'archivio catastale."
                )
            else:
                cod = self.combo_comune_bulk.currentData()
                if not cod:
                    self.label_guida.setText(
                        "👉 Passo 2 di 3: Scegli la Provincia e il Comune da estrarre "
                        "(oppure '--- TUTTA LA PROVINCIA ---' / '--- TUTTA LA REGIONE ---')."
                    )
                else:
                    self.label_guida.setText(
                        "✅ Passo 3 di 3: Scegli la destinazione di salvataggio qui sotto "
                        "(layer temporaneo, GeoPackage o layer esistente) e clicca OK per avviare."
                    )
        elif self.radio_modulo_c.isChecked():
            if not self.input_taf_path.text().strip():
                self.label_guida.setText(
                    "👉 Modulo C (TAF/DIS): Scegli Regione e Provincia e clicca '⬇️ Scarica TAF/DIS da AdE' "
                    "(oppure seleziona un file .TAF / .ZIP locale)."
                )
            else:
                self.label_guida.setText(
                    "✅ Modulo C pronto: filtra eventualmente per Comune, verifica il Centro Cassini-Soldner "
                    "e clicca 'Estrai e Salva'. (Tasto destro sui PF in mappa per aprire la Monografia PDF AdE!)"
                )
        else:
            self.label_guida.setText(
                "👉 Modulo B: Imposta i filtri sul layer attivo in QGIS (opzionali), "
                "scegli dove salvare e clicca OK."
            )

    def _on_tab_moduli_changed(self, idx):
        radios = (self.radio_modulo_a, self.radio_modulo_b, self.radio_modulo_c)
        if 0 <= idx < len(radios) and not radios[idx].isChecked():
            radios[idx].setChecked(True)

    def gestisci_toggle_sorgente(self):
        is_a = self.radio_modulo_a.isChecked()
        is_b = self.radio_modulo_b.isChecked()
        is_c = self.radio_modulo_c.isChecked()

        # Se l'utente sta provando a selezionare il Modulo B, controlla subito il layer attivo
        if is_b:
            active_layer = iface.activeLayer()
            if not is_layer_cadastral_parcel(active_layer):
                QMessageBox.critical(self, "Errore Modulo B", "Per usare il Modulo B, è necessario selezionare il layer WFS dell'Agenzia delle Entrate (CP:CadastralParcel) prima di aprire questo pannello.")
                self.radio_modulo_a.setChecked(True) # Forza il ritorno al Modulo A
                return
            if self.carica_record is not None:
                progress = crea_progress(self, titolo="NCR-CadastralGML - Lettura filtri")
                try:
                    self.records = self.carica_record(active_layer, progress)
                except ProcessoAnnullato:
                    iface.messageBar().pushMessage("NCR-CadastralGML", "Lettura dei filtri annullata.", Qgis.MessageLevel.Warning, 5)
                    self.radio_modulo_a.setChecked(True)
                    return
                except Exception as e:
                    QgsMessageLog.logMessage(f"Errore durante la scansione del layer: {e}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)
                    QMessageBox.critical(self, "Errore Modulo B", f"Impossibile leggere i filtri dal layer: {e}")
                    self.radio_modulo_a.setChecked(True)
                    return
                finally:
                    progress.close()
                self.carica_record = None
                self.popola_comuni()

        self.combo_regione.setEnabled(is_a)
        self.btn_download_regione.setEnabled(is_a and self.download_task is None)
        self.btn_svuota_cache.setEnabled(is_a and self.download_task is None)
        self.combo_provincia.setEnabled(is_a)
        self.combo_comune_bulk.setEnabled(is_a)

        # Abilita/disabilita i filtri di dettaglio del Modulo B
        self.combo_comune.setEnabled(is_b)
        self.combo_sezione.setEnabled(is_b)
        self.combo_foglio.setEnabled(is_b)
        self.combo_allegato.setEnabled(is_b)
        self.combo_sviluppo.setEnabled(is_b)
        self.input_particella.setEnabled(is_b)

        # Sincronizza la scheda visibile con il radio attivo
        target_tab = 0 if is_a else (1 if is_b else 2)
        if self.tabs_moduli.currentIndex() != target_tab:
            self.tabs_moduli.blockSignals(True)
            self.tabs_moduli.setCurrentIndex(target_tab)
            self.tabs_moduli.blockSignals(False)

        # Abilita/disabilita i controlli del Modulo C (TAF/DIS)
        self.combo_regione_ade.setEnabled(is_c)
        self.combo_prov_ade.setEnabled(is_c)
        self.btn_scarica_taf_ade.setEnabled(is_c)
        self.input_taf_path.setEnabled(is_c)
        self.btn_browse_taf.setEnabled(is_c)
        self.input_dis_path.setEnabled(is_c)
        self.btn_browse_dis.setEnabled(is_c)
        self.combo_comune_taf.setEnabled(is_c)
        self.combo_cassini.setEnabled(is_c)

        # Abilita/disabilita la sezione output in base alla selezione
        self.radio_nuovo.setEnabled(True)
        if is_c and self.radio_aggiorna.isChecked():
            self.radio_nuovo.setChecked(True)
        self.radio_aggiorna.setEnabled(bool(self.layer_destinazione_disponibili) and not is_c)
        self.aggiorna_guida()

    def _aggiorna_stato_crs(self):
        nuovo_attivo = self.radio_nuovo.isChecked()
        self.check_crs_auto.setEnabled(nuovo_attivo)
        self.crs_selector.setEnabled(nuovo_attivo and not self.check_crs_auto.isChecked())

    def gestisci_toggle_output(self, checked):
        self.input_gpkg_path.setEnabled(checked)
        self.btn_browse_gpkg.setEnabled(checked)
        self._aggiorna_stato_crs()
        self.combo_layer_target.setEnabled(not checked)
        self.combo_layer_fogli.setEnabled(not checked)

    def done(self, result):
        if self.download_task is not None:
            self.annulla_download_regione()
            iface.messageBar().pushMessage(
                "Download", "Attendere il termine dell'annullamento prima di chiudere la finestra.",
                Qgis.MessageLevel.Warning, 5)
            return
        super().done(result)

    def _get_cache_dir(self):
        return get_cache_dir()

    def avvia_download_regione(self):
        if self.download_task is not None:
            iface.messageBar().pushMessage("Download", "È già in corso un download regionale.", Qgis.MessageLevel.Warning, 5)
            return
        zip_filename = self.combo_regione.currentData()
        regione_nome = self.combo_regione.currentText()
        if not zip_filename: return

        cache_dir = self._get_cache_dir()
        self.file_zip_dest = os.path.join(cache_dir, zip_filename)

        base_url = BASE_URL_AE if BASE_URL_AE.endswith("=") else f"{BASE_URL_AE}"
        url = f"{base_url}{zip_filename}"

        self.btn_download_regione.setEnabled(False)
        self.btn_svuota_cache.setEnabled(False)
        self.btn_download_regione.setText("Download in corso...")
        self.stato_download.setText(f"Download di {regione_nome} in corso...")
        self.stato_download.show()
        self.progresso_download.setRange(0, 0)
        self.progresso_download.show()
        self.btn_annulla_download.setEnabled(True)
        self.btn_annulla_download.show()

        # Crea e avvia il task di download in background
        self.download_task = DownloadTask(url, self.file_zip_dest, f"Download di {regione_nome}")
        self.download_task.download_progress.connect(self.aggiorna_progresso_download)
        self.download_task.download_complete.connect(self.fine_download_regione)
        
        QgsApplication.taskManager().addTask(self.download_task)
        iface.messageBar().pushMessage("Download", f"Download di {regione_nome} avviato in background.", level=Qgis.MessageLevel.Info, duration=5)

    def aggiorna_progresso_download(self, percent):
        self.progresso_download.setRange(0, 100)
        self.progresso_download.setValue(percent)

    def annulla_download_regione(self):
        if self.download_task is not None:
            self.download_task.cancel()
            self.btn_annulla_download.setEnabled(False)
            self.stato_download.setText("Annullamento del download in corso...")

    def fine_download_regione(self, dest_path, success, error_message):
        self.download_task = None
        self.btn_download_regione.setEnabled(self.radio_modulo_a.isChecked())
        self.btn_svuota_cache.setEnabled(self.radio_modulo_a.isChecked())
        self.btn_download_regione.setText("⬇️ Scarica Regione")
        self.btn_annulla_download.hide()

        if success:
            self.stato_download.setText("Download completato.")
            self.progresso_download.setRange(0, 100)
            self.progresso_download.setValue(100)
            QMessageBox.information(self, "Download Completato", f"Dataset scaricato con successo in:\n{dest_path}")
            self.aggiorna_province_bulk()
        else:
            self.progresso_download.hide()
            if "canceled" in error_message.lower():
                self.stato_download.setText("Download annullato; l'eventuale archivio precedente è stato conservato.")
                iface.messageBar().pushMessage("Download", "Download annullato.", level=Qgis.MessageLevel.Warning, duration=5)
            else:
                self.stato_download.setText("Download non completato.")
                dettagli = error_message or "Nessun dettaglio disponibile; consultare il log NCR-CadastralGML."
                QMessageBox.critical(self, "Errore Download", f"Impossibile scaricare l'archivio.\n\nErrore: {dettagli}")

    def svuota_cache_downloads(self):
        if self.download_task is not None:
            QMessageBox.warning(
                self, "Download in corso",
                "Attendere o annullare il download in corso prima di svuotare la cache."
            )
            return

        cache_dir = self._get_cache_dir()
        files = []
        tot_bytes = 0
        if os.path.isdir(cache_dir):
            for entry in os.scandir(cache_dir):
                if entry.is_file():
                    files.append(entry.path)
                    try:
                        tot_bytes += entry.stat().st_size
                    except OSError:
                        pass

        if not files:
            _indici_comuni.clear()
            QMessageBox.information(self, "Cache vuota", "La cache dei download regionali è già vuota.")
            return

        mb = tot_bytes / (1024 * 1024)
        risp = QMessageBox.question(
            self,
            "Conferma svuotamento cache",
            f"Eliminare {len(files)} file dalla cache ({mb:.1f} MB) in:\n{cache_dir}\n\n"
            "Gli archivi regionali dovranno essere riscaricati al prossimo utilizzo. Continuare?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if risp != QMessageBox.StandardButton.Yes:
            return

        rimossi = 0
        errori = []
        for path in files:
            try:
                os.remove(path)
                rimossi += 1
            except OSError as e:
                errori.append(f"{os.path.basename(path)}: {e}")

        _indici_comuni.clear()
        self.aggiorna_province_bulk()
        self.aggiorna_guida()

        if errori:
            QgsMessageLog.logMessage(
                "Errori svuotamento cache:\n" + "\n".join(errori),
                "NCR-CadastralGML", Qgis.MessageLevel.Warning
            )
            QMessageBox.warning(
                self, "Svuotamento cache parziale",
                f"Rimossi {rimossi} file su {len(files)}.\n\nImpossibile eliminare:\n" + "\n".join(errori)
            )
        else:
            iface.messageBar().pushMessage(
                "NCR-CadastralGML",
                f"Cache svuotata: {rimossi} file eliminati ({mb:.1f} MB liberati).",
                Qgis.MessageLevel.Info, 5
            )

    def aggiorna_province_bulk(self):
        zip_filename = self.combo_regione.currentData()
        zip_path = percorso_cache_regione(zip_filename) if zip_filename else ""
        
        self.combo_provincia.blockSignals(True)
        self.combo_provincia.clear()

        province_trovate = set()
        errore_lettura = None

        if zip_path and os.path.exists(zip_path):
            try:
                with zipfile.ZipFile(zip_path, 'r') as main_zip:
                    for f in main_zip.namelist():
                        nome_base = os.path.basename(f)
                        if nome_base.lower().endswith('.zip'):
                            prov_code = nome_base[:-4].upper()
                            if len(prov_code) == 2 and prov_code.isalpha():
                                province_trovate.add(prov_code)
            except Exception as e:
                errore_lettura = f"{type(e).__name__}: {e}"
                QgsMessageLog.logMessage(f"Errore lettura ZIP regionale: {str(e)}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)

        self.combo_provincia.setToolTip(errore_lettura or "")
        if errore_lettura:
            self.combo_provincia.addItem("--- Archivio regionale illeggibile (vedi log NCR-CadastralGML) ---", None)
        elif province_trovate:
            self.combo_provincia.addItem("--- TUTTE LE PROVINCE ---", "ALL")
            for p in sorted(list(province_trovate)):
                self.combo_provincia.addItem(f"Provincia di {p}", p)
        elif not zip_path or not os.path.exists(zip_path):
            self.combo_provincia.addItem("--- Clicca 'Scarica Regione' ---", None)
        else:
            self.combo_provincia.addItem("--- Nessuna provincia trovata nello ZIP ---", None)

        self.combo_provincia.blockSignals(False)
        self.aggiorna_comuni_bulk()

    def aggiorna_comuni_bulk(self):
        zip_filename = self.combo_regione.currentData()
        provincia_sel = self.combo_provincia.currentData()
        zip_path = percorso_cache_regione(zip_filename) if zip_filename else ""

        self.combo_comune_bulk.blockSignals(True)
        self.combo_comune_bulk.clear()

        comuni_trovati = set()
        errore_lettura = None

        if zip_path and os.path.exists(zip_path):
            try:
                indice = indice_comuni_zip(zip_path, provincia_sel)
                for prov_code, comuni in indice.items():
                    if not provincia_sel or provincia_sel == "ALL" or prov_code == provincia_sel:
                        comuni_trovati.update(comuni)
                lista_ordinata = sorted(list(comuni_trovati), key=lambda x: x[0])
                if lista_ordinata:
                    label_all = "--- TUTTA LA REGIONE ---" if (not provincia_sel or provincia_sel == "ALL") else "--- TUTTA LA PROVINCIA ---"
                    self.combo_comune_bulk.addItem(label_all, "ALL")
                for label, cod in lista_ordinata:
                    self.combo_comune_bulk.addItem(label, cod)

            except Exception as e:
                errore_lettura = f"{type(e).__name__}: {e}"
                QgsMessageLog.logMessage(f"Errore scansione ricorsiva comuni: {str(e)}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)

        self.combo_comune_bulk.setToolTip(errore_lettura or "")
        if self.combo_comune_bulk.count() == 0:
            if errore_lettura:
                self.combo_comune_bulk.addItem("--- Archivio illeggibile (vedi log NCR-CadastralGML) ---", None)
            elif not os.path.exists(zip_path):
                self.combo_comune_bulk.addItem("--- Scarica prima la Regione ---", None)
            else:
                self.combo_comune_bulk.addItem("--- Nessun comune trovato nello ZIP ---", None)

        self.combo_comune_bulk.blockSignals(False)
        # Aggiorna il modello del completer dopo aver popolato la combobox
        if self.combo_comune_bulk.completer():
            self.combo_comune_bulk.completer().setModel(self.combo_comune_bulk.model())

    def _aggiorna_province_ade(self):
        reg = self.combo_regione_ade.currentData()
        self.combo_prov_ade.blockSignals(True)
        self.combo_prov_ade.clear()
        if reg and self._province_ade_data:
            provs = sorted(
                [p for p in self._province_ade_data if p.get("regione") == reg],
                key=lambda x: x.get("provincia", "")
            )
            for p_item in provs:
                self.combo_prov_ade.addItem(f"{p_item.get('provincia', '')} ({p_item.get('sigla', '')})", p_item)
        else:
            self.combo_prov_ade.addItem("--- Nessuna provincia ---", None)
        self.combo_prov_ade.blockSignals(False)
        self._on_prov_ade_changed()

    def _on_prov_ade_changed(self):
        p_item = self.combo_prov_ade.currentData()
        sigla = (p_item.get("sigla", "") if isinstance(p_item, dict) else "").upper()
        prov_nome = p_item.get("provincia", "") if isinstance(p_item, dict) else ""

        # 1. Suggerisci automaticamente il centro Cassini-Soldner per la provincia
        cid_sug = suggerisci_centro_cassini(prov_nome)
        if cid_sug is not None:
            idx_c = self.combo_cassini.findData(cid_sug)
            if idx_c >= 0:
                self.combo_cassini.setCurrentIndex(idx_c)

        # 2. Popola l'elenco comuni ricercabile della provincia selezionata
        self.combo_comune_taf.blockSignals(True)
        self.combo_comune_taf.clear()
        self.combo_comune_taf.addItem("--- TUTTA LA PROVINCIA ---", "")
        if sigla and MAPPA_COMUNI:
            comuni_prov = sorted(
                [(nome, belf) for belf, nome in MAPPA_COMUNI.items() if MAPPA_PROVINCIA.get(belf) == sigla],
                key=lambda x: x[0].upper(),
            )
            for nome_c, belf_c in comuni_prov:
                self.combo_comune_taf.addItem(f"{nome_c} ({belf_c})", belf_c)
        self.combo_comune_taf.blockSignals(False)
        if self.combo_comune_taf.completer():
            self.combo_comune_taf.completer().setModel(self.combo_comune_taf.model())

        # 3. Se in cache esistono già i file TAF/DIS di questa provincia, precompila i percorsi
        if sigla:
            taf_cached, dis_cached = trova_file_cache_provincia(self._get_cache_dir(), sigla)
            if taf_cached:
                self.input_taf_path.setText(taf_cached)
            if dis_cached:
                self.input_dis_path.setText(dis_cached)
        self.aggiorna_guida()

    def _scarica_taf_dis_da_ade(self):
        p_item = self.combo_prov_ade.currentData()
        if not p_item:
            QMessageBox.warning(self, "Provincia non valida", "Selezionare una provincia valida.")
            return
        sigla = p_item.get("sigla", "ADE")
        prov_nome = p_item.get("provincia", sigla)
        url_taf = p_item.get("url_taf", "")
        url_dist = p_item.get("url_dist", "")
        if not url_taf:
            QMessageBox.warning(self, "URL mancante", f"URL TAF non disponibile per {prov_nome}.")
            return

        cache_dir = self._get_cache_dir()
        self.btn_scarica_taf_ade.setEnabled(False)
        self.btn_scarica_taf_ade.setText("Download in corso...")
        try:
            taf_file = scarica_taf_dis_ade(url_taf, cache_dir, f"TAF_{sigla}")
            self.input_taf_path.setText(taf_file)
            if url_dist:
                try:
                    dis_file = scarica_taf_dis_ade(url_dist, cache_dir, f"DIS_{sigla}")
                    self.input_dis_path.setText(dis_file)
                except Exception as e_dis:
                    QgsMessageLog.logMessage(f"Download DIS non riuscito per {sigla}: {e_dis}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)
            cid_sug = suggerisci_centro_cassini(prov_nome)
            if cid_sug is not None:
                idx_c = self.combo_cassini.findData(cid_sug)
                if idx_c >= 0:
                    self.combo_cassini.setCurrentIndex(idx_c)
            iface.messageBar().pushMessage(
                "NCR-CadastralGML",
                f"TAF/DIS per {prov_nome} ({sigla}) scaricati in cache.",
                Qgis.MessageLevel.Info, 5,
            )
            self.aggiorna_guida()
        except Exception as e:
            QMessageBox.critical(self, "Errore Download AdE", f"Impossibile scaricare TAF/DIS per {prov_nome}:\n{e}")
        finally:
            self.btn_scarica_taf_ade.setEnabled(self.radio_modulo_c.isChecked())
            self.btn_scarica_taf_ade.setText("⬇️ Scarica TAF/DIS da AdE")

    def _seleziona_file_taf(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Seleziona file TAF o archivio ZIP", "",
            "File TAF / ZIP (*.taf *.TAF *.zip *.ZIP *.txt);;Tutti i file (*)"
        )
        if path:
            self.input_taf_path.setText(path)
            self.aggiorna_guida()

    def _seleziona_file_dis(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Seleziona file DIS o archivio ZIP", "",
            "File DIS / ZIP (*.dis *.DIS *.zip *.ZIP *.txt);;Tutti i file (*)"
        )
        if path:
            self.input_dis_path.setText(path)

    def seleziona_file_gpkg(self):
        parti_nome = []
        if self.radio_modulo_a.isChecked():
            # Logica per Modulo A
            if self.combo_comune_bulk.currentData() == "ALL":
                prov_sel = self.combo_provincia.currentData()
                if not prov_sel or prov_sel == "ALL":
                    nome_area = f"Regione_{self.combo_regione.currentText().title()}"
                else:
                    nome_area = self.combo_provincia.currentText()
                parti_nome.append(nome_area.replace(" ", "_"))
            else:
                label_comune = self.combo_comune_bulk.currentText()
                nome_pulito = label_comune.split('(')[0].strip() if '(' in label_comune else label_comune
                if nome_pulito and "---" not in nome_pulito:
                    parti_nome.append(nome_pulito.replace(" ", "_"))
        elif self.radio_modulo_c.isChecked():
            parti_nome.append("TAF_DIS")
            txt_c = self.combo_comune_taf.currentText().strip()
            if txt_c and "---" not in txt_c:
                nome_c = txt_c.split("(")[0].strip() if "(" in txt_c else txt_c
                parti_nome.append(nome_c.replace(" ", "_"))
            else:
                p_item = self.combo_prov_ade.currentData()
                if isinstance(p_item, dict) and p_item.get("provincia"):
                    parti_nome.append(p_item["provincia"].replace(" ", "_"))
        else:
            # Logica per Modulo B (esistente)
            comune = self.combo_comune.currentData()
            if comune: parti_nome.append(str(comune).replace(" ", "_").replace("'", ""))
            foglio = self.combo_foglio.currentData()
            if foglio: parti_nome.append(f"F{foglio}")
            particella = self.input_particella.text().strip()
            if particella: parti_nome.append(f"P{particella}")
            
        nome_suggerito = "_".join(parti_nome) if parti_nome else "Estratto_Catasto"
        nome_suggerito += ".gpkg"

        file_path, _ = QFileDialog.getSaveFileName(
            self, "Seleziona percorso GeoPackage", nome_suggerito, "GeoPackage (*.gpkg)"
        )
        if file_path:
            if not file_path.lower().endswith(".gpkg"): file_path += ".gpkg"
            self.input_gpkg_path.setText(file_path)

    def popola_comuni(self):
        self.combo_comune.blockSignals(True)
        self.combo_comune.clear()
        self.combo_comune.addItem("--- TUTTI I COMUNI ---", None)
        for c in sorted(list(set(r["comune"] for r in self.records if r.get("comune")))):
            self.combo_comune.addItem(c, c)
        self.combo_comune.blockSignals(False)
        self.aggiorna_sezioni()

    def aggiorna_sezioni(self):
        c_sel = self.combo_comune.currentData()
        filtrati = [r for r in self.records if not c_sel or r.get("comune") == c_sel]
        self.combo_sezione.blockSignals(True)
        self.combo_sezione.clear()
        self.combo_sezione.addItem("--- TUTTE LE SEZIONI ---", None)
        for s in sorted(list(set(r["sezione"] for r in filtrati if r.get("sezione")))):
            self.combo_sezione.addItem(f"Sezione {s}", s)
        self.combo_sezione.blockSignals(False)
        self.aggiorna_fogli()

    def aggiorna_fogli(self):
        c_sel, s_sel = self.combo_comune.currentData(), self.combo_sezione.currentData()
        filtrati = [r for r in self.records if (not c_sel or r.get("comune") == c_sel) and (not s_sel or r.get("sezione") == s_sel)]
        self.combo_foglio.blockSignals(True)
        self.combo_foglio.clear()
        self.combo_foglio.addItem("--- TUTTI I FOGLI ---", None)
        for f in sorted(list(set(r["foglio"] for r in filtrati if r.get("foglio"))), key=lambda x: int(x) if str(x).isdigit() else 9999):
            self.combo_foglio.addItem(f"Foglio {f}", f)
        self.combo_foglio.blockSignals(False)
        self.aggiorna_allegati()

    def aggiorna_allegati(self):
        c_sel, s_sel, f_sel = self.combo_comune.currentData(), self.combo_sezione.currentData(), self.combo_foglio.currentData()
        filtrati = [r for r in self.records if (not c_sel or r.get("comune") == c_sel) and (not s_sel or r.get("sezione") == s_sel) and (not f_sel or r.get("foglio") == f_sel)]
        self.combo_allegato.blockSignals(True)
        self.combo_allegato.clear()
        self.combo_allegato.addItem("--- TUTTI GLI ALLEGATI ---", None)
        for a in sorted(list(set(r["allegato"] for r in filtrati if r.get("allegato")))):
            self.combo_allegato.addItem(f"Allegato {a}", a)
        self.combo_allegato.blockSignals(False)
        self.aggiorna_sviluppi()

    def aggiorna_sviluppi(self):
        c_sel, s_sel, f_sel, a_sel = self.combo_comune.currentData(), self.combo_sezione.currentData(), self.combo_foglio.currentData(), self.combo_allegato.currentData()
        filtrati = [r for r in self.records if (not c_sel or r.get("comune") == c_sel) and (not s_sel or r.get("sezione") == s_sel) and (not f_sel or r.get("foglio") == f_sel) and (not a_sel or r.get("allegato") == a_sel)]
        self.combo_sviluppo.blockSignals(True)
        self.combo_sviluppo.clear()
        self.combo_sviluppo.addItem("--- TUTTI GLI SVILUPPI ---", None)
        for sv in sorted(list(set(r["sviluppo"] for r in filtrati if r.get("sviluppo")))):
            self.combo_sviluppo.addItem(f"Sviluppo {sv}", sv)
        self.combo_sviluppo.blockSignals(False)

    def get_sorgente_info(self):
        if self.radio_modulo_a.isChecked():
            # Gestisce la selezione da un QComboBox editabile
            testo_selezionato = self.combo_comune_bulk.currentText()
            idx = self.combo_comune_bulk.findText(testo_selezionato, Qt.MatchFlag.MatchFixedString)
            if idx >= 0:
                codice_comune = self.combo_comune_bulk.itemData(idx)
                label_comune = self.combo_comune_bulk.itemText(idx)
            else: # Fallback se l'utente ha scritto qualcosa di non valido
                codice_comune, label_comune = None, ""
            
            if codice_comune == "ALL":
                prov_sel = self.combo_provincia.currentData()
                if not prov_sel or prov_sel == "ALL":
                    nome_layer_formatted = f"Regione {self.combo_regione.currentText().title()}"
                else:
                    nome_layer_formatted = self.combo_provincia.currentText()
            else:
                nome_pulito = label_comune.split('(')[0].strip() if '(' in label_comune else label_comune
                nome_layer_formatted = f"{codice_comune} - {nome_pulito}" if codice_comune else nome_pulito

            return {
                "tipo": "MODULO_A",
                "zip_filename": self.combo_regione.currentData(),
                "codice_comune": codice_comune,
                "nome_layer": nome_layer_formatted,
                "provincia": self.combo_provincia.currentData(),
            }
        elif self.radio_modulo_c.isChecked():
            txt_com_taf = self.combo_comune_taf.currentText().strip()
            idx_ct = self.combo_comune_taf.findText(txt_com_taf, Qt.MatchFlag.MatchFixedString)
            com_val = self.combo_comune_taf.itemData(idx_ct) if idx_ct >= 0 else txt_com_taf
            return {
                "tipo": "MODULO_C",
                "taf_path": self.input_taf_path.text().strip(),
                "dis_path": self.input_dis_path.text().strip(),
                "comune_belfiore": (com_val or "").strip(),
                "cassini_id": self.combo_cassini.currentData() or 14,
            }
        else:
            return {"tipo": "MODULO_B"}

    def get_filtri(self):
        return {
            "comune": self.combo_comune.currentData(),
            "sezione": self.combo_sezione.currentData(),
            "foglio": self.combo_foglio.currentData(),
            "allegato": self.combo_allegato.currentData(),
            "sviluppo": self.combo_sviluppo.currentData(),
            "particella": self.input_particella.text().strip() if self.input_particella.text().strip() else None,
            "gpkg_path": self.input_gpkg_path.text().strip() if self.radio_nuovo.isChecked() else None,
            "crs_output": (
                "AUTO" if self.check_crs_auto.isChecked()
                else (self.crs_selector.crs().authid() or self.crs_selector.crs().toWkt())
            ) if self.radio_nuovo.isChecked() else None,
            "target_layer": self.combo_layer_target.currentData() if self.radio_aggiorna.isChecked() else None,
            "target_layer_fogli": self.combo_layer_fogli.currentData() if self.radio_aggiorna.isChecked() else None
        }