# NCR/processing/extractor_taf_dis.py
"""Modulo C: importazione Punti Fiduciali (TAF) e Distanze Misurate (DIS).

Allineato a maps.disipio.io:
- Chiave canonica PF (con allegato e sezione normalizzati) e deduplica per pf_key / measure_key
- Verifica geografica BBOX Italia (5..20 E, 35..48 N) per intercettare centri Cassini errati
- Risoluzione automatica reale fuso UTM 32N / 33N dalla longitudine media dei PF estratti
- Statistiche complete DIS (Num_Misure, Dist_Ult, Dist_Media, Dist_Min, Dist_Max, Range_Mis, Dist_TAF, Scarto, SQM_Min)
- Etichetta stile maps.disipio.io: "(N mis.)\\n...ultime 5 per data...\\n+K altre"
- Azione nativa QGIS sul layer PF per scaricare e aprire la Scheda Monografica PDF AdE
"""

import os
import zipfile
from qgis.PyQt.QtCore import QMetaType
from qgis.PyQt.QtWidgets import QApplication, QMessageBox
from qgis.core import (
    NULL, Qgis, QgsAction, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsDistanceArea, QgsFeature, QgsField, QgsFields, QgsGeometry, QgsMessageLog,
    QgsPointXY, QgsProject, QgsRectangle, QgsVectorFileWriter, QgsVectorLayer,
)
from qgis.utils import iface

from ..core.belfiore import MAPPA_COMUNI, MAPPA_PROVINCIA, MAPPA_REGIONE, NOME_TO_BELFIORE
from ..core.taf_dis import (
    CASSINI_CENTERS, CASSINI_OVERRIDES_BY_BELFIORE,
    ITALY_LAT_RANGE, ITALY_LON_RANGE,
    classify_coordinate_system, parse_dis_line, parse_taf_line,
    raccogli_file_sorgente,
)
from .extractor_feature import (
    ProgressDialogNCR, aggiungi_features_veloce, aggiungi_layer_al_progetto,
    applica_stile_qml, conferma_sovrascritture, risolvi_crs_output,
)


def _crea_crs_cassini(centro_id: int) -> QgsCoordinateReferenceSystem:
    entry = CASSINI_CENTERS.get(centro_id)
    if not entry:
        raise ValueError(f"Centro Cassini-Soldner non valido: {centro_id}")
    crs = QgsCoordinateReferenceSystem.fromProj(entry[1])
    if not crs.isValid():
        raise ValueError(f"Impossibile inizializzare il CRS Cassini {centro_id}: {entry[0]}")
    return crs


def _risolvi_filtro_comuni(comune_input: str) -> set[str]:
    """Accetta codice Belfiore ('F196'), etichetta 'MIGLIANICO (F196)', nome comune o lista separata da virgola."""
    raw = (comune_input or "").strip()
    if not raw or "---" in raw:
        return set()
    codici = set()
    for token in raw.split(","):
        t = token.strip()
        if not t:
            continue
        if "(" in t and ")" in t:
            t = t.split("(")[-1].split(")")[0].strip()
        t_up = t.upper()
        if len(t_up) == 4 and t_up in MAPPA_COMUNI:
            codici.add(t_up)
        elif t_up in NOME_TO_BELFIORE:
            codici.add(NOME_TO_BELFIORE[t_up])
        elif len(t_up) == 4 and t_up[0].isalpha() and t_up[1:].isdigit():
            codici.add(t_up)
        else:
            raise ValueError(f"Comune o codice Belfiore non riconosciuto: '{token.strip()}'")
    return codici


def _configura_azione_monografia_e_maptip(layer_taf: QgsVectorLayer):
    """Aggiunge l'azione Python per aprire il PDF della Monografia AdE e il Map Tip HTML."""
    pkg_root = __name__.split(".")[0]
    codice_azione = (
        f"from {pkg_root}.core.taf_dis import apri_monografia_qgis\n"
        "apri_monografia_qgis('[% \"Cod_Belf\" %]', '[% \"Sez\" %]', '[% \"Foglio\" %]', "
        "'[% \"Allegato\" %]', '[% \"Fiduciale\" %]')"
    )
    try:
        azione = QgsAction(
            QgsAction.ActionType.GenericPython,
            "📄 Apri Scheda Monografica PDF (AdE)",
            codice_azione,
            "",
            False,
            "Scarica e apre il PDF ufficiale della monografia dal portale Agenzia delle Entrate",
            {"Canvas", "Feature", "Field"},
        )
        layer_taf.actions().addAction(azione)
    except Exception as e:
        QgsMessageLog.logMessage(f"Impossibile registrare QgsAction monografia: {e}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)

    layer_taf.setMapTipTemplate(
        "<div style='font-family:Segoe UI,Arial;font-size:11px;padding:4px;'>"
        "<b>PF [% \"Fiduciale\" %]</b> — Foglio <b>[% \"Foglio\" %][% \"Allegato\" %]</b>"
        "[% if(\"Sez\" != '', ' (Sez. ' || \"Sez\" || ')', '') %]<br/>"
        "Comune: <b>[% coalesce(\"comune\", \"Cod_Belf\") %]</b> ([% \"Cod_Belf\" %])<br/>"
        "[% if(\"Particella\" != '', 'Particella: ' || \"Particella\" || '<br/>', '') %]"
        "[% if(\"Quota\" IS NOT NULL, 'Quota: <b>' || format_number(\"Quota\", 2) || ' m</b><br/>', '') %]"
        "Attendibilità: [% coalesce(\"Attendibilita\", '-') %] | Origine: [% \"CRS_Orig\" %]<br/>"
        "<i>[% \"Monografia\" %]</i>"
        "</div>"
    )


def _configura_maptip_dis(layer_dis: QgsVectorLayer):
    layer_dis.setMapTipTemplate(
        "<div style='font-family:Segoe UI,Arial;font-size:11px;padding:4px;'>"
        "<b>[% \"ID_FID_1\" %] ↔ [% \"ID_FID_2\" %]</b><br/>"
        "Misurate DIS: <b>[% \"Num_Misure\" %]</b> | Media: <b>[% format_number(\"Dist_Media\", 3) %] m</b><br/>"
        "Distanza TAF: <b>[% format_number(\"Dist_TAF\", 3) %] m</b> | "
        "Scarto: <b>[% format_number(\"Scarto\", 3) %] m</b><br/>"
        "<pre style='margin:4px 0 0 0;font-size:10px;'>[% \"Misure_Dett\" %]</pre>"
        "</div>"
    )


def _collega_filtro_selezione_dis(layer_taf: QgsVectorLayer, layer_dis: QgsVectorLayer):
    """Mostra le linee e le etichette DIS solo per i Punti Fiduciali selezionati (come maps.disipio.io)."""
    def _aggiorna_dis(*_args):
        if not layer_taf or not layer_dis:
            return
        keys = [str(f.attribute("pf_key")) for f in layer_taf.selectedFeatures() if f.attribute("pf_key")]
        if not keys:
            layer_dis.setSubsetString("1 = 0")
        elif len(keys) == 1:
            k = keys[0].replace("'", "''")
            layer_dis.setSubsetString(f"\"PF1_Key\" = '{k}' OR \"PF2_Key\" = '{k}'")
        else:
            in_list = ", ".join("'" + k.replace("'", "''") + "'" for k in keys)
            layer_dis.setSubsetString(f"\"PF1_Key\" IN ({in_list}) AND \"PF2_Key\" IN ({in_list})")
        layer_dis.triggerRepaint()

    layer_taf.selectionChanged.connect(_aggiorna_dis)
    _aggiorna_dis()


def _salva_layer_output(mem_layer, nome, gpkg_path, transform_context):
    if gpkg_path:
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = nome
        if not os.path.exists(gpkg_path):
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
        else:
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
        res = QgsVectorFileWriter.writeAsVectorFormatV3(mem_layer, gpkg_path, transform_context, options)
        if res[0] != QgsVectorFileWriter.WriterError.NoError:
            raise RuntimeError(f"Errore scrittura GeoPackage ({res[0]}): {res[1]}")
        return QgsVectorLayer(f"{gpkg_path}|layername={nome}", nome, "ogr")
    mem_layer.setName(nome)
    return mem_layer


def esegui_estrazione_taf_dis(taf_path: str, dis_path: str = "", cassini_id: int = 14,
                              crs_output_authid: str = "AUTO", gpkg_path: str = "",
                              comune_belfiore: str = ""):
    """Importa file TAF (e opzionalmente DIS, anche da archivi .ZIP) creando i layer QGIS."""
    if not taf_path or not os.path.isfile(taf_path):
        raise ValueError("Selezionare un file TAF (o archivio ZIP) valido.")

    belf_set = _risolvi_filtro_comuni(comune_belfiore)
    ctx = QgsProject.instance().transformContext()
    crs_wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")

    taf_files, clean_taf = raccogli_file_sorgente(taf_path, "taf")
    dis_files, clean_dis = raccogli_file_sorgente(dis_path, "dis") if (dis_path and os.path.isfile(dis_path)) else ([], [])
    # Se l'utente ha passato uno ZIP unico contenente sia TAF che DIS nel campo TAF, raccogli anche eventuali DIS
    if not dis_files and zipfile.is_zipfile(taf_path):
        dis_extra, clean_extra = raccogli_file_sorgente(taf_path, "dis")
        dis_files.extend(dis_extra)
        clean_dis.extend(clean_extra)

    cleanup_all = clean_taf + clean_dis
    progress = ProgressDialogNCR("Modulo C: lettura Punti Fiduciali (TAF)...", "Annulla", 0, 0, iface.mainWindow())
    progress.setWindowTitle("NCR-CadastralGML - Importazione TAF / DIS")
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    progress.show()

    try:
        if not taf_files:
            raise ValueError("Nessun file .TAF valido trovato nel percorso selezionato.")

        # 1. Parsing e deduplica TAF per pf_key + verifica BBOX Italia in EPSG:4326
        crs_src_map = {}
        ct_to_4326 = {}
        pf_records = {}  # pf_key -> (rec, crs_key, crs_label, lon, lat)

        righe_taf_lette = 0
        scartate_taf = 0
        fuori_italia = 0
        aggiornati_taf = 0

        for tf_path in taf_files:
            with open(tf_path, "r", encoding="latin-1", errors="replace") as f:
                for line in f:
                    if not line.strip():
                        continue
                    righe_taf_lette += 1
                    if righe_taf_lette % 1000 == 0:
                        progress.setLabelText(f"Modulo C: lettura TAF ({righe_taf_lette} righe)...")
                        QApplication.processEvents()
                        if progress.wasCanceled():
                            iface.messageBar().pushMessage(
                                "NCR-CadastralGML", "Importazione TAF/DIS annullata.",
                                Qgis.MessageLevel.Warning, 5,
                            )
                            return None

                    rec = parse_taf_line(line)
                    if not rec:
                        scartate_taf += 1
                        continue
                    if belf_set and rec["Cod_Belf"] not in belf_set:
                        continue

                    east = rec["Est_geom"]
                    north = rec["Nord_geom"]
                    src_kind = classify_coordinate_system(east, north)
                    if not src_kind:
                        scartate_taf += 1
                        continue

                    if src_kind == "CASSINI":
                        cid = CASSINI_OVERRIDES_BY_BELFIORE.get(rec["Cod_Belf"], cassini_id)
                        crs_key = f"CASSINI:{cid}"
                        crs_label = f"Cassini-Soldner #{cid}"
                        if crs_key not in crs_src_map:
                            crs_src_map[crs_key] = _crea_crs_cassini(cid)
                            ct_to_4326[crs_key] = QgsCoordinateTransform(crs_src_map[crs_key], crs_wgs84, ctx)
                    else:
                        crs_key = src_kind
                        crs_label = src_kind
                        if crs_key not in crs_src_map:
                            crs_src_map[crs_key] = QgsCoordinateReferenceSystem(src_kind)
                            ct_to_4326[crs_key] = QgsCoordinateTransform(crs_src_map[crs_key], crs_wgs84, ctx)

                    try:
                        pt_geo = ct_to_4326[crs_key].transform(QgsPointXY(east, north))
                    except Exception:
                        scartate_taf += 1
                        continue

                    lon, lat = pt_geo.x(), pt_geo.y()
                    if not (ITALY_LON_RANGE[0] <= lon <= ITALY_LON_RANGE[1]
                            and ITALY_LAT_RANGE[0] <= lat <= ITALY_LAT_RANGE[1]):
                        fuori_italia += 1
                        continue

                    if rec["pf_key"] in pf_records:
                        aggiornati_taf += 1
                    pf_records[rec["pf_key"]] = (rec, crs_key, crs_label, lon, lat)

        if not pf_records:
            if fuori_italia > 0:
                raise ValueError(
                    f"Tutti i {fuori_italia} punti estratti ricadono fuori dall'Italia: "
                    "verifica di aver selezionato il Centro Cassini-Soldner corretto per questa provincia."
                )
            if belf_set:
                raise ValueError(f"Nessun Punto Fiduciale trovato per il Comune selezionato ({', '.join(sorted(belf_set))}).")
            raise ValueError("Nessun Punto Fiduciale valido trovato nel file TAF.")

        # 2. Determina il CRS di destinazione (in AUTO usa l'estensione reale WGS84 dei PF estratti)
        lons = [v[3] for v in pf_records.values()]
        lats = [v[4] for v in pf_records.values()]
        bbox_wgs84 = QgsRectangle(min(lons), min(lats), max(lons), max(lats))
        crs_dest = risolvi_crs_output(crs_output_authid, crs_wgs84, bbox_wgs84, transform_context=ctx)

        ct_to_dest = {
            k: (None if crs_s == crs_dest else QgsCoordinateTransform(crs_s, crs_dest, ctx))
            for k, crs_s in crs_src_map.items()
        }

        # 3. Costruzione layer Punti Fiduciali (mantiene Cod_Belf, Foglio, Fiduciale per stile_taf.qml)
        campi_taf = QgsFields()
        for nome_c, tipo_c in [
            ("pf_key", QMetaType.Type.QString),
            ("ID_FID", QMetaType.Type.QString),
            ("Cod_Belf", QMetaType.Type.QString),
            ("comune", QMetaType.Type.QString),
            ("provincia", QMetaType.Type.QString),
            ("regione", QMetaType.Type.QString),
            ("Sez", QMetaType.Type.QString),
            ("Foglio", QMetaType.Type.QString),
            ("Allegato", QMetaType.Type.QString),
            ("Fiduciale", QMetaType.Type.QString),
            ("Particella", QMetaType.Type.QString),
            ("Monografia", QMetaType.Type.QString),
            ("Nord", QMetaType.Type.QString),
            ("Est", QMetaType.Type.QString),
            ("Quota", QMetaType.Type.Double),
            ("Attendibilita", QMetaType.Type.Int),
            ("CRS_Orig", QMetaType.Type.QString),
            ("Foglio_Orig", QMetaType.Type.QString),
            ("Alleg_Orig", QMetaType.Type.QString),
            ("Fid_Orig", QMetaType.Type.QString),
            ("Data_Agg", QMetaType.Type.QString),
            ("Causale", QMetaType.Type.QString),
            ("Monogr_Alt", QMetaType.Type.QString),
            ("Attend_Alt", QMetaType.Type.Int),
        ]:
            campi_taf.append(QgsField(nome_c, tipo_c))

        layer_taf = QgsVectorLayer("Point", "staging_taf", "memory")
        layer_taf.setCrs(crs_dest)
        layer_taf.dataProvider().addAttributes(list(campi_taf))
        layer_taf.updateFields()

        punti_per_key = {}  # pf_key -> (QgsPointXY in crs_dest, ID_FID, Cod_Belf)
        features_taf = []

        for pf_key, (rec, crs_key, crs_label, _lon, _lat) in pf_records.items():
            pt_src = QgsPointXY(rec["Est_geom"], rec["Nord_geom"])
            ct_d = ct_to_dest[crs_key]
            pt_out = ct_d.transform(pt_src) if ct_d is not None else pt_src

            belf = rec["Cod_Belf"]
            nome_com = MAPPA_COMUNI.get(belf, belf)
            prov_sigla = MAPPA_PROVINCIA.get(belf, "")
            reg_nome = MAPPA_REGIONE.get(belf, "")

            feat = QgsFeature(campi_taf)
            feat.setGeometry(QgsGeometry.fromPointXY(pt_out))
            feat.setAttributes([
                pf_key,
                rec["ID_FID"],
                belf,
                nome_com,
                prov_sigla,
                reg_nome,
                rec["Sez"],
                rec["Foglio"],
                rec["Allegato"],
                rec["Fiduciale"],
                rec["Particella"] or NULL,
                rec["Monografia"] or NULL,
                rec["Nord"],
                rec["Est"],
                rec["Quota"] if rec["Quota"] is not None else NULL,
                rec["Attendibilita"] if rec["Attendibilita"] is not None else NULL,
                crs_label,
                rec["Foglio_Orig"] or NULL,
                rec["Alleg_Orig"] or NULL,
                rec["Fid_Orig"] or NULL,
                rec["Data_Agg"] or NULL,
                rec["Causale"] or NULL,
                rec["Monogr_Alt"] or NULL,
                rec["Attend_Alt"] if rec["Attend_Alt"] is not None else NULL,
            ])
            features_taf.append(feat)
            punti_per_key[pf_key] = (pt_out, rec["ID_FID"], belf, prov_sigla, reg_nome)

        aggiungi_features_veloce(layer_taf.dataProvider(), features_taf)
        layer_taf.updateExtents()

        # Nome descrittivo del layer
        if len(belf_set) == 1:
            b_unico = next(iter(belf_set))
            prefisso_nome = f"{b_unico} - {MAPPA_COMUNI.get(b_unico, b_unico)}"
        elif belf_set:
            prefisso_nome = "_".join(sorted(belf_set))
        else:
            prefisso_nome = os.path.splitext(os.path.basename(taf_path))[0]
        nome_layer_taf = f"{prefisso_nome} - Punti Fiduciali"
        nome_layer_dis = f"{prefisso_nome} - Distanze DIS"

        # 4. Parsing e aggregazione DIS (con deduplica per measure_key e statistiche complete)
        feats_dis = []
        righe_dis_lette = 0
        dis_uniche_collegate = 0
        dis_duplicate = 0

        if dis_files:
            campi_dis = QgsFields()
            for nome_cd, tipo_cd in [
                ("PF1_Key", QMetaType.Type.QString),
                ("PF2_Key", QMetaType.Type.QString),
                ("ID_FID_1", QMetaType.Type.QString),
                ("ID_FID_2", QMetaType.Type.QString),
                ("Comune_1", QMetaType.Type.QString),
                ("Comune_2", QMetaType.Type.QString),
                ("provincia", QMetaType.Type.QString),
                ("regione", QMetaType.Type.QString),
                ("Num_Misure", QMetaType.Type.Int),
                ("Dist_Ult", QMetaType.Type.Double),
                ("Dist_Media", QMetaType.Type.Double),
                ("Dist_Min", QMetaType.Type.Double),
                ("Dist_Max", QMetaType.Type.Double),
                ("Range_Mis", QMetaType.Type.Double),
                ("Dist_TAF", QMetaType.Type.Double),
                ("Scarto", QMetaType.Type.Double),
                ("SQM_Min", QMetaType.Type.Double),
                ("Ult_Prot", QMetaType.Type.QString),
                ("Misure_Dett", QMetaType.Type.QString),
                ("Etichetta", QMetaType.Type.QString),
            ]:
                campi_dis.append(QgsField(nome_cd, tipo_cd))

            da = QgsDistanceArea()
            da.setSourceCrs(crs_dest, ctx)
            da.setEllipsoid("GRS80")

            seen_measures = set()
            gruppi_dis = {}

            for df_path in dis_files:
                with open(df_path, "r", encoding="latin-1", errors="replace") as fd:
                    for line in fd:
                        if not line.strip():
                            continue
                        righe_dis_lette += 1
                        if righe_dis_lette % 5000 == 0:
                            progress.setLabelText(f"Modulo C: lettura DIS ({righe_dis_lette} righe)...")
                            QApplication.processEvents()
                            if progress.wasCanceled():
                                iface.messageBar().pushMessage(
                                    "NCR-CadastralGML", "Importazione TAF/DIS annullata.",
                                    Qgis.MessageLevel.Warning, 5,
                                )
                                return None

                        d = parse_dis_line(line)
                        if not d:
                            continue
                        k1, k2 = d["pf1_key"], d["pf2_key"]
                        if k1 == k2 or k1 not in punti_per_key or k2 not in punti_per_key:
                            continue

                        m_key = d["measure_key"]
                        if m_key in seen_measures:
                            dis_duplicate += 1
                            continue
                        seen_measures.add(m_key)
                        dis_uniche_collegate += 1

                        edge_key = (k1, k2) if k1 <= k2 else (k2, k1)
                        if edge_key not in gruppi_dis:
                            info1 = punti_per_key[edge_key[0]]
                            info2 = punti_per_key[edge_key[1]]
                            gruppi_dis[edge_key] = {
                                "k1": edge_key[0],
                                "k2": edge_key[1],
                                "p1": info1[0],
                                "p2": info2[0],
                                "id1": info1[1],
                                "id2": info2[1],
                                "belf1": info1[2],
                                "belf2": info2[2],
                                "prov": info1[3] or info2[3],
                                "reg": info1[4] or info2[4],
                                "misure": [],
                            }
                        gruppi_dis[edge_key]["misure"].append(
                            (d["Anno"], d["Protocollo"], d["Distanza"], d["Scarto_QM"])
                        )

            for g in gruppi_dis.values():
                # Ordina dalla più recente alla più vecchia per (Anno, Protocollo)
                ordinate = sorted(g["misure"], key=lambda x: (x[0], x[1]), reverse=True)
                valori = [m[2] for m in ordinate]
                sqms = [m[3] for m in ordinate if m[3] is not None]
                count_m = len(ordinate)

                dist_taf = round(da.measureLine(g["p1"], g["p2"]), 3)
                dist_ult = round(ordinate[0][2], 3)
                dist_media = round(sum(valori) / count_m, 3)
                dist_min = round(min(valori), 3)
                dist_max = round(max(valori), 3)
                range_mis = round(dist_max - dist_min, 3)
                scarto = round(dist_media - dist_taf, 3)
                sqm_min = round(min(sqms), 3) if sqms else NULL
                ult_prot = ordinate[0][1] or NULL

                # Etichetta compatta stile maps.disipio.io: "(N mis.)" + ultime 5 + "+K altre"
                top5 = ordinate[:5]
                righe_lbl = [f"({count_m} mis.)"] + [f"{m[2]:.3f} m" for m in top5]
                if count_m > 5:
                    righe_lbl.append(f"+{count_m - 5} altre")
                etichetta = "\n".join(righe_lbl)

                # Dettaglio completo per Identify / Map Tip
                righe_dett = []
                for anno_m, prot_m, val_m, sqm_m in ordinate:
                    s_txt = f" (±{sqm_m:.3f})" if sqm_m is not None else ""
                    p_txt = f" [{prot_m}]" if prot_m else ""
                    righe_dett.append(f"{val_m:.3f} m{s_txt}{p_txt}")
                misure_dett = "\n".join(righe_dett)

                f_dis = QgsFeature(campi_dis)
                f_dis.setGeometry(QgsGeometry.fromPolylineXY([g["p1"], g["p2"]]))
                f_dis.setAttributes([
                    g["k1"], g["k2"],
                    g["id1"], g["id2"],
                    MAPPA_COMUNI.get(g["belf1"], g["belf1"]),
                    MAPPA_COMUNI.get(g["belf2"], g["belf2"]),
                    g["prov"], g["reg"],
                    count_m, dist_ult, dist_media, dist_min, dist_max, range_mis,
                    dist_taf, scarto, sqm_min, ult_prot, misure_dett, etichetta,
                ])
                feats_dis.append(f_dis)

        progress.close()
        progress = None

        # Conferma eventuale sovrascrittura tabelle su GeoPackage
        if gpkg_path:
            dest_check = [(gpkg_path, nome_layer_taf)]
            if feats_dis:
                dest_check.append((gpkg_path, nome_layer_dis))
            if not conferma_sovrascritture(dest_check, iface.mainWindow()):
                iface.messageBar().pushMessage(
                    "NCR-CadastralGML", "Salvataggio annullato dall'utente.",
                    Qgis.MessageLevel.Warning, 5,
                )
                return None

        # 5. Salvataggio e aggiunta ordinata al progetto (Distanze DIS sotto, Punti Fiduciali sopra)
        count_tratte = 0
        out_dis = None
        if feats_dis:
            layer_dis = QgsVectorLayer("LineString", "staging_dis", "memory")
            layer_dis.setCrs(crs_dest)
            layer_dis.dataProvider().addAttributes(list(campi_dis))
            layer_dis.updateFields()
            aggiungi_features_veloce(layer_dis.dataProvider(), feats_dis)
            layer_dis.updateExtents()

            out_dis = _salva_layer_output(layer_dis, nome_layer_dis, gpkg_path, ctx)
            applica_stile_qml(out_dis, ["stile_dis.qml"], True)
            _configura_maptip_dis(out_dis)
            aggiungi_layer_al_progetto(out_dis, categoria="TAF - DIS")
            count_tratte = len(feats_dis)

        out_taf = _salva_layer_output(layer_taf, nome_layer_taf, gpkg_path, ctx)
        applica_stile_qml(out_taf, ["stile_taf.qml"], True)
        _configura_azione_monografia_e_maptip(out_taf)
        aggiungi_layer_al_progetto(out_taf, categoria="TAF - DIS")

        if out_dis is not None:
            _collega_filtro_selezione_dis(out_taf, out_dis)

        # Porta il layer Punti Fiduciali in cima rispetto a Distanze DIS nello stesso gruppo
        root = QgsProject.instance().layerTreeRoot()
        node_taf = root.findLayer(out_taf.id())
        if node_taf and node_taf.parent():
            parent_grp = node_taf.parent()
            clone = node_taf.clone()
            parent_grp.insertChildNode(0, clone)
            parent_grp.removeChildNode(node_taf)

        riepilogo = [
            f"Importazione Modulo C completata ({crs_dest.authid()}).",
            "",
            f"Righe TAF lette: {righe_taf_lette}",
            f"Punti Fiduciali caricati: {len(features_taf)}",
        ]
        if aggiornati_taf:
            riepilogo.append(f"Duplicati TAF aggiornati: {aggiornati_taf}")
        if fuori_italia:
            riepilogo.append(f"Scartati fuori Italia (verifica centro Cassini): {fuori_italia}")
        if scartate_taf:
            riepilogo.append(f"Righe TAF non valide/scartate: {scartate_taf}")
        if dis_files:
            riepilogo.extend([
                "",
                f"Righe DIS lette: {righe_dis_lette}",
                f"Misure DIS uniche collegate: {dis_uniche_collegate}",
                f"Tratte PF-PF create: {count_tratte}",
            ])
            if dis_duplicate:
                riepilogo.append(f"Misure DIS duplicate ignorate: {dis_duplicate}")
        riepilogo.extend([
            "",
            "💡 Suggerimento: fai tasto destro su un Punto Fiduciale con lo strumento Informazioni/Azioni "
            "e scegli '📄 Apri Scheda Monografica PDF (AdE)' per aprire la monografia ufficiale.",
        ])
        msg_finale = "\n".join(riepilogo)

        QgsMessageLog.logMessage(msg_finale, "NCR-CadastralGML", Qgis.MessageLevel.Info)
        QMessageBox.information(iface.mainWindow(), "Modulo C Completato", msg_finale)
        return len(features_taf), count_tratte, scartate_taf
    finally:
        if progress is not None:
            progress.close()
        for p_clean in cleanup_all:
            if p_clean and os.path.isfile(p_clean):
                try:
                    os.remove(p_clean)
                except OSError:
                    pass
