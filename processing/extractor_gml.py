# NCR/processing/extractor_gml.py

import os
import re
import shutil
import tempfile
import zipfile
from qgis.core import (QgsVectorFileWriter, QgsCoordinateTransformContext, QgsCoordinateReferenceSystem,
                       QgsCoordinateTransform, QgsProject)
from datetime import datetime
from qgis.PyQt.QtCore import QMetaType, Qt
from qgis.PyQt.QtWidgets import QApplication, QProgressDialog
from qgis.core import (Qgis, QgsApplication, QgsMessageLog, QgsVectorLayer, QgsFeature,
                     QgsField, QgsFields, QgsProject, NULL)

from .extractor_feature import (applica_stile_qml, aggiungi_features_veloce, leggi_riferimenti_esistenti,
                                crea_trasformazione, riproietta_geometria, risolvi_crs_output, valida_layer_destinazione,
                                conferma_sovrascritture, aggiungi_layer_al_progetto, ProgressDialogNCR)
from ..core.belfiore import MAPPA_COMUNI, MAPPA_ISTAT, MAPPA_PROVINCIA, MAPPA_REGIONE
from ..core.archivi import apri_zip_annidato
from ..core.downloader import get_cache_dir, percorso_cache_regione, scarica_archivio

# Perimetri dei fogli di mappa (es. IT.AGE.MAP.H320_000100): non sono particelle
RIFERIMENTO_FOGLIO_MAPPA = re.compile(r"^IT\.AGE\.MAP\.[A-Z0-9]{4}(?:_[A-Z0-9_]*|[A-Z0-9][A-Z0-9_]*)$")
DETTAGLIO_FOGLIO_MAPPA = re.compile(r"^IT\.AGE\.MAP\.([A-Z0-9]{4})_?([A-Z_])?(\d{4})([A-Z0-9]{2})$")

def dettagli_foglio_mappa(riferimento):
    """Ricava comune, foglio, allegato e sviluppo da un riferimento di foglio di mappa."""
    m = DETTAGLIO_FOGLIO_MAPPA.match(riferimento)
    if not m:
        return {}
    belfiore, sezione, foglio, suffisso = m.groups()
    return {
        "codice_istat": MAPPA_ISTAT.get(belfiore, NULL),
        "regione": MAPPA_REGIONE.get(belfiore, NULL),
        "provincia": MAPPA_PROVINCIA.get(belfiore, NULL),
        "comune": MAPPA_COMUNI.get(belfiore, belfiore),
        "sezione": None if not sezione or sezione == "_" else sezione,
        "foglio": str(int(foglio)),
        "allegato": suffisso[0] if suffisso[0] != "0" else None,
        "sviluppo": suffisso[1] if suffisso[1] != "0" else None,
    }
from ..core.parser import parse_ncr
from ..core.constants import BASE_URL_AE, CRS_OUTPUT

class ProcessoAnnullato(Exception):
    """Sollevata quando l'utente preme Annulla nella barra di avanzamento."""

def crea_progress(parent, titolo="NCR-CadastralGML - Modulo A"):
    """Crea la barra di avanzamento modale (indeterminata finché non si conosce il totale)."""
    progress = ProgressDialogNCR("Avvio...", "Annulla", 0, 0, parent)
    progress.setWindowTitle(titolo)
    progress.setMinimumDuration(0)
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    progress.show()
    QApplication.processEvents()
    return progress

def aggiorna_progress(progress, testo=None, valore=None, massimo=None, annullabile=True):
    """Aggiorna la barra, lascia respirare l'interfaccia di QGIS e gestisce l'annullamento."""
    if progress is None:
        return
    # Supporto per QgsTask (thread in background)
    if hasattr(progress, "isCanceled") and hasattr(progress, "setProgress"):
        if massimo is not None and massimo > 0 and valore is not None:
            progress.setProgress(min(100.0, (valore / massimo) * 100.0))
        if annullabile and progress.isCanceled():
            raise ProcessoAnnullato()
        return

    if testo is not None:
        if not annullabile:
            testo += " (salvataggio non interrompibile)"
        progress.setLabelText(testo)
    if massimo is not None:
        progress.setMaximum(massimo)
    if valore is not None:
        progress.setValue(valore)
    QApplication.processEvents()
    if annullabile and progress.wasCanceled():
        raise ProcessoAnnullato()

def assicura_download_regione(zip_filename, progress=None):
    """
    Verifica se il file ZIP della regione è in cache. Se non lo è, lo scarica.
    Restituisce il percorso completo del file in cache.
    """
    file_zip = percorso_cache_regione(zip_filename)

    if os.path.exists(file_zip) and not zipfile.is_zipfile(file_zip):
        raise ValueError(f"L'archivio regionale in cache non è valido: {file_zip}. Riscaricare la regione.")
    if not os.path.exists(file_zip):
        url = f"{BASE_URL_AE}{zip_filename}"
        QgsMessageLog.logMessage(f"Download dataset regionale da: {url}", "NCR-CadastralGML", Qgis.MessageLevel.Info)
        def aggiorna(scaricati, totale):
            aggiorna_progress(progress, f"Download di {zip_filename}: {scaricati // (1024 * 1024)} MB",
                              scaricati if totale else None, totale)
        scarica_archivio(url, file_zip, aggiorna, 300)
        QgsMessageLog.logMessage(f"Dataset {zip_filename} salvato in cache!", "NCR-CadastralGML", Qgis.MessageLevel.Info)

    return file_zip

def scrivi_su_destinazione(mem_layer, nome, gpkg_path, target_layer, nomi_stile, etichette,
                           progress=None, fase="", aggiungi_al_progetto=True, transform_context=None):
    """
    Scrive le feature con la stessa logica per particelle e fogli di mappa:
    - layer esistente scelto: accoda (aggiunge i campi mancanti, converte il CRS, salta i riferimenti già presenti);
    - GeoPackage: scrive/sovrascrive il layer omonimo nel file indicato;
    - altrimenti: layer temporaneo in memoria.
    """
    risultato = {"layer": None, "aggiunte": 0, "duplicate": 0, "scarti": [], "totale": None}

    mem_layer.updateExtents()
    totale_feature = mem_layer.featureCount()

    if target_layer:
        if not target_layer.isValid():
            raise Exception(f"Il layer di destinazione '{target_layer.name()}' non è valido.")
        if target_layer.geometryType() != mem_layer.geometryType():
            raise Exception(f"Il layer di destinazione '{target_layer.name()}' deve avere geometrie poligonali.")
        if not mem_layer.crs().isValid() or not target_layer.crs().isValid():
            raise Exception(f"Impossibile aggiungere le feature a '{target_layer.name()}': CRS non valido.")

        provider = target_layer.dataProvider()
        campi_mancanti = [QgsField(c) for c in mem_layer.fields() if target_layer.fields().lookupField(c.name()) == -1]
        if campi_mancanti and not provider.addAttributes(campi_mancanti):
            raise Exception(f"Impossibile aggiungere i campi richiesti al layer '{target_layer.name()}'.")
        target_layer.updateFields()

        aggiorna_progress(progress, f"{fase}: lettura dei riferimenti esistenti...", None, 0, annullabile=False)
        riferimenti_esistenti, _ = leggi_riferimenti_esistenti(target_layer, "inspireid_localid")
        ctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
        trasformazione = None
        if mem_layer.crs() != target_layer.crs():
            trasformazione = QgsCoordinateTransform(mem_layer.crs(), target_layer.crs(), ctx)

        campi_dest = target_layer.fields()
        mappa_dest = [(c.name(), campi_dest.lookupField(c.name())) for c in mem_layer.fields()]
        mappa_dest = [(n, i) for n, i in mappa_dest if i != -1]

        nuove = []
        aggiunte = 0
        aggiorna_progress(progress, f"{fase}: preparazione di {totale_feature} feature...", 0, totale_feature, annullabile=False)
        for n, feature in enumerate(mem_layer.getFeatures()):
            if n % 25 == 0:
                aggiorna_progress(progress, valore=n, annullabile=False)
            riferimento = str(feature.attribute("inspireid_localid") or "").strip().upper()
            if riferimento and riferimento in riferimenti_esistenti:
                risultato["duplicate"] += 1
                continue
            geometria = feature.geometry()
            if trasformazione and geometria.transform(trasformazione) != 0:
                risultato["scarti"].append((riferimento, "errore di trasformazione nel CRS di destinazione"))
                continue
            nuova = QgsFeature(campi_dest)
            nuova.setGeometry(geometria)
            for nome_c, indice in mappa_dest:
                nuova.setAttribute(indice, feature.attribute(nome_c))
            nuove.append(nuova)
            if riferimento:
                riferimenti_esistenti.add(riferimento)
            if len(nuove) == 2000:
                aggiorna_progress(progress, f"{fase}: scrittura di feature in '{target_layer.name()}'...", annullabile=False)
                if not aggiungi_features_veloce(provider, nuove):
                    raise Exception(f"Errore durante l'aggiunta delle feature al layer '{target_layer.name()}'.")
                aggiunte += len(nuove)
                nuove.clear()

        if nuove:
            aggiorna_progress(progress, f"{fase}: scrittura di {len(nuove)} feature in '{target_layer.name()}'...", annullabile=False)
            if not aggiungi_features_veloce(provider, nuove):
                raise Exception(f"Errore durante l'aggiunta delle feature al layer '{target_layer.name()}'.")
            aggiunte += len(nuove)
            aggiorna_progress(progress, valore=totale_feature, annullabile=False)
        target_layer.updateExtents()
        if aggiungi_al_progetto:
            applica_stile_qml(target_layer, nomi_stile, etichette)
        else:
            risultato["stile_da_applicare"] = (target_layer, nomi_stile, etichette)
        risultato.update(layer=target_layer, aggiunte=aggiunte, totale=target_layer.featureCount())
        return risultato

    risultato["aggiunte"] = totale_feature
    if gpkg_path:
        aggiorna_progress(progress, f"{fase}: scrittura nel GeoPackage...", None, 0, annullabile=False)
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = nome
        if not os.path.exists(gpkg_path):
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
        else:
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer

        ctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
        result_tuple = QgsVectorFileWriter.writeAsVectorFormatV3(mem_layer, gpkg_path, ctx, options)
        if result_tuple[0] != QgsVectorFileWriter.WriterError.NoError:
            raise Exception(f"Errore nella scrittura del file GeoPackage (codice: {result_tuple[0]}). Dettagli: {result_tuple[1]}")
        dest_layer = QgsVectorLayer(f"{gpkg_path}|layername={nome}", nome, "ogr")
    else:
        mem_layer.setName(nome)
        dest_layer = mem_layer

    categoria = "Fogli" if any("fogli" in s.lower() for s in (nomi_stile or [])) else "Particelle"
    if aggiungi_al_progetto:
        applica_stile_qml(dest_layer, nomi_stile, etichette)
        aggiungi_layer_al_progetto(dest_layer, categoria=categoria)
    else:
        dest_layer.moveToThread(QgsApplication.instance().thread())
        risultato["layer_da_aggiungere"] = (dest_layer, nomi_stile, etichette, categoria)
    risultato.update(layer=dest_layer, totale=dest_layer.featureCount())
    return risultato

def costruisci_layer_da_zip_regionale(zip_regionale_path, codice_belfiore_input, nome_layer_custom=None, gpkg_path=None, target_layer=None, target_layer_fogli=None, progress=None, provincia=None, conferma_gia_chiesta=False, aggiungi_al_progetto=True, crs_output_authid=None, transform_context=None):
    """
    Funzione principale del Modulo A. Scansiona gli ZIP, estrae i GML del comune richiesto
    e costruisce un QgsVectorLayer completo di attributi parsati.
    """
    timestamp_elaborazione = datetime.now().isoformat(sep=' ', timespec='seconds')
    ctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
    crs_output = None
    report = {"file_gml": 0, "lette": 0, "senza_riferimento": 0, "non_valide": 0, "fogli_mappa": 0,
              "fogli_non_validi": 0,
              "valide": 0, "duplicate": 0, "aggiunte": 0, "layer_totale": None, "scarti": [],
              "fogli_aggiunti": 0, "fogli_duplicati": 0, "layer_fogli": None}

    cod_target = str(codice_belfiore_input).strip().upper()
    if '(' in cod_target and ')' in cod_target:
        cod_target = cod_target.split('(')[-1].split(')')[0].strip()

    if cod_target != "ALL" and (not cod_target or len(cod_target) != 4):
        raise Exception(f"Codice Belfiore non valido: '{cod_target}'. Impossibile individuare il Comune.")
        
    # Definisce i campi di destinazione una sola volta, all'inizio.
    campi_destinazione = QgsFields()
    campi_destinazione.append(QgsField("inspireid_localid", QMetaType.Type.QString))
    campi_destinazione.append(QgsField("timestamp", QMetaType.Type.QString))
    campi_ncr = ["codice_istat", "regione", "provincia", "comune", "sezione", "foglio", "allegato", "sviluppo", "particella"]
    for nome_campo in campi_ncr:
        campi_destinazione.append(QgsField(nome_campo, QMetaType.Type.QString))

    # I fogli di mappa non hanno il campo "particella"
    campi_fogli = QgsFields()
    for campo in campi_destinazione:
        if campo.name() != "particella":
            campi_fogli.append(QgsField(campo))

    def crea_layer_staging(campi, crs):
        layer = QgsVectorLayer("Polygon", "staging", "memory")
        layer.setCrs(crs)
        if not layer.isValid() or not layer.dataProvider().addAttributes(list(campi)):
            raise RuntimeError("Impossibile creare il layer temporaneo di elaborazione.")
        layer.updateFields()
        return layer

    layer_particelle = None
    layer_fogli = None
    blocco_particelle, blocco_fogli = [], []

    def salva_blocco(layer, blocco):
        if blocco:
            if not aggiungi_features_veloce(layer.dataProvider(), blocco):
                raise RuntimeError("Impossibile salvare le feature nel layer temporaneo di elaborazione.")
            blocco.clear()

    if target_layer:
        valida_layer_destinazione(target_layer, Qgis.GeometryType.Polygon, campi_destinazione.names())
    if target_layer_fogli:
        valida_layer_destinazione(target_layer_fogli, Qgis.GeometryType.Polygon, campi_fogli.names())
    if target_layer and target_layer_fogli:
        stessa_sorgente = (target_layer.providerType() != "memory"
                           and target_layer.providerType() == target_layer_fogli.providerType()
                           and target_layer.source() == target_layer_fogli.source())
        if target_layer.id() == target_layer_fogli.id() or stessa_sorgente:
            raise ValueError("I layer di destinazione delle particelle e dei fogli devono essere distinti.")

    QgsMessageLog.logMessage(f"Ricerca esatta per Codice Belfiore: '{cod_target}'", "NCR-CadastralGML", Qgis.MessageLevel.Info)

    def elabora_file_gml(zip_obj, nome_gml):
        aggiorna_progress(progress, f"Lettura di {os.path.basename(nome_gml)}...")
        temp_gml_path = None
        layer_gml = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".gml", delete=False) as temp_gml_file:
                temp_gml_path = temp_gml_file.name
                with zip_obj.open(nome_gml) as gml:
                    shutil.copyfileobj(gml, temp_gml_file, length=1024 * 1024)
            layer_gml = QgsVectorLayer(temp_gml_path, "temp_gml", "ogr")
            leggi_layer_gml(layer_gml, nome_gml)
        finally:
            layer_gml = None
            import gc
            import time
            gc.collect()
            if temp_gml_path and os.path.exists(temp_gml_path):
                for tentativo in range(3):
                    try:
                        os.remove(temp_gml_path)
                        break
                    except OSError as e:
                        if tentativo < 2:
                            time.sleep(0.05)
                        else:
                            QgsMessageLog.logMessage(
                                f"Impossibile rimuovere il file temporaneo {temp_gml_path}: {e}",
                                "NCR-CadastralGML",
                                Qgis.MessageLevel.Warning,
                            )

    def leggi_layer_gml(layer_gml, nome_gml):
        nonlocal crs_output, layer_particelle, layer_fogli
        if layer_gml.isValid():
            if crs_output is None:
                if target_layer and target_layer.crs().isValid():
                    crs_output = target_layer.crs()
                else:
                    crs_output = risolvi_crs_output(
                        crs_output_authid, layer_gml.crs(), layer_gml.extent(),
                        zip_regionale_path, transform_context=ctx
                    )
                layer_particelle = crea_layer_staging(campi_destinazione, crs_output)
                layer_fogli = crea_layer_staging(campi_fogli, crs_output)
            report["file_gml"] += 1
            trasformazione = crea_trasformazione(layer_gml.crs(), crs_output, ctx)
            
            idx_ref_gml = layer_gml.fields().lookupField("INSPIREID_LOCALID")
            if idx_ref_gml == -1:
                return

            for feat in layer_gml.getFeatures():
                report["lette"] += 1
                if report["lette"] % 25 == 0:
                    aggiorna_progress(progress, f"Lettura dei file GML ({report['file_gml']} file): "
                                                f"{report['lette']} elementi letti...")
                ref_val = feat.attribute(idx_ref_gml)
                if not ref_val:
                    report["senza_riferimento"] += 1
                    report["scarti"].append((f"(fid {feat.id()} in {nome_gml})", "riferimento mancante"))
                    continue

                ref_pulito = str(ref_val).strip().upper()
                is_foglio = ref_pulito.startswith("IT.AGE.MAP.")
                dati_ncr = None if is_foglio else parse_ncr(ref_val)
                if is_foglio:
                    dettagli = dettagli_foglio_mappa(ref_pulito)
                    if not dettagli:
                        report["fogli_non_validi"] += 1
                        report["scarti"].append((str(ref_val), "riferimento foglio di mappa non valido"))
                    elif not feat.hasGeometry() or feat.geometry().isEmpty():
                        report["scarti"].append((str(ref_val), "foglio di mappa con geometria nulla o vuota"))
                    else:
                        report["fogli_mappa"] += 1
                        foglio_feat = QgsFeature(campi_fogli)
                        foglio_feat.setGeometry(riproietta_geometria(feat.geometry(), trasformazione, ref_val))
                        foglio_feat.setAttributes(
                            [ref_val, timestamp_elaborazione] +
                            [dettagli.get(c) for c in campi_ncr if c != "particella"]
                        )
                        blocco_fogli.append(foglio_feat)
                        if len(blocco_fogli) >= 1000:
                            salva_blocco(layer_fogli, blocco_fogli)
                elif not dati_ncr or not dati_ncr.get('is_valid'):
                    report["non_valide"] += 1
                    report["scarti"].append((str(ref_val), "riferimento catastale non valido"))
                elif not feat.hasGeometry() or feat.geometry().isEmpty():
                    report["scarti"].append((str(ref_val), "geometria nulla o vuota"))
                else:
                    report["valide"] += 1
                    # Crea una feature già con lo schema di campi corretto
                    new_feat = QgsFeature(campi_destinazione)
                    new_feat.setGeometry(riproietta_geometria(feat.geometry(), trasformazione, ref_val))
                    
                    new_feat.setAttributes([
                        ref_val,
                        timestamp_elaborazione,
                        dati_ncr.get("codice_istat"),
                        dati_ncr.get("regione"),
                        dati_ncr.get("provincia"),
                        dati_ncr.get("comune"),
                        dati_ncr.get("sezione"),
                        str(dati_ncr.get("foglio")) if dati_ncr.get("foglio") is not None else NULL,
                        dati_ncr.get("allegato"),
                        dati_ncr.get("sviluppo"),
                        str(dati_ncr.get("particella")) if dati_ncr.get("particella") is not None else NULL,
                    ])
                    blocco_particelle.append(new_feat)
                    if len(blocco_particelle) >= 1000:
                        salva_blocco(layer_particelle, blocco_particelle)

    trovato_comune = False
    aggiorna_progress(progress, "Ricerca del comune nello ZIP regionale...", None, 0)
    with zipfile.ZipFile(zip_regionale_path, 'r') as main_zip:
        for nome_prov_zip in (f for f in main_zip.namelist() if f.lower().endswith('.zip')):
            if provincia and provincia != "ALL" and os.path.basename(nome_prov_zip)[:-4].upper() != provincia:
                continue
            with apri_zip_annidato(main_zip, nome_prov_zip) as prov_zip:
                for nome_comune_zip in (f for f in prov_zip.namelist() if f.lower().endswith('.zip')):
                    if cod_target != "ALL" and cod_target.upper() not in nome_comune_zip.upper():
                        continue

                    trovato_comune = True
                    with apri_zip_annidato(prov_zip, nome_comune_zip) as zip_comune:
                        for nome_foglio_zip in (f for f in zip_comune.namelist() if f.lower().endswith('.zip')):
                            with apri_zip_annidato(zip_comune, nome_foglio_zip) as zip_foglio:
                                for gml_name in (f for f in zip_foglio.namelist() if f.lower().endswith('.gml') and not f.lower().endswith('_pt.gml')):
                                    elabora_file_gml(zip_foglio, gml_name)
                        for gml_name in (f for f in zip_comune.namelist() if f.lower().endswith('.gml') and not f.lower().endswith('_pt.gml')):
                            elabora_file_gml(zip_comune, gml_name)
                    if cod_target != "ALL":
                        break
            if trovato_comune and cod_target != "ALL":
                break

    if not trovato_comune:
        raise Exception(f"MODULO A: Il Codice Belfiore '{cod_target}' non è stato trovato nello ZIP della Regione selezionata.")

    if not report["valide"]:
        raise Exception(f"MODULO A: Nessuna particella vettoriale trovata per il Comune '{cod_target}'.")

    salva_blocco(layer_particelle, blocco_particelle)
    salva_blocco(layer_fogli, blocco_fogli)
    titolo_layer = nome_layer_custom if nome_layer_custom else f"Catasto_{cod_target}"
    nome_fogli = f"{target_layer.name() if target_layer else titolo_layer} - Fogli di mappa"
    gpkg_fogli = gpkg_path
    if target_layer and not target_layer_fogli and target_layer.providerType() == "ogr":
        sorgente = target_layer.source().split("|")[0]
        if sorgente.lower().endswith(".gpkg"):
            gpkg_fogli = sorgente
    destinazioni = []
    if gpkg_path and not target_layer:
        destinazioni.append((gpkg_path, titolo_layer))
    if report["fogli_mappa"] and gpkg_fogli and not target_layer_fogli:
        destinazioni.append((gpkg_fogli, nome_fogli))
    if not conferma_gia_chiesta and not conferma_sovrascritture(destinazioni, progress):
        raise ProcessoAnnullato()

    aggiorna_progress(progress, "Preparazione al salvataggio...")
    if progress is not None and hasattr(progress, "setCancelButton"):
        progress.setCancelButton(None)
        aggiorna_progress(progress, "Salvataggio in corso...", annullabile=False)
    try:
        res_part = scrivi_su_destinazione(layer_particelle, titolo_layer, gpkg_path,
                                          target_layer, None, True, progress, "Particelle",
                                          aggiungi_al_progetto=aggiungi_al_progetto,
                                          transform_context=ctx)
        if "layer_da_aggiungere" in res_part:
            report.setdefault("layers_da_aggiungere", []).append(res_part["layer_da_aggiungere"])
        if "stile_da_applicare" in res_part:
            report.setdefault("stili_da_applicare", []).append(res_part["stile_da_applicare"])
        report.update(aggiunte=res_part["aggiunte"], duplicate=res_part["duplicate"], layer_totale=res_part["totale"])
        report["scarti"].extend(res_part["scarti"])

        if report["fogli_mappa"]:
            res_fogli = scrivi_su_destinazione(layer_fogli, nome_fogli, gpkg_fogli,
                                               target_layer_fogli, ["stile_fogli.qml"], False, progress, "Fogli di mappa",
                                               aggiungi_al_progetto=aggiungi_al_progetto,
                                               transform_context=ctx)
            if "layer_da_aggiungere" in res_fogli:
                report.setdefault("layers_da_aggiungere", []).append(res_fogli["layer_da_aggiungere"])
            if "stile_da_applicare" in res_fogli:
                report.setdefault("stili_da_applicare", []).append(res_fogli["stile_da_applicare"])
            report.update(fogli_aggiunti=res_fogli["aggiunte"], fogli_duplicati=res_fogli["duplicate"],
                          layer_fogli=res_fogli["layer"].name(), fogli_totale=res_fogli["totale"])
            report["scarti"].extend((r, f"foglio: {m}") for r, m in res_fogli["scarti"])
    except Exception as e:
        raise RuntimeError(f"Errore durante il salvataggio; potrebbero essere presenti dati parziali. "
                           f"Verificare le destinazioni prima di riprovare: {e}") from e

    return res_part["layer"], report
