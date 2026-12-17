# NCR/core/downloader.py

from qgis.core import QgsTask, QgsMessageLog, Qgis
from qgis.PyQt.QtCore import pyqtSignal
import os
import tempfile
import urllib.request
import zipfile


def get_cache_dir():
    base_dir = os.path.dirname(os.path.dirname(__file__))
    cache_dir = os.path.join(base_dir, "cache_downloads")
    os.makedirs(cache_dir, exist_ok=True)
    return cache_dir


def percorso_cache_regione(zip_filename):
    nome_sicuro = os.path.basename(str(zip_filename))
    cache_dir = get_cache_dir()
    percorso = os.path.join(cache_dir, nome_sicuro)
    if os.path.exists(percorso):
        return percorso
    vecchia_cache = os.path.join(os.path.dirname(os.path.dirname(cache_dir)), "cache_downloads", nome_sicuro)
    return vecchia_cache if os.path.exists(vecchia_cache) else percorso


class DownloadAnnullato(Exception):
    pass


def scarica_archivio(url, dest_path, aggiorna, timeout):
    file_parziale = None
    try:
        aggiorna(0, 0)
        req = urllib.request.Request(url, headers={'User-Agent': 'QGIS-NCR-Plugin/1.0'})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            total_size = int(response.headers.get("Content-Length") or 0)
            scaricati = 0
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=os.path.basename(dest_path) + ".", suffix=".part",
                dir=os.path.dirname(dest_path), delete=False
            ) as out_file:
                file_parziale = out_file.name
                aggiorna(0, total_size)
                while True:
                    blocco = response.read(256 * 1024)
                    if not blocco:
                        break
                    out_file.write(blocco)
                    scaricati += len(blocco)
                    aggiorna(scaricati, total_size)
        if total_size and scaricati != total_size:
            raise IOError(f"Download incompleto: ricevuti {scaricati} byte su {total_size}.")
        if not zipfile.is_zipfile(file_parziale):
            raise ValueError("Il file scaricato non è un archivio ZIP valido.")
        aggiorna(scaricati, total_size)
        os.replace(file_parziale, dest_path)
        file_parziale = None
    finally:
        if file_parziale and os.path.exists(file_parziale):
            try:
                os.remove(file_parziale)
            except OSError as e:
                QgsMessageLog.logMessage(f"Impossibile rimuovere il download parziale {file_parziale}: {e}",
                                         "NCR-Downloader", Qgis.MessageLevel.Warning)

class DownloadTask(QgsTask):
    """
    Task QGIS per il download di un file in background.
    """
    download_complete = pyqtSignal(str, bool, str)
    download_progress = pyqtSignal(int)

    def __init__(self, url, dest_path, description):
        super().__init__(description, QgsTask.CanCancel)
        self.url = url
        self.dest_path = dest_path
        self.exception = None
        self.annullato = False

    def run(self):
        """Esegue il download."""
        ultima_percentuale = -1

        def aggiorna(scaricati, totale):
            nonlocal ultima_percentuale
            if self.isCanceled():
                raise DownloadAnnullato()
            if totale:
                percentuale = int((scaricati / totale) * 100)
                if percentuale != ultima_percentuale:
                    self.download_progress.emit(percentuale)
                    ultima_percentuale = percentuale

        try:
            QgsMessageLog.logMessage(f"Avvio download da: {self.url}", "NCR-Downloader", Qgis.MessageLevel.Info)
            scarica_archivio(self.url, self.dest_path, aggiorna, 600)
            return True
        except DownloadAnnullato:
            self.annullato = True
            return False
        except Exception as e:
            self.exception = e
            return False

    def finished(self, result):
        """Eseguito al termine del task."""
        errore = str(self.exception) if self.exception else "canceled" if self.annullato or (self.isCanceled() and not result) else ""
        self.download_complete.emit(self.dest_path, result, errore)