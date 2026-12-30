# NCR/core/taf_dis.py
"""Parser ufficiale, gestione archivi e Monografie PDF AdE per TAF (Punti Fiduciali) e DIS (Distanze Misurate).

Allineato alla logica di maps.disipio.io (taf_dis_import_lib.php, get_catasto.php, monografia_proxy.php).
"""

import html
import json
import os
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from typing import Optional

GAUSS_BOAGA_EASTING_RANGE = (1_000_000.0, 3_000_000.0)
GAUSS_BOAGA_NORTHING_RANGE = (3_500_000.0, 5_500_000.0)
GAUSS_BOAGA_ZONE_LIMIT = 2_000_000.0
LOCAL_COORDINATE_LIMIT = 1_000_000.0

ITALY_LON_RANGE = (5.0, 20.0)
ITALY_LAT_RANGE = (35.0, 48.0)

MONOGRAFIA_ADE_BASE = "https://www1.agenziaentrate.gov.it/servizi/Monografie/"
MONOGRAFIA_INDEX_TTL = 86400
MONOGRAFIA_PDF_TTL = 7 * 86400

CASSINI_CENTERS = {
    1: ("1 Vercelli (Punto Ideale) - Biella, Novara, VCO, VC", "+proj=cass +lat_0=45.45042576 +lon_0=8.20503948 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    2: ("2 Pordenone - Belluno, Udine, Venezia", "+proj=cass +lat_0=45.95458397 +lon_0=12.66047164 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    3: ("3 Monte Bronzone - Sondrio, Bergamo, Brescia, Cremona", "+proj=cass +lat_0=45.70905303 +lon_0=9.99074064 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    4: ("4 Lodi - Como, Milano, Parma, Piacenza", "+proj=cass +lat_0=45.31413505 +lon_0=9.50297431 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    5: ("5 Alessandria - Alessandria, Asti", "+proj=cass +lat_0=44.91472668 +lon_0=8.61134796 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    6: ("6 Monte Bignone - Imperia", "+proj=cass +lat_0=43.87352936 +lon_0=7.73372694 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    7: ("7 Forte Diamante - Genova, La Spezia, Savona, Parma", "+proj=cass +lat_0=44.46112587 +lon_0=8.93946834 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    8: ("8 Portonovo - Bologna, Ferrara, Forlì, Rimini, Ravenna, Rovigo", "+proj=cass +lat_0=44.53248216 +lon_0=11.75335874 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    9: ("9 Siena (Torre del Mangia) - Arezzo, Firenze, Grosseto, Livorno, Lucca, Pisa, Pistoia, Siena", "+proj=cass +lat_0=43.31828703 +lon_0=11.33221016 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    10: ("10 Urbino - Pesaro, Urbino", "+proj=cass +lat_0=43.72514932 +lon_0=12.63626776 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    11: ("11 Monte Pennino - Ascoli Piceno, Fermo, Macerata, Perugia, Arezzo", "+proj=cass +lat_0=43.10138543 +lon_0=12.88876541 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    12: ("12 Monte Mario - Frosinone, Latina, Roma, Viterbo, Terni", "+proj=cass +lat_0=41.92439627 +lon_0=12.45214521 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    13: ("13 Monte Ocre - L'Aquila, Rieti", "+proj=cass +lat_0=42.25645724 +lon_0=13.44313386 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    14: ("14 Monte Pietrereie (Monte Palombo) - Benevento, Campobasso, Chieti, Pescara, Isernia, Teramo", "+proj=cass +lat_0=41.6510226 +lon_0=14.25965522 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    16: ("16 Taranto (Cattedrale) - Taranto, Brindisi", "+proj=cass +lat_0=40.47618517 +lon_0=17.22847695 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    17: ("17 Lecce - Lecce, Brindisi, Taranto", "+proj=cass +lat_0=40.35195558 +lon_0=18.16922358 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    18: ("18 Monte Bruto - Cosenza, Catanzaro, Reggio Calabria", "+proj=cass +lat_0=39.14090145 +lon_0=16.42183592 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    19: ("19 Torre Titone - Trapani", "+proj=cass +lat_0=37.84805703 +lon_0=12.53962245 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    20: ("20 Monte Etna (Punta Lucia) - Messina, Catania", "+proj=cass +lat_0=37.76465593 +lon_0=14.9852708 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    21: ("21 Monte Castelluccio - Agrigento, Caltanissetta, Enna", "+proj=cass +lat_0=37.41597534 +lon_0=13.77923129 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    22: ("22 Mineo - Siracusa, Ragusa", "+proj=cass +lat_0=37.26699983 +lon_0=14.69242068 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    23: ("23 Sardegna (Punto Ideale) - Cagliari, Nuoro, Sassari", "+proj=cass +lat_0=40.0003912 +lon_0=9.1169511 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    24: ("24 Innsbruck - Trento, Bolzano", "+proj=cass +lat_0=47.26927415 +lon_0=11.39370656 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    27: ("27 Monte Cairo - Frosinone, Napoli", "+proj=cass +lat_0=41.54152292 +lon_0=13.76055843 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    28: ("28 Francolise - Napoli, Campobasso, Benevento", "+proj=cass +lat_0=41.18261872 +lon_0=14.06374347 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    29: ("29 Cancello (Castello) - Napoli", "+proj=cass +lat_0=40.84019413 +lon_0=14.43144708 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    30: ("30 Miradois (Capodimonte) - Napoli", "+proj=cass +lat_0=40.86365124 +lon_0=14.25552353 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    31: ("31 Monte Petrella - Frosinone, Latina", "+proj=cass +lat_0=41.32219558 +lon_0=13.6655907 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
    32: ("32 Marigliano - Napoli", "+proj=cass +lat_0=40.92522593 +lon_0=14.45600831 +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"),
}

CASSINI_OVERRIDES_BY_BELFIORE = {
    "B294": 13,  # Bussi sul Tirino -> Monte Ocre
}


def _to_float(val: str) -> Optional[float]:
    clean = (val or "").strip().replace(",", ".")
    if not clean:
        return None
    try:
        return float(clean)
    except ValueError:
        return None


def _to_int(val: str) -> Optional[int]:
    clean = (val or "").strip()
    if not clean or not re.match(r"^-?[0-9]+$", clean):
        return None
    return int(clean)


def norm_optional_code(val: Optional[str]) -> str:
    """Normalizza codici opzionali (sezione, allegato): '0' e '_' equivalgono ad assente."""
    clean = (val or "").strip().upper()
    if clean in ("", "0", "_"):
        return ""
    return clean


def norm_number_code(val: Optional[str], strip_pf_prefix: bool = False) -> str:
    """Normalizza foglio o numero PF rimuovendo eventuale prefisso 'PF' e zeri iniziali."""
    clean = (val or "").strip().upper()
    if strip_pf_prefix and clean.startswith("PF"):
        clean = clean[2:].strip()
    if not clean:
        return ""
    stripped = clean.lstrip("0")
    return stripped if stripped else "0"


def normalize_pf_key(cod_belf: str, sez: Optional[str], foglio: str,
                     allegato: Optional[str], fiduciale: str) -> str:
    """Chiave canonica PF identica a maps.disipio.io: BELF|SEZ|FOGLIO|ALLEGATO|PF."""
    belf = (cod_belf or "").strip().upper()
    sez_n = norm_optional_code(sez)
    fog_n = norm_number_code(foglio, False)
    all_n = norm_optional_code(allegato)
    pf_n = norm_number_code(fiduciale, True)
    return f"{belf}|{sez_n}|{fog_n}|{all_n}|{pf_n}"


def format_id_fid(cod_belf: str, sez: str, foglio: str, allegato: str, fiduciale: str) -> str:
    """ Costruisce l'identificativo leggibile del PF (es. PF14/0150/F196 o F196-15A-14)."""
    fog_str = f"{foglio}{allegato}" if allegato else foglio
    if sez:
        return f"{cod_belf}-{sez}-{fog_str}-{fiduciale}"
    return f"{cod_belf}-{fog_str}-{fiduciale}"


def classify_coordinate_system(east: float, north: float) -> Optional[str]:
    if (GAUSS_BOAGA_EASTING_RANGE[0] <= east <= GAUSS_BOAGA_EASTING_RANGE[1]
            and GAUSS_BOAGA_NORTHING_RANGE[0] <= north <= GAUSS_BOAGA_NORTHING_RANGE[1]):
        return "EPSG:3003" if east < GAUSS_BOAGA_ZONE_LIMIT else "EPSG:3004"
    if abs(east) < LOCAL_COORDINATE_LIMIT and abs(north) < LOCAL_COORDINATE_LIMIT:
        return "CASSINI"
    return None


def parse_taf_line(raw_line: str) -> Optional[dict]:
    """Parsa una riga del tracciato ufficiale TAF (posizioni fisse, inclusi campi altimetrici)."""
    line = raw_line.rstrip("\r\n")
    if len(line) < 126:
        return None

    cod_belf = line[0:4].strip().upper()
    sez = norm_optional_code(line[4:5])
    foglio_raw = line[6:10].strip()
    allegato = norm_optional_code(line[11:12])
    fid_raw = line[13:17].strip()

    if not cod_belf or not foglio_raw or not fid_raw:
        return None

    nord_val = _to_float(line[101:113])
    est_val = _to_float(line[114:126])
    if nord_val is None or est_val is None or (nord_val == 0.0 and est_val == 0.0):
        return None

    foglio_norm = norm_number_code(foglio_raw, False)
    fid_norm = norm_number_code(fid_raw, True)
    pf_key = normalize_pf_key(cod_belf, sez, foglio_raw, allegato, fid_raw)

    particella = line[18:29].strip()
    monografia = line[30:100].strip()
    attend = _to_int(line[127:129]) if len(line) >= 129 else None
    foglio_orig = line[130:134].strip() if len(line) >= 134 else ""
    alleg_orig = line[135:136].strip() if len(line) >= 136 else ""
    fid_orig = line[137:141].strip() if len(line) >= 141 else ""
    data_agg = line[142:148].strip() if len(line) >= 148 else ""
    causale = line[149:164].strip() if len(line) >= 164 else ""
    monogr_alt = line[165:235].strip() if len(line) >= 235 else (line[165:].strip() if len(line) > 165 else "")
    attend_alt = _to_int(line[236:238]) if len(line) >= 238 else None
    quota = _to_float(line[239:251]) if len(line) >= 240 else None

    return {
        "pf_key": pf_key,
        "ID_FID": format_id_fid(cod_belf, sez, foglio_norm, allegato, fid_norm),
        "Cod_Belf": cod_belf,
        "Sez": sez,
        "Foglio": foglio_norm,
        "Allegato": allegato,
        "Fiduciale": fid_norm,
        "Particella": particella,
        "Monografia": monografia,
        "Nord_geom": nord_val,
        "Est_geom": est_val,
        "Nord": f"{nord_val:.3f}",
        "Est": f"{est_val:.3f}",
        "Attendibilita": attend,
        "Foglio_Orig": foglio_orig,
        "Alleg_Orig": alleg_orig,
        "Fid_Orig": fid_orig,
        "Data_Agg": data_agg,
        "Causale": causale,
        "Monogr_Alt": monogr_alt,
        "Attend_Alt": attend_alt,
        "Quota": quota,
    }


def parse_dis_line(raw_line: str) -> Optional[dict]:
    """Parsa una riga del tracciato ufficiale DIS a posizioni fisse (identico a dis_parse_line in PHP)."""
    line = raw_line.rstrip("\r\n")
    if len(line) < 62:
        return None

    belf1 = line[0:4].strip().upper()
    sez1 = norm_optional_code(line[4:5])
    fog1_raw = line[6:10].strip()
    all1 = norm_optional_code(line[11:12])
    pf1_raw = line[13:17].strip()

    belf2 = line[18:22].strip().upper()
    sez2 = norm_optional_code(line[22:23])
    fog2_raw = line[24:28].strip()
    all2 = norm_optional_code(line[29:30])
    pf2_raw = line[31:35].strip()

    protocollo = line[36:52].strip()
    dist_val = _to_float(line[53:62])
    scarto_qm = _to_float(line[63:75]) if len(line) >= 64 else None

    if (not belf1 or not fog1_raw or not pf1_raw
            or not belf2 or not fog2_raw or not pf2_raw
            or dist_val is None or dist_val <= 0.0):
        return None

    fog1 = norm_number_code(fog1_raw, False)
    pf1 = norm_number_code(pf1_raw, True)
    fog2 = norm_number_code(fog2_raw, False)
    pf2 = norm_number_code(pf2_raw, True)

    pf1_key = normalize_pf_key(belf1, sez1, fog1_raw, all1, pf1_raw)
    pf2_key = normalize_pf_key(belf2, sez2, fog2_raw, all2, pf2_raw)
    measure_key = f"{pf1_key}::{pf2_key}::{protocollo}::{dist_val:.3f}"

    anno = 0
    m_anno = re.match(r"^((?:19|20)\d{2})", protocollo)
    if m_anno:
        anno = int(m_anno.group(1))

    return {
        "measure_key": measure_key,
        "pf1_key": pf1_key,
        "pf2_key": pf2_key,
        "ID_FID_1": format_id_fid(belf1, sez1, fog1, all1, pf1),
        "ID_FID_2": format_id_fid(belf2, sez2, fog2, all2, pf2),
        "Cod_Belf_1": belf1,
        "Cod_Belf_2": belf2,
        "Protocollo": protocollo,
        "Anno": anno,
        "Distanza": dist_val,
        "Scarto_QM": scarto_qm,
    }


def detect_text_kind(path: str) -> Optional[str]:
    """Rileva automaticamente se un file di testo è TAF o DIS leggendo le prime 20 righe."""
    try:
        with open(path, "r", encoding="latin-1", errors="replace") as f:
            for _ in range(20):
                line = f.readline()
                if not line:
                    break
                if not line.strip():
                    continue
                if parse_taf_line(line) is not None:
                    return "taf"
                if parse_dis_line(line) is not None:
                    return "dis"
    except OSError:
        return None
    return None


def raccogli_file_sorgente(source_path: str, expected_kind: str = "auto", _depth: int = 0) -> tuple[list[str], list[str]]:
    """Restituisce (file_estratti, file_temporanei_da_pulire) supportando anche archivi .ZIP annidati."""
    if _depth > 3 or not source_path or not os.path.isfile(source_path):
        return [], []

    files_out = []
    cleanup = []

    if zipfile.is_zipfile(source_path):
        with zipfile.ZipFile(source_path, "r") as zf:
            for entry in zf.namelist():
                if entry.endswith("/"):
                    continue
                base = os.path.basename(entry)
                ext = os.path.splitext(base)[1].lower().lstrip(".")
                if ext not in ("taf", "dis", "zip", "txt", "dat"):
                    continue
                tf = tempfile.NamedTemporaryFile(prefix="ncr_td_", suffix=f"_{base}", delete=False)
                tmp_path = tf.name
                tf.close()
                cleanup.append(tmp_path)
                with zf.open(entry) as src, open(tmp_path, "wb") as dst:
                    shutil.copyfileobj(src, dst, length=256 * 1024)

                if ext == "zip" or zipfile.is_zipfile(tmp_path):
                    sub_files, sub_clean = raccogli_file_sorgente(tmp_path, expected_kind, _depth + 1)
                    files_out.extend(sub_files)
                    cleanup.extend(sub_clean)
                    continue

                kind = "taf" if ext == "taf" else ("dis" if ext == "dis" else detect_text_kind(tmp_path))
                if kind and (expected_kind == "auto" or kind == expected_kind):
                    files_out.append(tmp_path)
        return files_out, cleanup

    ext = os.path.splitext(source_path)[1].lower().lstrip(".")
    kind = "taf" if ext == "taf" else ("dis" if ext == "dis" else (expected_kind if expected_kind != "auto" else detect_text_kind(source_path)))
    if kind and (expected_kind == "auto" or kind == expected_kind):
        files_out.append(source_path)
    return files_out, cleanup


def carica_province_ade() -> list:
    """Carica il catalogo province Agenzia delle Entrate da cache/province_ade.json."""
    base_dir = os.path.dirname(os.path.dirname(__file__))
    path = os.path.join(base_dir, "cache", "province_ade.json")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"File province_ade.json non trovato: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("Formato di province_ade.json non valido.")
    return data


def suggerisci_centro_cassini(provincia_nome: str) -> Optional[int]:
    """Suggerisce il centro Cassini-Soldner a partire dal nome della provincia."""
    needle = (provincia_nome or "").strip().lower()
    if not needle:
        return None
    aliases = {
        "forlì-cesena": "forlì",
        "pesaro e urbino": "pesaro",
        "verbano-cusio-ossola": "vco",
        "vercelli": "vc",
        "sud sardegna": "cagliari",
        "oristano": "cagliari",
        "barletta-andria-trani": "taranto",
    }
    search = aliases.get(needle, needle)
    for cid, (label, _) in CASSINI_CENTERS.items():
        parts = label.split(" - ", 1)
        provs = (parts[1] if len(parts) > 1 else label).lower()
        if search in provs:
            return cid
    return None


def trova_file_cache_provincia(cache_dir: str, sigla: str) -> tuple[str, str]:
    """Cerca eventuali file TAF_<SIGLA>* e DIS_<SIGLA>* già scaricati in cache_downloads."""
    taf_found, dis_found = "", ""
    if not cache_dir or not os.path.isdir(cache_dir) or not sigla:
        return "", ""
    pref_taf = f"TAF_{sigla.upper()}_"
    pref_dis = f"DIS_{sigla.upper()}_"
    alt_taf = f"TAF_{sigla.upper()}.txt"
    alt_dis = f"DIS_{sigla.upper()}.txt"
    for entry in os.scandir(cache_dir):
        if not entry.is_file():
            continue
        up = entry.name.upper()
        if not taf_found and (up.startswith(pref_taf) or up == alt_taf.upper()) and not up.endswith(".DL"):
            taf_found = entry.path
        elif not dis_found and (up.startswith(pref_dis) or up == alt_dis.upper()) and not up.endswith(".DL"):
            dis_found = entry.path
    return taf_found, dis_found


def scarica_taf_dis_ade(url: str, cache_dir: str, prefix: str, progress_cb=None) -> str:
    """Scarica un file TAF o DIS da Agenzia delle Entrate e restituisce il percorso locale estratto."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("www1.agenziaentrate.gov.it", "www.agenziaentrate.gov.it"):
        raise ValueError(f"URL Agenzia delle Entrate non consentito: {url}")

    os.makedirs(cache_dir, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NCR-CadastralGML/2.0)"})
    tmp_path = None
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with tempfile.NamedTemporaryFile(mode="wb", dir=cache_dir, prefix=f"{prefix}_", suffix=".dl", delete=False) as tf:
                tmp_path = tf.name
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    tf.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        progress_cb(downloaded, total)

        if not tmp_path or os.path.getsize(tmp_path) == 0:
            raise RuntimeError("Archivio scaricato vuoto o non disponibile per questa provincia.")

        # Rimuove eventuali vecchi file con lo stesso prefisso per evitare duplicati in cache
        tmp_norm = os.path.normcase(os.path.abspath(tmp_path))
        for old_entry in os.scandir(cache_dir):
            if (old_entry.is_file()
                    and os.path.normcase(os.path.abspath(old_entry.path)) != tmp_norm
                    and old_entry.name.upper().startswith(f"{prefix.upper()}_")):
                try:
                    os.remove(old_entry.path)
                except OSError:
                    pass

        if zipfile.is_zipfile(tmp_path):
            with zipfile.ZipFile(tmp_path, "r") as zf:
                members = [m for m in zf.namelist() if not m.endswith("/")]
                if not members:
                    raise ValueError("Archivio ZIP AdE vuoto.")
                target_member = members[0]
                out_name = f"{prefix}_{os.path.basename(target_member)}"
                out_path = os.path.join(cache_dir, out_name)
                with zf.open(target_member) as src, open(out_path, "wb") as dst:
                    shutil.copyfileobj(src, dst, length=256 * 1024)
            os.remove(tmp_path)
            tmp_path = None
            return out_path

        out_path = os.path.join(cache_dir, f"{prefix}.txt")
        os.replace(tmp_path, out_path)
        tmp_path = None
        return out_path
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


# =====================================================================
# === SCHEDE MONOGRAFICHE PDF AGENZIA DELLE ENTRATE (monografia_proxy)
# =====================================================================

def _monografia_parse_namefile_key(namefile: str) -> Optional[str]:
    clean = (namefile or "").strip().upper()
    m = re.match(r"^([A-Z0-9]{4})([A-Z])?-([0-9]{3,4})([A-Z0])-([A-Z0-9]+)$", clean)
    if m:
        return normalize_pf_key(m.group(1), m.group(2), m.group(3), m.group(4), m.group(5))
    m2 = re.match(r"^([A-Z0-9]{4})([A-Z])?-([0-9]{1,4})-([A-Z0-9]+)$", clean)
    if m2:
        return normalize_pf_key(m2.group(1), m2.group(2), m2.group(3), "", m2.group(4))
    return None


def _monografia_http_request(url: str, post_fields: Optional[dict] = None) -> bytes:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; NCR-Monografie/2.0)"}
    data = None
    if post_fields is not None:
        data = urllib.parse.urlencode(post_fields).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read()


def scarica_monografia_pdf_ade(comune: str, sez: str, foglio: str, allegato: str, fiduciale: str,
                               cache_base_dir: Optional[str] = None) -> str:
    """Cerca e scarica (con cache locale) il PDF della Scheda Monografica ufficiale AdE di un PF."""
    comune_c = (comune or "").strip().upper()
    foglio_c = norm_number_code(foglio, False)
    pf_c = norm_number_code(fiduciale, True)
    sez_c = norm_optional_code(sez)
    all_c = norm_optional_code(allegato)

    if not re.match(r"^[A-Z0-9]{4}$", comune_c) or not foglio_c or not pf_c:
        raise ValueError("Parametri Punto Fiduciale non validi per la ricerca della monografia.")

    if not cache_base_dir:
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cache_base_dir = os.path.join(base_dir, "cache_downloads", "monografie")
    os.makedirs(cache_base_dir, exist_ok=True)

    sheet_cache = os.path.join(cache_base_dir, f"sheet-{comune_c}-{foglio_c}.json")
    entries = None
    if os.path.isfile(sheet_cache) and (time.time() - os.path.getmtime(sheet_cache)) < MONOGRAFIA_INDEX_TTL:
        try:
            with open(sheet_cache, "r", encoding="utf-8") as f:
                entries = json.load(f)
        except Exception:
            entries = None

    if not isinstance(entries, list):
        url_idx = f"{MONOGRAFIA_ADE_BASE}risultato.php?co={urllib.parse.quote(comune_c)}"
        raw_html = _monografia_http_request(url_idx, {"foglio": foglio_c}).decode("latin-1", errors="replace")
        entries = []
        for raw_q in re.findall(r'href=["\']download\.php\?([^"\']+)["\']', raw_html, flags=re.IGNORECASE):
            q = urllib.parse.parse_qs(html.unescape(raw_q))
            key = (q.get("key", [""])[0]).strip()
            fs = (q.get("fs", [""])[0]).strip()
            d_val = (q.get("dir", [""])[0]).strip()
            namefile = (q.get("namefile", [""])[0]).strip()
            if (not re.match(r"^[0-9]{1,24}$", key)
                    or not re.match(r"^[0-9]{1,10}$", fs)
                    or not re.match(r"^[0-9]{1,10}$", d_val)
                    or not re.match(r"^[A-Za-z0-9_-]{4,40}$", namefile)):
                continue
            pf_k = _monografia_parse_namefile_key(namefile)
            if pf_k:
                entries.append({"pf_key": pf_k, "key": key, "fs": fs, "dir": d_val, "namefile": namefile})
        try:
            with open(sheet_cache, "w", encoding="utf-8") as f:
                json.dump(entries, f, ensure_ascii=False)
        except OSError:
            pass

    if not entries:
        raise FileNotFoundError(f"Nessuna scheda monografica trovata nell'archivio AdE per Comune {comune_c}, Foglio {foglio_c}.")

    target_key = normalize_pf_key(comune_c, sez_c, foglio_c, all_c, pf_c)
    match = next((e for e in entries if e["pf_key"] == target_key), None)
    if match is None:
        fallbacks = []
        for e in entries:
            parts = e["pf_key"].split("|")
            if len(parts) == 5 and parts[0] == comune_c and parts[2] == foglio_c and parts[4] == pf_c:
                if sez_c and parts[1] and parts[1] != sez_c:
                    continue
                if all_c and parts[3] and parts[3] != all_c:
                    continue
                fallbacks.append(e)
        if len(fallbacks) == 1:
            match = fallbacks[0]

    if match is None:
        raise FileNotFoundError(
            f"Scheda monografica PDF non presente nell'archivio AdE per PF {pf_c} (Foglio {foglio_c}, Comune {comune_c})."
        )

    safe_file = re.sub(r"[^A-Za-z0-9_-]", "_", match["namefile"])
    pdf_path = os.path.join(cache_base_dir, f"pdf-{safe_file}.pdf")
    if os.path.isfile(pdf_path) and (time.time() - os.path.getmtime(pdf_path)) < MONOGRAFIA_PDF_TTL:
        with open(pdf_path, "rb") as f:
            if f.read(5) == b"%PDF-":
                return pdf_path

    qs = urllib.parse.urlencode({
        "key": match["key"],
        "fs": match["fs"],
        "dir": match["dir"],
        "namefile": match["namefile"],
    })
    pdf_bytes = _monografia_http_request(f"{MONOGRAFIA_ADE_BASE}download.php?{qs}")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise RuntimeError("Il server dell'Agenzia delle Entrate non ha restituito un PDF valido.")

    with open(pdf_path, "wb") as f:
        f.write(pdf_bytes)
    return pdf_path


def apri_monografia_qgis(comune: str, sez: str, foglio: str, allegato: str, fiduciale: str):
    """Helper invocato dall'azione QGIS sul layer Punti Fiduciali per aprire la scheda monografica PDF."""
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtGui import QDesktopServices
    from qgis.PyQt.QtWidgets import QMessageBox
    from qgis.core import Qgis
    from qgis.utils import iface

    try:
        pdf_path = scarica_monografia_pdf_ade(comune, sez, foglio, allegato, fiduciale)
        QDesktopServices.openUrl(QUrl.fromLocalFile(pdf_path))
        iface.messageBar().pushMessage(
            "NCR-CadastralGML",
            f"Aperta scheda monografica PDF: {os.path.basename(pdf_path)}",
            Qgis.MessageLevel.Info, 5,
        )
    except Exception as e:
        QMessageBox.warning(
            iface.mainWindow(),
            "Scheda Monografica PF",
            str(e),
        )
