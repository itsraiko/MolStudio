"""
Tek pencerede kurulum: her dis arac, durumu ve kendi kurulum dugmesi.

Kurulum dugmeleri panellerin icinde de duruyor ama orada her biri kendi
sekmesinin dibinde kaliyor ve "hangi tusu nerede kurmustum" sorusu
ciksin diye degil, is akisinin icinde kalsin diye oradalar. Burasi
butununu bir arada gosteren yer: ne var, ne yok, neyi kuramiyoruz ve
neden.
"""
from __future__ import annotations

from ui.preferences import t
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from core.config import Config
from core.jobs import JobManager
from core.setup_jobs import (
    ADFR_ENV_NAME, AF3_WEIGHTS_FORM, ENV_NAME, MEEKO_ENV_NAME,
    build_acpype_script, build_af3_check_script, build_af3_install_script,
    build_amber_script, build_autosite_script, build_gromacs_script,
    build_meeko_script, conda_launcher,
)
from core.autosite import find_autosite
from core.engines import (
    build_vina_gpu_script, find_quickvina_gpu, quickvina_version,
)
from core.prepare import find_mk_ligand, find_mk_receptor, find_scrub, meeko_version
from core.tools import (
    find_acpype, find_af3, find_amber_env, find_gmx, find_obabel,
)
from core.vina_aco import build_setup_script as build_aco_script
from core.vina_aco import find_vina_aco

TOOLS_BASE = Path.home() / "tools"


class SetupDialog(QDialog):
    job_created = Signal(str)

    def __init__(self, config: Config, manager: JobManager, parent=None):
        super().__init__(parent)
        self.config = config
        self.jobs = manager
        self.setWindowTitle(t("Kurulum ve ortam"))
        self.resize(940, 620)

        root = QVBoxLayout(self)
        head = QLabel(
            t("Her kurulum bir iş olarak kuyruğa düşer: arayüzü kapatsanız "
              "da sürer, logu İşler sekmesinde kalır. Aynı düğmeler ilgili "
              "sekmelerin altında da var.")
        )
        head.setWordWrap(True)
        head.setObjectName("hint")
        root.addWidget(head)

        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setColumnStretch(0, 0)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(2, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(10)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setWidget(inner)
        root.addWidget(area, 1)

        bar = QHBoxLayout()
        self.btn_refresh = QPushButton(t("Yeniden tara"))
        self.btn_close = QPushButton(t("Kapat"))
        bar.addWidget(self.btn_refresh)
        bar.addStretch()
        bar.addWidget(self.btn_close)
        root.addLayout(bar)

        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_close.clicked.connect(self.accept)

        self._rows: list[QWidget] = []
        self.refresh()

    # ------------------------------------------------------------------

    def _entries(self) -> list[dict]:
        """Her satir: ad, ne ise yaradigi, durumu, kurulum eylemi."""
        aco = find_vina_aco()
        af3 = find_af3(self.config.af3_dir)
        amber = find_amber_env(self.config.amber_env)
        acp = find_acpype(self.config.acpype_env)
        gmx = find_gmx(self.config.gmx_bin)
        ob = find_obabel()
        asite = find_autosite(self.config.autosite_bin)
        qv = find_quickvina_gpu(getattr(self.config, "qv_gpu_bin", ""))
        mk_l = find_mk_ligand(getattr(self.config, "meeko_env", ""))
        mk_r = find_mk_receptor(getattr(self.config, "meeko_env", ""))
        scrub = find_scrub(getattr(self.config, "meeko_env", ""))

        return [
            {
                "name": "Vina-ACO",
                "what": t("Docking motoru. Depoyu klonlar ve derler "
                          "(C++14, CMake ≥ 3.16, Boost)."),
                "ok": bool(aco),
                "detail": aco or t("bulunamadı"),
                "button": "Kur",
                "action": self._install_aco,
            },
            {
                "name": "QuickVina2-GPU",
                "what": t("İkinci docking motoru: OpenCL, binlerce paralel "
                          "arama hattı. Kütüphane taraması için hızlı. "
                          "Depoyu klonlar ve derler (make, gcc, OpenCL)."),
                "ok": bool(qv),
                "detail": (f"{qv}  ({quickvina_version(qv)})" if qv
                           else t("bulunamadı")),
                "button": "Kur",
                "action": self._install_quickvina,
                "extra": ("" if not qv or "eksik" not in quickvina_version(qv)
                          else t("OpenCL çekirdekleri (Kernel*_Opt.bin) "
                                 "ikilinin yanında yok; ilk koşu onları "
                                 "derler ya da yol verilmezse çöker.")),
            },
            {
                "name": "Meeko",
                "what": t("Hazırlık sekmesinin tamamı: SDF/MOL2/MOL/PDB ve "
                          "SMILES → PDBQT. scrub.py ile birlikte gelir "
                          "(3B koordinat ve protonasyon). Ortam: {}.")
                        .format(MEEKO_ENV_NAME),
                "ok": bool(mk_l and mk_r),
                "detail": ((f"{mk_l}"
                            + (f"  (meeko {meeko_version(mk_l)})"
                               if meeko_version(mk_l) else ""))
                           if (mk_l and mk_r) else t("bulunamadı")),
                "button": "Kur",
                "action": self._install_meeko,
                "extra": ("" if scrub else
                          t("scrub.py yok: SMILES girdisi ve protonasyon "
                            "çalışmaz, 3B hazır girdiler çalışır.")),
            },
            {
                "name": "AlphaFold3",
                "what": t("Yapı tahmini. Depo + venv + jax[cuda12] + "
                          "alphafold3 kurar, run_af3.sh yazar."),
                "ok": af3.ok,
                "detail": af3.path or af3.detail,
                "button": "Kur",
                "action": self._install_af3,
                "extra": (t("Model ağırlıkları kurulamaz: indirilebilir "
                            "bağlantıları yok, Google başvuru formuyla ve "
                            "koddan ayrı bir kullanım şartıyla veriyor.")
                          + f" {AF3_WEIGHTS_FORM}"),
                "extra_button": "Denetle",
                "extra_action": self._verify_af3,
            },
            {
                "name": "AmberTools",
                "what": t("MM-GBSA'nın tamamı: antechamber, parmchk2, "
                          "tleap, sander ve MMPBSA.py. Ayrı bir 'MMPBSA kur' "
                          "yok — MMPBSA.py bu pakette geliyor. Ortam: {}.")
                        .format(ENV_NAME),
                "ok": amber.ok,
                "detail": amber.path or amber.detail,
                "button": "Kur",
                "action": self._install_amber,
            },
            {
                "name": "acpype",
                "what": t("MD ligand parametrizasyonu (GAFF2/AM1-BCC). "
                          "AmberTools ile aynı ortama kurulur: {}.")
                        .format(ENV_NAME),
                "ok": acp.ok,
                "detail": acp.path or acp.detail,
                "button": "Kur",
                "action": self._install_acpype,
            },
            {
                "name": "GROMACS",
                "what": t("MD motoru. Kaynaktan, CUDA ile, ev dizinine "
                          "derler (sudo gerekmez). Derleme uzun sürer."),
                "ok": gmx.ok,
                "detail": (f"{gmx.path}  ({gmx.version}"
                           + (f", {gmx.detail}" if gmx.detail else "")
                           + ")") if gmx.ok else gmx.detail,
                "button": "Kur",
                "action": self._install_gromacs,
                "extra": t("conda-forge'daki paket CPU derlemesidir ve "
                           "GPU'nuzu kullanmaz; bu yüzden kaynaktan "
                           "derleniyor. Kuvvet alanları (ff19SB dahil) "
                           "GROMACS'in kendisiyle gelir, ayrıca kurulmaz."),
            },
            {
                "name": "AutoSite",
                "what": t("Bağlanma cebini otomatik bulur (Docking "
                          "sekmesindeki 'Cebi bul'). ADFRsuite'in bir "
                          "parçası; zorunlu değil, kutuyu elle de "
                          "girebilirsiniz. Ortam: {}.").format(ADFR_ENV_NAME),
                "ok": bool(asite),
                "detail": asite or t("bulunamadı"),
                "button": "Kur",
                "action": self._install_autosite,
                "extra_button": "Yolu göster",
                "extra_action": self._pick_autosite,
            },
            {
                "name": "Open Babel",
                "what": t("Format dönüşümü (pdbqt/sdf → mol2). AmberTools "
                          "ve acpype kurulumlarıyla birlikte gelir."),
                "ok": ob.ok,
                "detail": ob.path or ob.detail,
                "button": "",
                "action": None,
            },
        ]

    def refresh(self):
        for w in self._rows:
            w.setParent(None)
        self._rows.clear()

        for r, e in enumerate(self._entries()):
            mark = QLabel("✓" if e["ok"] else "✗")
            mark.setObjectName("hint" if e["ok"] else "warn")
            mark.setAlignment(Qt.AlignTop | Qt.AlignHCenter)

            text = QWidget()
            tv = QVBoxLayout(text)
            tv.setContentsMargins(0, 0, 0, 0)
            tv.setSpacing(2)
            title = QLabel(f"<b>{e['name']}</b>")
            what = QLabel(e["what"])
            what.setWordWrap(True)
            what.setObjectName("hint")
            detail = QLabel(e["detail"])
            detail.setWordWrap(True)
            detail.setObjectName("" if e["ok"] else "warn")
            tv.addWidget(title)
            tv.addWidget(what)
            tv.addWidget(detail)
            if e.get("extra"):
                ex = QLabel(e["extra"])
                ex.setWordWrap(True)
                ex.setObjectName("warn")
                tv.addWidget(ex)

            btns = QWidget()
            bv = QVBoxLayout(btns)
            bv.setContentsMargins(0, 0, 0, 0)
            bv.setSpacing(4)
            if e["button"]:
                b = QPushButton(t("Yeniden kur") if e["ok"] else t(e["button"]))
                if not e["ok"]:
                    b.setObjectName("primary")
                b.clicked.connect(e["action"])
                bv.addWidget(b)
            if e.get("extra_button"):
                b2 = QPushButton(t(e["extra_button"]))
                b2.clicked.connect(e["extra_action"])
                bv.addWidget(b2)
            bv.addStretch()

            self.grid.addWidget(mark, r, 0)
            self.grid.addWidget(text, r, 1)
            self.grid.addWidget(btns, r, 2)
            self._rows += [mark, text, btns]

        self.grid.setRowStretch(self.grid.rowCount(), 1)

    # ------------------------------------------------------- eylemler ----

    def _launch(self, kind: str, label: str, script: str, question: str,
                title: str):
        if QMessageBox.question(self, title, question) != QMessageBox.Yes:
            return
        job = self.jobs.create(kind, label, script)
        job.start()
        self.job_created.emit(job.job_id)
        QMessageBox.information(
            self, title,
            t("İş kuyruğa alındı ve başladı.") + "\n\n"
            + t("İlerlemesini İşler sekmesinden izleyebilirsiniz; bitince "
                "burada 'Yeniden tara'ya basın.")
        )

    def _conda_or_warn(self) -> str:
        launcher = conda_launcher()
        if not launcher:
            QMessageBox.warning(
                self, t("conda bulunamadı"),
                t("Bu kurulum conda/mamba ile yapılıyor ama ikisi de "
                  "bulunamadı.") + "\n\n"
                + t("Miniforge kurduktan sonra tekrar deneyin:")
                + " https://conda-forge.org/download/"
            )
        return launcher

    def _install_aco(self):
        target = TOOLS_BASE / "Vina-ACO"
        self._launch(
            "setup", "Vina-ACO derleme", build_aco_script(target),
            t("Vina-ACO {} altına klonlanıp derlenecek.").format(target) + "\n"
            + t("Gerekli: git, cmake (≥3.16), g++, Boost.") + "\n\n"
            + t("Devam edilsin mi?"),
            t("Vina-ACO kurulumu"),
        )

    def _install_af3(self):
        target = Path(self.config.af3_dir or (Path.home() / "alphafold3"))
        self._launch(
            "setup", "AF3 kurulumu (kod)",
            build_af3_install_script(target),
            t("AlphaFold3 kodu {} altına kurulacak: depo, venv, "
              "jax[cuda12], alphafold3, run_af3.sh.").format(target) + "\n"
            + t("İndirme birkaç GB, derleme uzun sürer.") + "\n\n"
            + t("Model ağırlıkları YAPILMAYACAK — indirilebilir bağlantıları "
                "yok:") + f"\n{AF3_WEIGHTS_FORM}\n\n"
            + t("Devam edilsin mi?"),
            t("AlphaFold3 kurulumu"),
        )

    def _verify_af3(self):
        target = Path(self.config.af3_dir or (Path.home() / "alphafold3"))
        if not target.is_dir():
            QMessageBox.warning(self, "AlphaFold3",
                                t("Dizin yok:") + f"\n{target}")
            return
        self._launch(
            "setup", f"AF3 denetim ({target.name})",
            build_af3_check_script(target),
            t("{} denetlenecek: sabit yollar, venv, 'import alphafold3', "
              "jax cihazları, ağırlıklar, veri tabanları.").format(target)
            + "\n\n" + t("Hiçbir şey değiştirilmez.") + " "
            + t("Devam edilsin mi?"),
            t("AF3 kurulum denetimi"),
        )

    def _install_amber(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        self._launch(
            "setup", "AmberTools kurulumu", build_amber_script(launcher),
            t("AmberTools conda-forge'dan '{}' ortamına kurulacak "
              "(MMPBSA.py dahil).").format(ENV_NAME) + "\n"
            + t("Kurulumu yapan") + f": {launcher}\n"
            + t("İndirme birkaç GB.") + "\n\n" + t("Devam edilsin mi?"),
            t("AmberTools kurulumu"),
        )

    def _install_quickvina(self):
        target = TOOLS_BASE / "Vina-GPU-2.1"
        self._launch(
            "setup", "QuickVina2-GPU derleme",
            build_vina_gpu_script(target),
            t("Vina-GPU-2.1 {} altına klonlanıp QuickVina2-GPU "
              "derlenecek.").format(target) + "\n"
            + t("Gerekli: git, make, gcc, Boost, OpenCL başlıkları ve "
                "libOpenCL.") + "\n"
            + t("Makefile kendi makinesine göre sabitlenmiş bir WORK_DIR "
                "ile geliyor; iş bunu klonlandığı yere göre düzeltiyor.")
            + "\n\n" + t("Devam edilsin mi?"),
            t("QuickVina2-GPU kurulumu"),
        )

    def _install_meeko(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        self._launch(
            "setup", "Meeko kurulumu", build_meeko_script(launcher),
            t("Meeko, RDKit ve Open Babel '{}' adlı ayrı bir conda "
              "ortamına kurulacak.").format(MEEKO_ENV_NAME) + "\n"
            + t("Ayrı ortam, çünkü Meeko güncel RDKit istiyor; AmberTools "
                "kendi sürümüne bağlı ve ikisi aynı ortamda çakışıyor.")
            + "\n\n" + t("Devam edilsin mi?"),
            t("Meeko kurulumu"),
        )

    def _install_autosite(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        self._launch(
            "setup", "AutoSite kurulumu", build_autosite_script(launcher),
            t("ADFRsuite, '{}' adlı ayrı bir conda ortamına kurulacak "
              "(HCC kanalı, ~100 MB).").format(ADFR_ENV_NAME) + "\n"
            + t("Ayrı ortam, çünkü demet kendi Python'unu taşıyor ve "
                "AmberTools ortamına karıştırmak onun bağımlılıklarını "
                "bozabilir.") + "\n\n"
            + t("Devam edilsin mi?"),
            t("AutoSite kurulumu"),
        )

    def _pick_autosite(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, t("AutoSite ikilisi (ADFRsuite/bin/autosite)"),
            str(Path.home()),
        )
        if not path:
            return
        self.config.autosite_bin = path
        self.config.save()
        self.refresh()

    def _install_acpype(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        self._launch(
            "setup", "acpype kurulumu", build_acpype_script(launcher),
            t("acpype + openbabel '{}' ortamına kurulacak (AmberTools'u "
              "bağımlılık olarak getirir).").format(ENV_NAME) + "\n"
            + t("Kurulumu yapan") + f": {launcher}\n\n"
            + t("Devam edilsin mi?"),
            t("acpype kurulumu"),
        )

    def _install_gromacs(self):
        gmx = find_gmx(self.config.gmx_bin)
        q = (
            t("GROMACS kaynaktan derlenip {}/gromacs-<sürüm> altına "
              "kurulacak (sudo gerekmez).").format(TOOLS_BASE) + "\n\n"
            + t("Gerekli: CUDA Toolkit (nvcc), cmake, make, g++.") + "\n"
            + t("Derleme donanıma göre 20–60 dakika sürebilir; paralellik "
                "boş belleğe göre sınırlanır.") + "\n\n"
        )
        if gmx.ok:
            q += (t("Zaten kurulu bir GROMACS var:") + f"\n{gmx.path}\n"
                  + f"({gmx.version}{', ' + gmx.detail if gmx.detail else ''})\n"
                  + t("Yine de yeni bir sürüm derlensin mi?"))
        else:
            q += t("Devam edilsin mi?")
        self._launch(
            "setup", "GROMACS derleme",
            build_gromacs_script(prefix_base=TOOLS_BASE),
            q, "GROMACS kurulumu",
        )
