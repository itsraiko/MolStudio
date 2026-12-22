"""
Panellere kurulum tusu ekleyen ortak parca.

Uc panel de ayni seyi yapiyor: onay sor, bir kurulum isi kur, kuyruk
sekmesine gec. Tek fark script ve baslik. Her panelde ayri ayri yazmak
uc kopya demekti; biri duzeltildiginde digerleri geride kalirdi.

Panelin sagladigi sey: JobManager (self.jobs ya da self.manager adiyla)
ve job_created sinyali. Iki ad da kabul ediliyor cunku paneller
manager, kurulum penceresi jobs diyor; tek ada bagli kalmak uc panelde
de AttributeError uretiyordu -- panellerin icindeki kurulum dugmeleri
bu yuzden basildiginda cokuyordu.
"""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ui.preferences import t

from core.setup_jobs import conda_launcher


class SetupJobMixin:
    def _job_manager(self):
        """Panelin JobManager'i; adi panelden panele degisiyor."""
        mgr = getattr(self, "jobs", None) or getattr(self, "manager", None)
        if mgr is None:
            raise AttributeError(
                f"{type(self).__name__}: JobManager bulunamadı "
                "(self.jobs ya da self.manager bekleniyor)")
        return mgr

    def _launch_setup_job(self, *, kind: str, label: str, script: str,
                          question: str, title: str) -> bool:
        """Onay al, isi kur ve baslat. True = is baslatildi."""
        if QMessageBox.question(self, title, question) != QMessageBox.Yes:
            return False
        job = self._job_manager().create(kind, label, script)
        job.start()
        self.job_created.emit(job.job_id)
        return True

    def _conda_or_warn(self) -> str:
        """conda/mamba yolu; yoksa kullaniciya neden olmadigini soyle."""
        launcher = conda_launcher()
        if not launcher:
            QMessageBox.warning(
                self, t("conda bulunamadı"),
                t("Bu kurulum conda/mamba ile yapılıyor ama ikisi de "
                  "bulunamadı.\n\nPATH'te 'mamba' ya da 'conda' yok ve "
                  "~/miniforge3, ~/mambaforge, ~/miniconda3, ~/anaconda3 "
                  "altında da çıkmadı.\n\nMiniforge kurduktan sonra tekrar "
                  "deneyin: https://conda-forge.org/download/")
            )
        return launcher
