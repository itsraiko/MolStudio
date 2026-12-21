"""
Tek pencerede kurulum: her dis arac, durumu ve kendi kurulum dugmesi.

Kurulum dugmeleri panellerin icinde de duruyor ama orada her biri kendi
sekmesinin dibinde kaliyor ve "hangi tusu nerede kurmustum" sorusu
ciksin diye degil, is akisinin icinde kalsin diye oradalar. Burasi
butununu bir arada gosteren yer: ne var, ne yok, neyi kuramiyoruz ve
neden.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from core.config import Config
from core.jobs import JobManager
from core.setup_jobs import (
    AF3_WEIGHTS_FORM, ENV_NAME, build_acpype_script, build_af3_check_script,
    build_af3_install_script, build_amber_script, build_gromacs_script,
    conda_launcher,
)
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
        self.setWindowTitle("Kurulum ve ortam")
        self.resize(940, 620)

        root = QVBoxLayout(self)
        head = QLabel(
            "Her kurulum bir iş olarak kuyruğa düşer: arayüzü kapatsanız da "
            "sürer, logu İşler sekmesinde kalır. Aynı düğmeler ilgili "
            "sekmelerin altında da var."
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
        self.btn_refresh = QPushButton("Yeniden tara")
        self.btn_close = QPushButton("Kapat")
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

        return [
            {
                "name": "Vina-ACO",
                "what": "Docking motoru. Depoyu klonlar ve derler "
                        "(C++14, CMake ≥ 3.16, Boost).",
                "ok": bool(aco),
                "detail": aco or "bulunamadı",
                "button": "Kur",
                "action": self._install_aco,
            },
            {
                "name": "AlphaFold3",
                "what": "Yapı tahmini. Depo + venv + jax[cuda12] + "
                        "alphafold3 kurar, run_af3.sh yazar.",
                "ok": af3.ok,
                "detail": af3.path or af3.detail,
                "button": "Kur",
                "action": self._install_af3,
                "extra": ("Model ağırlıkları kurulamaz: indirilebilir "
                          "bağlantıları yok, Google başvuru formuyla ve "
                          "koddan ayrı bir kullanım şartıyla veriyor. "
                          f"{AF3_WEIGHTS_FORM}"),
                "extra_button": "Denetle",
                "extra_action": self._verify_af3,
            },
            {
                "name": "AmberTools",
                "what": "MM-GBSA'nın tamamı: antechamber, parmchk2, tleap, "
                        "sander ve MMPBSA.py. Ayrı bir 'MMPBSA kur' yok — "
                        f"MMPBSA.py bu pakette geliyor. Ortam: {ENV_NAME}.",
                "ok": amber.ok,
                "detail": amber.path or amber.detail,
                "button": "Kur",
                "action": self._install_amber,
            },
            {
                "name": "acpype",
                "what": "MD ligand parametrizasyonu (GAFF2/AM1-BCC). "
                        f"AmberTools ile aynı ortama kurulur: {ENV_NAME}.",
                "ok": acp.ok,
                "detail": acp.path or acp.detail,
                "button": "Kur",
                "action": self._install_acpype,
            },
            {
                "name": "GROMACS",
                "what": "MD motoru. Kaynaktan, CUDA ile, ev dizinine derler "
                        "(sudo gerekmez). Derleme uzun sürer.",
                "ok": gmx.ok,
                "detail": (f"{gmx.path}  ({gmx.version}"
                           + (f", {gmx.detail}" if gmx.detail else "")
                           + ")") if gmx.ok else gmx.detail,
                "button": "Kur",
                "action": self._install_gromacs,
                "extra": ("conda-forge'daki paket CPU derlemesidir ve "
                          "GPU'nuzu kullanmaz; bu yüzden kaynaktan "
                          "derleniyor. Kuvvet alanları (ff19SB dahil) "
                          "GROMACS'in kendisiyle gelir, ayrıca kurulmaz."),
            },
            {
                "name": "Open Babel",
                "what": "Format dönüşümü (pdbqt/sdf → mol2). AmberTools ve "
                        "acpype kurulumlarıyla birlikte gelir.",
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
                b = QPushButton(("Yeniden kur" if e["ok"] else e["button"]))
                if not e["ok"]:
                    b.setObjectName("primary")
                b.clicked.connect(e["action"])
                bv.addWidget(b)
            if e.get("extra_button"):
                b2 = QPushButton(e["extra_button"])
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
            "İş kuyruğa alındı ve başladı.\n\n"
            "İlerlemesini İşler sekmesinden izleyebilirsiniz; bitince "
            "burada 'Yeniden tara'ya basın."
        )

    def _conda_or_warn(self) -> str:
        launcher = conda_launcher()
        if not launcher:
            QMessageBox.warning(
                self, "conda bulunamadı",
                "Bu kurulum conda/mamba ile yapılıyor ama ikisi de "
                "bulunamadı.\n\nMiniforge kurduktan sonra tekrar deneyin: "
                "https://conda-forge.org/download/"
            )
        return launcher

    def _install_aco(self):
        target = TOOLS_BASE / "Vina-ACO"
        self._launch(
            "setup", "Vina-ACO derleme", build_aco_script(target),
            f"Vina-ACO {target} altına klonlanıp derlenecek.\n"
            "Gerekli: git, cmake (≥3.16), g++, Boost.\n\nDevam edilsin mi?",
            "Vina-ACO kurulumu",
        )

    def _install_af3(self):
        target = Path(self.config.af3_dir or (Path.home() / "alphafold3"))
        self._launch(
            "setup", "AF3 kurulumu (kod)",
            build_af3_install_script(target),
            f"AlphaFold3 kodu {target} altına kurulacak: depo, venv, "
            "jax[cuda12], alphafold3, run_af3.sh.\n"
            "İndirme birkaç GB, derleme uzun sürer.\n\n"
            "Model ağırlıkları YAPILMAYACAK — indirilebilir bağlantıları "
            f"yok:\n{AF3_WEIGHTS_FORM}\n\nDevam edilsin mi?",
            "AlphaFold3 kurulumu",
        )

    def _verify_af3(self):
        target = Path(self.config.af3_dir or (Path.home() / "alphafold3"))
        if not target.is_dir():
            QMessageBox.warning(self, "AlphaFold3", f"Dizin yok:\n{target}")
            return
        self._launch(
            "setup", f"AF3 denetim ({target.name})",
            build_af3_check_script(target),
            f"{target} denetlenecek: sabit yollar, venv, "
            "'import alphafold3', jax cihazları, ağırlıklar, veri "
            "tabanları.\n\nHiçbir şey değiştirilmez. Devam edilsin mi?",
            "AF3 kurulum denetimi",
        )

    def _install_amber(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        self._launch(
            "setup", "AmberTools kurulumu", build_amber_script(launcher),
            f"AmberTools conda-forge'dan '{ENV_NAME}' ortamına kurulacak "
            "(MMPBSA.py dahil).\n"
            f"Kurulumu yapan: {launcher}\n"
            "İndirme birkaç GB.\n\nDevam edilsin mi?",
            "AmberTools kurulumu",
        )

    def _install_acpype(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        self._launch(
            "setup", "acpype kurulumu", build_acpype_script(launcher),
            f"acpype + openbabel '{ENV_NAME}' ortamına kurulacak "
            "(AmberTools'u bağımlılık olarak getirir).\n"
            f"Kurulumu yapan: {launcher}\n\nDevam edilsin mi?",
            "acpype kurulumu",
        )

    def _install_gromacs(self):
        gmx = find_gmx(self.config.gmx_bin)
        q = (
            f"GROMACS kaynaktan derlenip {TOOLS_BASE}/gromacs-<sürüm> "
            "altına kurulacak (sudo gerekmez).\n\n"
            "Gerekli: CUDA Toolkit (nvcc), cmake, make, g++.\n"
            "Derleme donanıma göre 20–60 dakika sürebilir; paralellik boş "
            "belleğe göre sınırlanır.\n\n"
        )
        if gmx.ok:
            q += (f"Zaten kurulu bir GROMACS var:\n{gmx.path}\n"
                  f"({gmx.version}{', ' + gmx.detail if gmx.detail else ''})\n"
                  "Yine de yeni bir sürüm derlensin mi?")
        else:
            q += "Devam edilsin mi?"
        self._launch(
            "setup", "GROMACS derleme",
            build_gromacs_script(prefix_base=TOOLS_BASE),
            q, "GROMACS kurulumu",
        )
