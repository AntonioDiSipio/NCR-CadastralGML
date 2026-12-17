# NCR/core/constants.py

BASE_URL_AE = "https://wfs.cartografia.agenziaentrate.gov.it/inspire/wfs/GetDataset.php?dataset="
CRS_OUTPUT = "EPSG:25833"

CRS_OPZIONI = [
    ("Automatico (ETRS89 / UTM 32N o 33N per area)", "AUTO"),
    ("EPSG:25833 - ETRS89 / UTM zone 33N (Centro-Sud / Est)", "EPSG:25833"),
    ("EPSG:25832 - ETRS89 / UTM zone 32N (Nord-Ovest / Sardegna)", "EPSG:25832"),
    ("EPSG:6706 - RDN2008 (Geografico nativo)", "EPSG:6706"),
    ("EPSG:3857 - WGS 84 / Pseudo-Mercator", "EPSG:3857"),
]

CRS_PER_REGIONE = {
    "ABRUZZO": "EPSG:25833",
    "BASILICATA": "EPSG:25833",
    "CALABRIA": "EPSG:25833",
    "CAMPANIA": "EPSG:25833",
    "EMILIA-ROMAGNA": "EPSG:25832",
    "FRIULI-VENEZIA GIULIA": "EPSG:25833",
    "LAZIO": "EPSG:25833",
    "LIGURIA": "EPSG:25832",
    "LOMBARDIA": "EPSG:25832",
    "MARCHE": "EPSG:25833",
    "MOLISE": "EPSG:25833",
    "PIEMONTE": "EPSG:25832",
    "PUGLIA": "EPSG:25833",
    "SARDEGNA": "EPSG:25832",
    "SICILIA": "EPSG:25833",
    "TOSCANA": "EPSG:25832",
    "UMBRIA": "EPSG:25833",
    "VALLE D'AOSTA": "EPSG:25832",
    "VENETO": "EPSG:25832",
}

# Dizionario NOME REGIONE DISPLAY -> PARAMETRO FILE ZIP UFFICIALE
DATASETS_REGIONI = {
    "ABRUZZO": "ABRUZZO.zip",
    "BASILICATA": "BASILICATA.zip",
    "CALABRIA": "CALABRIA.zip",
    "CAMPANIA": "CAMPANIA.zip",
    "EMILIA-ROMAGNA": "EMILIA-ROMAGNA.zip",
    "FRIULI-VENEZIA GIULIA": "FRIULI-VENEZIA-GIULIA.zip",
    "LAZIO": "LAZIO.zip",
    "LIGURIA": "LIGURIA.zip",
    "LOMBARDIA": "LOMBARDIA.zip",
    "MARCHE": "MARCHE.zip",
    "MOLISE": "MOLISE.zip",
    "PIEMONTE": "PIEMONTE.zip",
    "PUGLIA": "PUGLIA.zip",
    "SARDEGNA": "SARDEGNA.zip",
    "SICILIA": "SICILIA.zip",
    "TOSCANA": "TOSCANA.zip",
    "UMBRIA": "UMBRIA.zip",
    "VALLE D'AOSTA": "VALLE-AOSTA.zip",
    "VENETO": "VENETO.zip"
}

NOMI_PROVINCE = {
    "AG": "Agrigento", "AL": "Alessandria", "AN": "Ancona", "AO": "Aosta", "AR": "Arezzo",
    "AP": "Ascoli Piceno", "AT": "Asti", "AV": "Avellino", "BA": "Bari", "BT": "Barletta-Andria-Trani",
    "BL": "Belluno", "BN": "Benevento", "BG": "Bergamo", "BI": "Biella", "BO": "Bologna",
    "BZ": "Bolzano", "BS": "Brescia", "BR": "Brindisi", "CA": "Cagliari", "CL": "Caltanissetta",
    "CB": "Campobasso", "CE": "Caserta", "CT": "Catania", "CZ": "Catanzaro", "CH": "Chieti",
    "CO": "Como", "CS": "Cosenza", "CR": "Cremona", "KR": "Crotone", "CN": "Cuneo",
    "EN": "Enna", "FM": "Fermo", "FE": "Ferrara", "FI": "Firenze", "FG": "Foggia",
    "FC": "Forlì-Cesena", "FR": "Frosinone", "GE": "Genova", "GO": "Gorizia", "GR": "Grosseto",
    "IM": "Imperia", "IS": "Isernia", "AQ": "L'Aquila", "SP": "La Spezia", "LT": "Latina",
    "LE": "Lecce", "LC": "Lecco", "LI": "Livorno", "LO": "Lodi", "LU": "Lucca",
    "MC": "Macerata", "MN": "Mantova", "MS": "Massa-Carrara", "MT": "Matera", "ME": "Messina",
    "MI": "Milano", "MO": "Modena", "MB": "Monza e della Brianza", "NA": "Napoli", "NO": "Novara",
    "NU": "Nuoro", "OR": "Oristano", "PD": "Padova", "PA": "Palermo", "PR": "Parma",
    "PV": "Pavia", "PG": "Perugia", "PU": "Pesaro e Urbino", "PE": "Pescara", "PC": "Piacenza",
    "PI": "Pisa", "PT": "Pistoia", "PN": "Pordenone", "PZ": "Potenza", "PO": "Prato",
    "RG": "Ragusa", "RA": "Ravenna", "RC": "Reggio Calabria", "RE": "Reggio Emilia", "RI": "Rieti",
    "RN": "Rimini", "RM": "Roma", "RO": "Rovigo", "SA": "Salerno", "SS": "Sassari",
    "SV": "Savona", "SI": "Siena", "SR": "Siracusa", "SO": "Sondrio", "SU": "Sud Sardegna",
    "TA": "Taranto", "TE": "Teramo", "TR": "Terni", "TO": "Torino", "TP": "Trapani",
    "TN": "Trento", "TV": "Treviso", "TS": "Trieste", "UD": "Udine", "VA": "Varese",
    "VE": "Venezia", "VB": "Verbano-Cusio-Ossola", "VC": "Vercelli", "VR": "Verona",
    "VV": "Vibo Valentia", "VI": "Vicenza", "VT": "Viterbo",
}
