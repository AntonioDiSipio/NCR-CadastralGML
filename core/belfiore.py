# NCR/core/belfiore.py

import os
import json
import tempfile
import urllib.request
from qgis.core import QgsMessageLog, Qgis

GITHUB_RAW_URL = "https://raw.githubusercontent.com/AntonioDiSipio/codici_comuni/refs/heads/main/comuni_belfiore.json"

def percorso_cache_comuni():
    base_dir = os.path.dirname(os.path.dirname(__file__))
    return os.path.join(base_dir, "cache", "comuni_belfiore_cache.json")

def valida_dati_comuni(data):
    if not isinstance(data, list) or not data:
        raise ValueError("L'elenco dei comuni è vuoto o non è una lista.")
    if any(not isinstance(item, dict) or not isinstance(item.get("codice_belfiore"), str)
           or not item["codice_belfiore"].strip() for item in data):
        raise ValueError("L'elenco dei comuni contiene record senza un codice Belfiore valido.")
    if not any(item.get("nome") for item in data):
        raise ValueError("L'elenco dei comuni non contiene nomi.")
    return data

def salva_cache_comuni(cache_file, raw_data):
    file_parziale = None
    try:
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(cache_file),
                                         prefix="comuni_belfiore_", suffix=".part", delete=False) as file:
            file_parziale = file.name
            file.write(raw_data)
        os.replace(file_parziale, cache_file)
        file_parziale = None
    finally:
        if file_parziale and os.path.exists(file_parziale):
            try:
                os.remove(file_parziale)
            except OSError as e:
                QgsMessageLog.logMessage(f"Impossibile rimuovere la cache temporanea {file_parziale}: {e}",
                                         "NCR-CadastralGML", Qgis.MessageLevel.Warning)

def carica_dati_comuni_remote():
    """Scarica il file comuni_belfiore.json da GitHub e restituisce le mappe territoriali."""
    cache_file = percorso_cache_comuni()
    data = None

    try:
        QgsMessageLog.logMessage("Download comuni_belfiore.json da GitHub in corso...", "NCR-CadastralGML", Qgis.MessageLevel.Info)
        req = urllib.request.Request(GITHUB_RAW_URL, headers={'User-Agent': 'QGIS-Plugin-NCR'})
        with urllib.request.urlopen(req, timeout=5) as response:
            raw_data = response.read().decode('utf-8')
            data = valida_dati_comuni(json.loads(raw_data))
    except (OSError, UnicodeError, ValueError) as e:
            QgsMessageLog.logMessage(f"Impossibile caricare i comuni da GitHub ({e}). Uso cache...", "NCR-CadastralGML", Qgis.MessageLevel.Warning)

    if data is not None:
            try:
                salva_cache_comuni(cache_file, raw_data)
            except OSError as e:
                QgsMessageLog.logMessage(f"Impossibile aggiornare la cache dei comuni: {e}", "NCR-CadastralGML", Qgis.MessageLevel.Warning)
    else:
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    data = valida_dati_comuni(json.load(f))
            except (OSError, UnicodeError, ValueError) as e:
                QgsMessageLog.logMessage(f"Dati dei comuni non disponibili: cache non leggibile o non valida ({e}).",
                                         "NCR-CadastralGML", Qgis.MessageLevel.Warning)
                data = []

    mappa_comuni, mappa_istat, mappa_provincia, mappa_regione, nome_to_belfiore = {}, {}, {}, {}, {}

    for item in data:
        codice = item.get("codice_belfiore")
        nome = item.get("nome")
        istat = item.get("codice_istat")
        prov = item.get("provincia")
        reg = item.get("regione")
        
        if codice:
            key = str(codice).strip().upper()
            if nome: mappa_comuni[key] = str(nome).strip()
            if nome: nome_to_belfiore[str(nome).strip().upper()] = key
            if istat is not None: mappa_istat[key] = str(istat).strip()
            if prov is not None and str(prov).lower() != "null": mappa_provincia[key] = str(prov).strip().upper()
            if reg: mappa_regione[key] = str(reg).strip()

    return mappa_comuni, mappa_istat, mappa_provincia, mappa_regione, nome_to_belfiore

# Inizializzazione globale all'import
MAPPA_COMUNI, MAPPA_ISTAT, MAPPA_PROVINCIA, MAPPA_REGIONE, NOME_TO_BELFIORE = carica_dati_comuni_remote()