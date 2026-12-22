"""
Hazırlık sekmesi: SDF/MOL2/MOL/PDB/SMILES → PDBQT (Meeko).

Panel iki yarıya ayrılıyor çünkü iki iş birbirinden bağımsız: ligandlar
ve reseptör. Reseptör tarafında araya bir *envanter* adımı girdi; bu
adım Meeko'nun iki sessiz hatasının önüne geçmek için var ve ikisini de
bu makinede ölçtüm:

1) Ko-kristal ligandı ve sular reseptörde kalıyor. 6Q4G'yi doğrudan
   mk_prepare_receptor'a verdiğimde HJK ligandının 40 atomu ve 642 su
   atomu çıkan PDBQT'de duruyordu — cebi kapalı bir reseptöre docking.
   Meeko yalnızca bir RuntimeWarning basıp devam ediyor.
2) Glikanlar işi tamamen durduruyor: 3IAI'de NAG/MAN/BMA yüzünden
   "Template generation failed" ile düşüyor.

Bu yüzden yapı önce taranıyor, ne çıkacağı tabloda gösteriliyor ve
kullanıcı onaylıyor. Metaller varsayılan olarak KALIYOR: hCA IX gibi
hedeflerde Zn cebin kendisi.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from core import prepare as prep
from core.config import Config
from core.jobs import JobManager
from core.setup_jobs import MEEKO_ENV_NAME, build_meeko_script
from ui.preferences import t
from ui.widgets.setup_mixin import SetupJobMixin

KIND_LABEL = {
    "ligand": "ko-kristal ligand",
    "metal": "metal iyonu",
    "glycan": "glikan",
    "junk": "kriyo/tampon",
    "water": "su",
    "other": "diğer",
}


class PreparePanel(SetupJobMixin, QWidget):
    job_created = Signal(str)
    receptor_ready = Signal(str)     # hazır PDBQT yolu -> Docking sekmesi
    ligands_ready = Signal(str)      # hazır ligand dizini -> Docking sekmesi

    def __init__(self, config: Config, manager: JobManager):
        super().__init__()
        self.config = config
        self.manager = manager
        self._survey: prep.Survey | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        self.lbl_tools = QLabel()
        self.lbl_tools.setWordWrap(True)
        root.addWidget(self.lbl_tools)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_ligand_side())
        split.addWidget(self._build_receptor_side())
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)

        self.refresh_tools()

    # ------------------------------------------------------- ligandlar --

    def _build_ligand_side(self) -> QWidget:
        box = QGroupBox(t("Ligandlar → PDBQT"))
        v = QVBoxLayout(box)
        v.setSpacing(8)

        self.lst_inputs = QListWidget()
        self.lst_inputs.setSelectionMode(QListWidget.ExtendedSelection)
        self.lst_inputs.setMinimumHeight(90)
        v.addWidget(self.lst_inputs, 1)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        b_add = QPushButton(t("Dosya ekle…"))
        b_dir = QPushButton(t("Klasör ekle…"))
        b_del = QPushButton(t("Çıkar"))
        for b in (b_add, b_dir, b_del):
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.ed_lig_out = QLineEdit(
            str(Path(self.config.ligand_dir) if self.config.ligand_dir
                else self.config.work_dir / "ligands_pdbqt"))
        b_out = QPushButton(t("Seç…"))
        r2 = QHBoxLayout(); r2.setContentsMargins(0, 0, 0, 0)
        r2.addWidget(self.ed_lig_out); r2.addWidget(b_out)
        form.addRow(t("Çıktı klasörü:"), r2)

        self.chk_protonate = QCheckBox(
            t("scrub.py ile 3B koordinat ve protonasyon üret"))
        self.chk_protonate.setChecked(bool(self.config.prep_protonate))
        self.chk_protonate.setToolTip(
            t("Meeko 3B koordinat ve doğru protonasyon bekler, kendisi "
              "üretmez. Kapatırsanız 2B bir SDF sessizce düzlemsel bir "
              "PDBQT'ye dönüşür ve docking anlamsız olur."))
        form.addRow("", self.chk_protonate)

        self.sp_ph = QDoubleSpinBox()
        self.sp_ph.setRange(0.0, 14.0)
        self.sp_ph.setSingleStep(0.5)
        self.sp_ph.setValue(float(self.config.prep_ph))
        form.addRow("pH:", self.sp_ph)

        self.cmb_charge = QComboBox()
        self.cmb_charge.addItems(prep.CHARGE_MODELS)
        k = self.cmb_charge.findText(self.config.prep_charge_model)
        self.cmb_charge.setCurrentIndex(k if k >= 0 else 0)
        form.addRow(t("Yük modeli:"), self.cmb_charge)

        self.chk_rigid_macro = QCheckBox(t("Makrosiklikleri katı tut"))
        self.chk_hydrate = QCheckBox(t("Suyla hidratla (-w)"))
        r3 = QHBoxLayout(); r3.setContentsMargins(0, 0, 0, 0)
        r3.addWidget(self.chk_rigid_macro); r3.addWidget(self.chk_hydrate)
        r3.addStretch()
        form.addRow("", r3)
        v.addLayout(form)

        self.btn_lig_run = QPushButton(t("Ligandları hazırla"))
        self.btn_lig_run.setObjectName("primary")
        v.addWidget(self.btn_lig_run)

        hint = QLabel(t(
            "Birden çok girdi aynı molekül adını taşıyabilir; çıktı adı "
            "molekül adından türetildiği için çakışanlara girdi adı "
            "eklenir ve işin sonunda kaç tane olduğu yazılır."))
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        v.addWidget(hint)

        b_add.clicked.connect(self.add_files)
        b_dir.clicked.connect(self.add_dir)
        b_del.clicked.connect(self.remove_selected)
        b_out.clicked.connect(self.pick_lig_out)
        self.btn_lig_run.clicked.connect(self.run_ligands)
        return box

    # -------------------------------------------------------- reseptör --

    def _build_receptor_side(self) -> QWidget:
        box = QGroupBox(t("Reseptör → PDBQT"))
        v = QVBoxLayout(box)
        v.setSpacing(8)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.ed_rec_in = QLineEdit()
        self.ed_rec_in.setPlaceholderText(t("kristal yapı (.pdb / .cif)"))
        b_rec = QPushButton(t("Seç…"))
        r = QHBoxLayout(); r.setContentsMargins(0, 0, 0, 0)
        r.addWidget(self.ed_rec_in); r.addWidget(b_rec)
        form.addRow(t("Yapı:"), r)

        self.ed_chains = QLineEdit()
        self.ed_chains.setPlaceholderText(t("boş = hepsi, örn. A veya A,B"))
        form.addRow(t("Zincir:"), self.ed_chains)

        self.cmb_altloc = QComboBox()
        self.cmb_altloc.addItems(["A", "B", "C"])
        form.addRow(t("Alternatif konum:"), self.cmb_altloc)
        v.addLayout(form)

        self.tbl_het = QTableWidget(0, 4)
        self.tbl_het.setHorizontalHeaderLabels(
            [t("Kalıntı"), t("Tür"), t("Atom"), t("Kalsın")])
        self.tbl_het.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeToContents)
        self.tbl_het.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.Stretch)
        self.tbl_het.verticalHeader().setVisible(False)
        self.tbl_het.setMinimumHeight(120)
        v.addWidget(self.tbl_het, 1)

        self.lbl_survey = QLabel()
        self.lbl_survey.setWordWrap(True)
        self.lbl_survey.setObjectName("hint")
        v.addWidget(self.lbl_survey)

        box_form = QFormLayout()
        box_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.ed_ref_lig = QLineEdit()
        self.ed_ref_lig.setPlaceholderText(
            t("referans ligand PDB — kutu bunu sarar (önerilen)"))
        b_ref = QPushButton(t("Seç…"))
        r4 = QHBoxLayout(); r4.setContentsMargins(0, 0, 0, 0)
        r4.addWidget(self.ed_ref_lig); r4.addWidget(b_ref)
        box_form.addRow(t("Kutu referansı:"), r4)

        self.sp_pad = QDoubleSpinBox()
        self.sp_pad.setRange(0.0, 20.0)
        self.sp_pad.setValue(5.0)
        self.sp_pad.setSuffix(" Å")
        box_form.addRow(t("Dolgu:"), self.sp_pad)

        self.chk_gpf = QCheckBox(t("AutoGrid girdisi (.gpf) de yaz"))
        self.chk_allow_bad = QCheckBox(
            t("Şablona uymayan kalıntıları sil (-a) — riskli"))
        self.chk_allow_bad.setToolTip(
            t("Meeko eksik atomlu ya da tanımadığı kalıntıları kendi "
              "kararıyla atar. İşi yürütür ama neyin gittiğini logdan "
              "okumak gerekir."))
        box_form.addRow("", self.chk_gpf)
        box_form.addRow("", self.chk_allow_bad)
        v.addLayout(box_form)

        rowb = QHBoxLayout()
        rowb.setContentsMargins(0, 0, 0, 0)
        self.btn_survey = QPushButton(t("Yapıyı tara"))
        self.btn_rec_run = QPushButton(t("Reseptörü hazırla"))
        self.btn_rec_run.setObjectName("primary")
        self.btn_rec_run.setEnabled(False)
        rowb.addWidget(self.btn_survey)
        rowb.addWidget(self.btn_rec_run)
        v.addLayout(rowb)

        b_rec.clicked.connect(self.pick_receptor)
        b_ref.clicked.connect(self.pick_ref_ligand)
        self.btn_survey.clicked.connect(self.run_survey)
        self.btn_rec_run.clicked.connect(self.run_receptor)
        return box

    # ----------------------------------------------------------- araçlar --

    def refresh_tools(self):
        mk_l = prep.find_mk_ligand(self.config.meeko_env)
        mk_r = prep.find_mk_receptor(self.config.meeko_env)
        scrub = prep.find_scrub(self.config.meeko_env)
        ok = bool(mk_l and mk_r)
        ver = prep.meeko_version(mk_l) if mk_l else ""
        if ok:
            msg = t("Meeko hazır") + (f" (v{ver})" if ver else "")
            if not scrub:
                msg += "  ·  " + t(
                    "scrub.py yok: SMILES girdisi ve protonasyon "
                    "kullanılamaz")
            self.lbl_tools.setObjectName("hint" if scrub else "banner_note")
        else:
            msg = t("Meeko bulunamadı — Araçlar → Kurulum ve ortam… → "
                    "Meeko kur")
            self.lbl_tools.setObjectName("warn")
        self.lbl_tools.setText(msg)
        self.lbl_tools.style().unpolish(self.lbl_tools)
        self.lbl_tools.style().polish(self.lbl_tools)
        self.btn_lig_run.setEnabled(bool(mk_l))
        self.btn_survey.setEnabled(True)
        self._mk_lig, self._mk_rec, self._scrub = mk_l, mk_r, scrub

    def _meeko_or_warn(self, which: str) -> str:
        path = self._mk_lig if which == "ligand" else self._mk_rec
        if path:
            return path
        launcher = self._conda_or_warn()
        if not launcher:
            return ""
        if QMessageBox.question(
            self, t("Meeko bulunamadı"),
            t("Meeko kurulu değil. '{}' ortamına şimdi kurulsun mu?")
            .format(MEEKO_ENV_NAME),
        ) == QMessageBox.Yes:
            self._launch_setup_job(
                kind="setup", label="Meeko kurulumu",
                script=build_meeko_script(launcher),
                question=t("Devam edilsin mi?"), title=t("Meeko kurulumu"),
            )
        return ""

    # ------------------------------------------------------ ligand akış --

    def add_files(self):
        pats = " ".join("*" + e for e in prep.LIGAND_INPUTS)
        paths, _ = QFileDialog.getOpenFileNames(
            self, t("Ligand dosyaları"), "",
            f"{t('Ligand girdileri')} ({pats});;{t('Tüm dosyalar')} (*)")
        self._add_paths(paths)

    def add_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("Ligand klasörü"))
        if not d:
            return
        found = [str(p) for p in sorted(Path(d).iterdir())
                 if p.suffix.lower() in prep.LIGAND_INPUTS]
        if not found:
            QMessageBox.information(
                self, t("Boş"),
                t("Bu klasörde tanınan ligand girdisi yok ({}).")
                .format(", ".join(prep.LIGAND_INPUTS)))
            return
        self._add_paths(found)

    def _add_paths(self, paths):
        have = {self.lst_inputs.item(i).text()
                for i in range(self.lst_inputs.count())}
        for p in paths:
            if p and p not in have:
                self.lst_inputs.addItem(p)

    def remove_selected(self):
        for item in self.lst_inputs.selectedItems():
            self.lst_inputs.takeItem(self.lst_inputs.row(item))

    def pick_lig_out(self):
        d = QFileDialog.getExistingDirectory(self, t("Çıktı klasörü"))
        if d:
            self.ed_lig_out.setText(d)

    def run_ligands(self):
        mk = self._meeko_or_warn("ligand")
        if not mk:
            return
        inputs = [Path(self.lst_inputs.item(i).text())
                  for i in range(self.lst_inputs.count())]
        if not inputs:
            QMessageBox.warning(self, t("Girdi yok"),
                                t("Önce en az bir ligand dosyası ekleyin."))
            return
        out_dir = Path(self.ed_lig_out.text()).expanduser()
        if not out_dir.name:
            QMessageBox.warning(self, t("Çıktı yok"),
                                t("Bir çıktı klasörü seçin."))
            return

        smiles = [p for p in inputs
                  if p.suffix.lower() in (".smi", ".smiles", ".txt")]
        if smiles and not self._scrub:
            QMessageBox.warning(
                self, t("scrub.py yok"),
                t("SMILES girdisi 3B koordinat üretmeyi gerektiriyor ama "
                  "scrub.py bulunamadı. Bu girdiler atlanacak."))

        from core.tools import find_obabel
        self.config.prep_protonate = self.chk_protonate.isChecked()
        self.config.prep_ph = self.sp_ph.value()
        self.config.prep_charge_model = self.cmb_charge.currentText()
        self.config.ligand_dir = str(out_dir)
        self.config.save()

        script = prep.build_ligand_script(
            inputs=inputs, out_dir=out_dir, mk_bin=mk,
            scrub_bin=self._scrub if self.chk_protonate.isChecked() else "",
            protonate=self.chk_protonate.isChecked(),
            ph=self.sp_ph.value(),
            charge_model=self.cmb_charge.currentText(),
            rigid_macrocycles=self.chk_rigid_macro.isChecked(),
            add_hydrate=self.chk_hydrate.isChecked(),
            obabel_bin=find_obabel().path,
        )
        job = self.manager.create(
            "prep", f"Ligand hazırlığı ({len(inputs)})", script)
        job.start()
        self.job_created.emit(job.job_id)
        self.ligands_ready.emit(str(out_dir))

    # ---------------------------------------------------- reseptör akış --

    def pick_receptor(self):
        path, _ = QFileDialog.getOpenFileName(
            self, t("Yapı dosyası"), "",
            f"{t('Yapı')} (*.pdb *.cif *.mmcif);;{t('Tüm dosyalar')} (*)")
        if path:
            self.ed_rec_in.setText(path)
            self.btn_rec_run.setEnabled(False)
            self.run_survey()

    def pick_ref_ligand(self):
        path, _ = QFileDialog.getOpenFileName(
            self, t("Referans ligand"), "",
            f"{t('Yapı')} (*.pdb *.pdbqt *.sdf *.mol2)")
        if path:
            self.ed_ref_lig.setText(path)

    def run_survey(self):
        src = Path(self.ed_rec_in.text()).expanduser()
        if not src.is_file():
            QMessageBox.warning(self, t("Yapı yok"),
                                t("Önce bir yapı dosyası seçin."))
            return
        s = prep.survey_pdb(src)
        self._survey = s
        if s.error:
            self.lbl_survey.setText(t("Okunamadı") + f": {s.error}")
            self.btn_rec_run.setEnabled(False)
            return

        keep = prep.suggested_keep(s)
        self.tbl_het.setRowCount(len(s.het))
        for r, h in enumerate(s.het):
            self.tbl_het.setItem(r, 0, QTableWidgetItem(h.resname))
            self.tbl_het.setItem(
                r, 1, QTableWidgetItem(
                    f"{t(KIND_LABEL.get(h.kind, h.kind))} · "
                    f"{h.copies}x · {t('zincir')} "
                    f"{','.join(sorted(set(h.chains))[:4])}"))
            self.tbl_het.setItem(r, 2, QTableWidgetItem(str(h.atoms)))
            chk = QCheckBox()
            chk.setChecked(h.resname in keep)
            w = QWidget(); lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setAlignment(Qt.AlignCenter)
            lay.addWidget(chk)
            self.tbl_het.setCellWidget(r, 3, w)

        if s.altlocs:
            self.cmb_altloc.clear()
            self.cmb_altloc.addItems(s.altlocs)
        if s.chains and not self.ed_chains.text().strip():
            self.ed_chains.setPlaceholderText(
                t("boş = hepsi") + f" ({', '.join(s.chains)})")

        parts = [
            t("{} protein atomu, zincir {}").format(
                s.protein_atoms, ", ".join(s.chains) or "-"),
            t("{} hidrojen").format(s.hydrogens),
        ]
        if s.models > 1:
            parts.append(t("{} model (ilki kullanılır)").format(s.models))
        if s.altloc_residues:
            parts.append(t("{} kalıntıda alternatif konum").format(
                len(s.altloc_residues)))
        glyc = s.by_kind("glycan")
        if glyc:
            parts.append(t(
                "glikan var ({}) — Meeko bunlarda durur, işareti kaldırın"
            ).format(", ".join(g.resname for g in glyc)))
        lig = s.by_kind("ligand")
        if lig:
            parts.append(t(
                "ko-kristal ligand ({}) varsayılan olarak ÇIKARILIYOR; "
                "tutarsanız cep kapalı kalır"
            ).format(", ".join(g.resname for g in lig)))
        self.lbl_survey.setText(" · ".join(parts))
        self.btn_rec_run.setEnabled(True)

    def _keep_set(self) -> set[str]:
        keep = set()
        for r in range(self.tbl_het.rowCount()):
            w = self.tbl_het.cellWidget(r, 3)
            chk = w.findChild(QCheckBox) if w else None
            if chk is not None and chk.isChecked():
                item = self.tbl_het.item(r, 0)
                if item:
                    keep.add(item.text())
        return keep

    def run_receptor(self):
        mk = self._meeko_or_warn("receptor")
        if not mk:
            return
        src = Path(self.ed_rec_in.text()).expanduser()
        if not src.is_file():
            QMessageBox.warning(self, t("Yapı yok"),
                                t("Önce bir yapı dosyası seçin."))
            return

        # ---- kutu: referans ligand, yoksa Docking sekmesindeki kutu ----
        # Kutu olmadan .gpf yazdirilamiyor: meeko "missing box center to
        # write .gpf file for autogrid4" deyip cikis 2 ile dusuyor.
        # Olctum; bu yuzden kutu yoksa gpf istegini sessizce yok saymak
        # yerine ya Docking sekmesinin kutusunu kullaniyoruz ya da ne
        # olacagini soyleyip soruyoruz.
        ref = self.ed_ref_lig.text().strip()
        center = size = None
        if not ref:
            c = list(self.config.center or [])
            z = list(self.config.size or [])
            if len(z) == 3 and all(v > 0 for v in z):
                center, size = tuple(c), tuple(z)
            if center is None and self.chk_gpf.isChecked():
                QMessageBox.warning(
                    self, t("Kutu yok"),
                    t("AutoGrid girdisi (.gpf) kutu gerektiriyor ama ne "
                      "referans ligand verildi ne de Docking sekmesinde "
                      "bir kutu var. Meeko bu yüzden düşer.") + "\n\n"
                    + t("Önce Docking sekmesinde kutuyu girin (ya da "
                        "AutoSite ile bulun), veya bir referans ligand "
                        "seçin."))
                return
            if center is None:
                QMessageBox.information(
                    self, t("Kutu yok"),
                    t("Kutu referansı verilmedi. Reseptör PDBQT'si yine "
                      "yazılır ama kutuyu Docking sekmesinde elle "
                      "girmeniz (ya da AutoSite ile bulmanız) gerekir."))

        chains = {c.strip() for c in self.ed_chains.text().split(",")
                  if c.strip()}
        keep = self._keep_set()
        out_dir = self.config.work_dir / "receptor_prep"
        out_dir.mkdir(parents=True, exist_ok=True)
        clean = out_dir / f"{src.stem}_clean.pdb"

        try:
            res = prep.clean_pdb(
                src, clean, keep_het=keep, keep_chains=chains or None,
                altloc=self.cmb_altloc.currentText(),
            )
        except OSError as exc:
            QMessageBox.critical(self, t("Temizleme düştü"), str(exc))
            return

        dropped = res["dropped"]
        summary = ", ".join(f"{k}:{v}" for k, v in
                            sorted(dropped.items(), key=lambda x: -x[1])[:8])
        if QMessageBox.question(
            self, t("Temizlenen yapı"),
            t("Kalan atom: {}").format(res["kept_atoms"]) + "\n"
            + (t("Çıkarılan: {}").format(summary) if summary
               else t("Hiçbir şey çıkarılmadı.")) + "\n\n"
            + t("Tutulan het kalıntılar: {}").format(
                ", ".join(sorted(keep)) or t("yok")) + "\n\n"
            + t("Meeko bu dosyayla çalıştırılsın mı?") + f"\n{clean}",
        ) != QMessageBox.Yes:
            return

        script = prep.build_receptor_script(
            clean_pdb_path=clean, out_dir=out_dir, mk_bin=mk,
            basename=src.stem,
            default_altloc=self.cmb_altloc.currentText(),
            box_enveloping=ref, padding=self.sp_pad.value(),
            box_center=center, box_size=size,
            allow_bad_res=self.chk_allow_bad.isChecked(),
            write_gpf=self.chk_gpf.isChecked(),
        )
        job = self.manager.create("prep", f"Reseptör hazırlığı ({src.stem})",
                                  script)
        job.start()
        self.job_created.emit(job.job_id)
        self.receptor_ready.emit(str(out_dir / f"{src.stem}.pdbqt"))
