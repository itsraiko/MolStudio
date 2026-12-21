"""
MM-GBSA sekmesi.

Docking'in sıraladığı pozları yeniden skorlar: antechamber (GAFF2) →
tleap (ff14SB + gaff2, mbondi3) → sander belly-minimizasyon → MMPBSA.py
(igb=2, 0.15 M), tek kare.

Ne verdiği konusunda dürüst olmak gerekiyor: bu bir *yeniden sıralama*
aracı; mutlak bağlanma serbest enerjisi değil. Tek karelik GB enerjisi
entropi içermez ve ölçülen Ki'lerle korelasyonu hedefe göre çok değişir.
Panelin altındaki not bunu söylüyor, çünkü çıkan sayı kcal/mol birimiyle
geldiği için deneysel bir ΔG gibi okunmaya çok açık.
"""
from __future__ import annotations

from ui.preferences import t
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import mmgbsa
from core.config import Config
from core.jobs import JobManager
from core.setup_jobs import ENV_NAME, build_amber_script
from ui.widgets.setup_mixin import SetupJobMixin
from core.tools import find_amber_env, find_obabel, list_conda_envs


class MMGBSAPanel(SetupJobMixin, QWidget):
    job_created = Signal(str)

    def __init__(self, config: Config, manager: JobManager):
        super().__init__()
        self.config = config
        self.manager = manager
        self._poses: list[tuple[str, str]] = []     # (etiket, pdbqt yolu)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # ---- girdi ----
        gb = QGroupBox(t("Girdi"))
        form = QFormLayout(gb)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.ed_rec = QLineEdit(self.config.receptor)
        self.ed_rec.setPlaceholderText(t("hidrojenli reseptör PDB (PDBQT değil)"))
        btn_rec = QPushButton(t("Seç…"))
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.ed_rec); row.addWidget(btn_rec)
        form.addRow(t("Reseptör (PDB):"), row)

        self.lbl_rec_note = QLabel(
            t("Reseptör tleap'e otomatik hazırlanır: disülfitler CYX'e, "
              "metale bakan histidinler HID/HIE'ye çevrilir ve ne yapıldığı "
              "loga yazılır. tleap bunları PDB'den kendisi çıkaramaz.")
        )
        self.lbl_rec_note.setWordWrap(True)
        self.lbl_rec_note.setObjectName("hint")
        form.addRow("", self.lbl_rec_note)

        self.cmb_amber = QComboBox()
        self.cmb_amber.setEditable(True)
        envs = list_conda_envs()
        self.cmb_amber.addItems(envs)
        detected = find_amber_env(self.config.amber_env)
        if detected.ok:
            self.cmb_amber.setCurrentText(detected.path)
        elif self.config.amber_env:
            self.cmb_amber.setCurrentText(self.config.amber_env)
        form.addRow(t("AmberTools ortamı:"), self.cmb_amber)

        self.sp_par = QSpinBox(); self.sp_par.setRange(1, 64)
        self.sp_par.setValue(int(self.config.gbsa_parallel))
        self.cb_keep = QCheckBox(t("ara dosyaları sakla (hata ayıklama)"))
        row2 = QHBoxLayout(); row2.setContentsMargins(0, 0, 0, 0)
        row2.addWidget(QLabel(t("paralel:"))); row2.addWidget(self.sp_par)
        row2.addWidget(self.cb_keep); row2.addStretch()
        form.addRow(t("Koşu:"), row2)
        root.addWidget(gb)

        # ---- pozlar ----
        gb2 = QGroupBox(t("Pozlar"))
        v = QVBoxLayout(gb2)
        bar = QHBoxLayout(); bar.setContentsMargins(0, 0, 0, 0)
        self.btn_from_dock = QPushButton(t("Docking sonuçlarından al"))
        self.btn_add = QPushButton(t("Dosya ekle…"))
        self.btn_add_dir = QPushButton(t("Klasör ekle…"))
        self.btn_clear = QPushButton(t("Temizle"))
        for b in (self.btn_from_dock, self.btn_add, self.btn_add_dir, self.btn_clear):
            bar.addWidget(b)
        bar.addStretch()
        v.addLayout(bar)

        self.list = QTableWidget(0, 2)
        self.list.setHorizontalHeaderLabels(["Ligand", t("Poz dosyası")])
        self.list.setEditTriggers(QTableWidget.NoEditTriggers)
        self.list.verticalHeader().setVisible(False)
        self.list.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        v.addWidget(self.list)
        root.addWidget(gb2, 1)

        self.btn_install = QPushButton(t("AmberTools kur"))
        self.btn_install.setToolTip(
            t("MM-GBSA'nın tamamı bu pakette: antechamber, parmchk2, tleap, "
              "sander ve MMPBSA.py. Ayrı bir MMPBSA kurulumu yok.")
        )
        self.btn_env = QPushButton(t("Ortamı denetle"))
        self.btn_run = QPushButton(t("MM-GBSA başlat"))
        self.btn_run.setObjectName("primary")
        run_bar = QHBoxLayout(); run_bar.setContentsMargins(0, 0, 0, 0)
        self.lbl_count = QLabel(t("0 poz"))
        run_bar.addWidget(self.btn_install); run_bar.addWidget(self.btn_env)
        run_bar.addWidget(self.lbl_count); run_bar.addStretch(); run_bar.addWidget(self.btn_run)
        root.addLayout(run_bar)

        # ---- sonuçlar ----
        gb3 = QGroupBox(t("Sonuçlar"))
        v3 = QVBoxLayout(gb3)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Ligand", "ΔG (kcal/mol)"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v3.addWidget(self.table)
        note = QLabel(
            t("Bu sayı bir yeniden sıralama ölçüsüdür, mutlak bağlanma "
              "serbest enerjisi değil: tek kareden hesaplanır, entropi "
              "içermez ve işaretiyle büyüklüğü minimizasyon seçimlerine "
              "duyarlıdır. Ki/IC50 ile karşılaştırırken sıralamaya bakın, "
              "değere değil.")
        )
        note.setWordWrap(True)
        note.setObjectName("warn")
        v3.addWidget(note)
        root.addWidget(gb3, 1)

        # ---- bağlantılar ----
        btn_rec.clicked.connect(self._pick_rec)
        self.btn_add.clicked.connect(self._add_files)
        self.btn_add_dir.clicked.connect(self._add_dir)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_run.clicked.connect(self._start)
        self.btn_install.clicked.connect(self._install_amber)
        self.btn_env.clicked.connect(self._check_env)

    # ---- poz listesi ----
    def _refresh_list(self):
        self.list.setRowCount(len(self._poses))
        for r, (label, path) in enumerate(self._poses):
            self.list.setItem(r, 0, QTableWidgetItem(label))
            self.list.setItem(r, 1, QTableWidgetItem(path))
        self.lbl_count.setText(t("{} poz").format(len(self._poses)))

    def add_poses(self, poses: list[tuple[str, str]]):
        """Docking sekmesinden gelen (ligand, poz yolu) çiftleri."""
        existing = {p for _, p in self._poses}
        for label, path in poses:
            if path not in existing:
                self._poses.append((label, path))
        self._refresh_list()

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, t("Poz dosyaları"), "", "PDBQT (*.pdbqt)")
        self.add_poses([(Path(p).stem, p) for p in paths])

    def _add_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("Poz klasörü"))
        if not d:
            return
        files = sorted(Path(d).glob("*.pdbqt"))
        if not files:
            QMessageBox.information(self, t("Klasör"), t("Bu klasörde .pdbqt yok."))
            return
        self.add_poses([(f.stem, str(f)) for f in files])

    def _clear(self):
        self._poses.clear()
        self._refresh_list()

    def _pick_rec(self):
        p, _ = QFileDialog.getOpenFileName(
            self, t("Reseptör PDB"), "", "PDB (*.pdb *.ent)")
        if p:
            self.ed_rec.setText(p)

    # ---- iş ----
    # ------------------------------------------------- kurulum / denetim ----

    def _install_amber(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        amber = find_amber_env(self.config.amber_env)
        q = (
            t("AmberTools conda-forge'dan '{}' ortamına kurulacak.").format(ENV_NAME) + "\n"
            + t("Kurulumu yapan") + f": {launcher}\n"
            + t("İndirme birkaç GB, kurulum dakikalar sürebilir.") + "\n\n"
        )
        if amber.ok:
            q += (t("Zaten çalışan bir kurulum var:") + f"\n{amber.path}\n"
                  + t("Yine de kurulsun mu?"))
        else:
            q += t("Devam edilsin mi?")
        if self._launch_setup_job(
            kind="setup", label="AmberTools kurulumu",
            script=build_amber_script(launcher),
            question=q, title="AmberTools kurulumu",
        ):
            # Kurulum bitince araclar yeni ortamda; config'i simdiden
            # isaretlemiyoruz, is basarisiz olabilir. Kullanici is bitince
            # "Ortami denetle"ye basinca find_amber_env zaten bulacak.
            QMessageBox.information(
                self, "AmberTools",
                t("Kurulum İşler sekmesinde başladı.") + "\n\n"
                + t("Bitince bu sekmede 'Ortamı denetle'ye basın.")
            )

    def _check_env(self):
        amber = find_amber_env(self.config.amber_env)
        ob = find_obabel()
        lines = []
        for tool in (amber, ob):
            lines.append(f"{'✓' if tool.ok else '✗'} {tool.name}: "
                         f"{tool.path or tool.note}")
        if amber.ok:
            self.config.amber_env = amber.path
            self.config.save()
        QMessageBox.information(self, t("Ortam"), "\n".join(lines))

    def _start(self):
        rec = Path(self.ed_rec.text().strip() or ".").expanduser()
        if not rec.is_file():
            QMessageBox.warning(self, t("Reseptör"),
                                t("Geçerli bir reseptör PDB dosyası seçin."))
            return
        if rec.suffix.lower() == ".pdbqt":
            QMessageBox.warning(
                self, t("Reseptör"),
                t("PDBQT değil PDB gerekiyor: tleap PDBQT'nin atom tiplerini "
                  "ve kısmi yüklerini okuyamaz. Reseptörü hidrojenli bir PDB "
                  "olarak verin.")
            )
            return
        if not self._poses:
            QMessageBox.warning(self, t("Pozlar"), t("En az bir poz ekleyin."))
            return

        amber = find_amber_env(self.cmb_amber.currentText().strip())
        if not amber.ok:
            QMessageBox.critical(
                self, "AmberTools",
                amber.detail or (t("AmberTools bulunamadı.") + "\n"
                + t("antechamber, parmchk2, tleap, sander, ambpdb ve "
                    "MMPBSA.py gerekli."))
            )
            return

        obabel = find_obabel()
        if not obabel.ok:
            QMessageBox.critical(
                self, "OpenBabel",
                t("obabel bulunamadı: docking pozunu (.pdbqt) antechamber'ın "
                  "okuyabileceği .mol2'ye çevirmek için gerekli.")
            )
            return

        self.config.amber_env = amber.path
        self.config.gbsa_parallel = self.sp_par.value()
        self.config.save()

        poses = list(self._poses)
        parallel = self.sp_par.value()
        keep = self.cb_keep.isChecked()

        def make_script(job_dir: Path) -> str:
            return mmgbsa.build_script(
                job_dir=job_dir,
                amber_env=amber.path,
                obabel=obabel.path,
                receptor_pdb=str(rec),
                poses=poses,
                parallel=parallel,
                keep_intermediates=keep,
            )

        job = self.manager.create(
            "mmgbsa", f"{len(poses)} poz · {rec.stem}", make_script,
            params={"receptor": str(rec), "n_poses": len(poses)},
        )
        job.outdir = str(job.dir)
        job.save()
        job.start()
        self.job_created.emit(job.job_id)

    # ---- sonuç ----
    def show_results(self, dat_path: str):
        rows = mmgbsa.parse_results(dat_path)
        self.table.setRowCount(len(rows))
        for r, (name, dg) in enumerate(rows):
            self.table.setItem(r, 0, QTableWidgetItem(name))
            item = QTableWidgetItem(f"{dg:.2f}")
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, 1, item)
