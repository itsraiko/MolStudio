"""
MD sekmesi: protein-ligand kompleksi, GROMACS + acpype.

Kurulum sırası: ligand pozu → acpype (GAFF2/AM1-BCC) → pdb2gmx → topoloji
birleştirme → kutu/çözücü/iyon → EM → NVT → NPT → üretim → analiz.

Panel bir hesaplamayı doğrudan koşmaz; bir iş üretir ve kuyruğa atar. 20 ns'lik
bir koşu bu dizüstünde saatler sürüyor, arayüzün o süre boyunca ayakta kalması
gerekmemeli.
"""
from __future__ import annotations

from ui.preferences import t
import os
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from core import md
from core.config import Config
from core.jobs import JobManager
from core.setup_jobs import (
    ENV_NAME, build_acpype_script, build_gromacs_script,
)
from ui.widgets.setup_mixin import SetupJobMixin
from core.tools import find_acpype, find_gmx, find_obabel


class MDPanel(SetupJobMixin, QWidget):
    job_created = Signal(str)

    def __init__(self, config: Config, manager: JobManager):
        super().__init__()
        self.config = config
        self.manager = manager

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # ---- sistem ----
        gb = QGroupBox(t("Sistem"))
        form = QFormLayout(gb)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.ed_rec = QLineEdit(self.config.receptor)
        self.ed_rec.setPlaceholderText(t("reseptör PDB"))
        btn_rec = QPushButton(t("Seç…"))
        r1 = QHBoxLayout(); r1.setContentsMargins(0, 0, 0, 0)
        r1.addWidget(self.ed_rec); r1.addWidget(btn_rec)
        form.addRow(t("Reseptör (PDB):"), r1)

        self.ed_lig = QLineEdit()
        self.ed_lig.setPlaceholderText(
            t("docking pozu (.pdbqt) ya da .mol2 / .sdf"))
        btn_lig = QPushButton(t("Seç…"))
        r2 = QHBoxLayout(); r2.setContentsMargins(0, 0, 0, 0)
        r2.addWidget(self.ed_lig); r2.addWidget(btn_lig)
        form.addRow(t("Ligand pozu:"), r2)

        self.sp_charge = QSpinBox()
        self.sp_charge.setRange(-10, 10)
        self.sp_charge.setValue(0)
        self.cb_auto_charge = QCheckBox(t("yükü dosyadan hesapla"))
        self.cb_auto_charge.setChecked(True)
        self.cb_auto_charge.setToolTip(
            t("mol2'deki kısmi yüklerin toplamını en yakın tam sayıya "
              "yuvarlar. Yük yanlışsa antechamber/sqm başka bir molekülü "
              "parametrize eder ve bunu hiçbir yerde söylemez.")
        )
        r3 = QHBoxLayout(); r3.setContentsMargins(0, 0, 0, 0)
        r3.addWidget(self.cb_auto_charge); r3.addWidget(QLabel(t("net yük:")))
        r3.addWidget(self.sp_charge); r3.addStretch()
        form.addRow(t("Ligand yükü:"), r3)

        self.ed_resname = QLineEdit("LIG")
        self.ed_resname.setMaxLength(3)
        form.addRow(t("Ligand residü adı:"), self.ed_resname)
        root.addWidget(gb)

        # ---- kuvvet alanı / kutu ----
        gb2 = QGroupBox(t("Kuvvet alanı ve kutu"))
        f2 = QFormLayout(gb2)

        # Listeler kurulu GROMACS'in top/ dizininden okunuyor. Sabit bir
        # liste, bu makinede olmayan bir kuvvet alanini ya da o kuvvet
        # alaninin tanimadigi bir su modelini sectirir; ikisi de pdb2gmx'i
        # dusurur.
        self.cmb_ff = QComboBox()
        self.cmb_water = QComboBox()
        f2.addRow("Protein FF:", self.cmb_ff)
        f2.addRow(t("Su modeli:"), self.cmb_water)

        self.lbl_ff_note = QLabel()
        self.lbl_ff_note.setWordWrap(True)
        self.lbl_ff_note.setObjectName("hint")
        f2.addRow("", self.lbl_ff_note)

        self.lbl_ff_warn = QLabel()
        self.lbl_ff_warn.setWordWrap(True)
        self.lbl_ff_warn.setObjectName("warn")
        self.lbl_ff_warn.setVisible(False)
        f2.addRow("", self.lbl_ff_warn)

        self.cmb_ff.currentTextChanged.connect(self._sync_water_models)
        self.cmb_water.currentTextChanged.connect(self._sync_ff_warning)
        self._reload_force_fields()

        self.cmb_box = QComboBox()
        self.cmb_box.addItems(["dodecahedron", "cubic", "octahedron"])
        self.sp_dist = QDoubleSpinBox(); self.sp_dist.setRange(0.5, 3.0)
        self.sp_dist.setSingleStep(0.1); self.sp_dist.setValue(1.0); self.sp_dist.setSuffix(" nm")
        self.sp_salt = QDoubleSpinBox(); self.sp_salt.setRange(0.0, 1.0)
        self.sp_salt.setSingleStep(0.05); self.sp_salt.setValue(0.15); self.sp_salt.setSuffix(" M")
        r4 = QHBoxLayout(); r4.setContentsMargins(0, 0, 0, 0)
        r4.addWidget(self.cmb_box); r4.addWidget(QLabel(t("kenar:"))); r4.addWidget(self.sp_dist)
        r4.addWidget(QLabel(t("tuz:"))); r4.addWidget(self.sp_salt); r4.addStretch()
        f2.addRow(t("Kutu:"), r4)
        root.addWidget(gb2)

        # ---- koşu ----
        gb3 = QGroupBox(t("Koşu"))
        f3 = QFormLayout(gb3)

        self.sp_ns = QDoubleSpinBox(); self.sp_ns.setRange(0.1, 10000)
        self.sp_ns.setDecimals(1); self.sp_ns.setValue(float(self.config.md_ns))
        self.sp_ns.setSuffix(" ns")
        self.sp_temp = QDoubleSpinBox(); self.sp_temp.setRange(100, 500)
        self.sp_temp.setValue(float(self.config.md_temp)); self.sp_temp.setSuffix(" K")
        self.sp_nvt = QSpinBox(); self.sp_nvt.setRange(10, 10000)
        self.sp_nvt.setValue(200); self.sp_nvt.setSuffix(" ps")
        self.sp_npt = QSpinBox(); self.sp_npt.setRange(10, 20000)
        self.sp_npt.setValue(500); self.sp_npt.setSuffix(" ps")
        r5 = QHBoxLayout(); r5.setContentsMargins(0, 0, 0, 0)
        r5.addWidget(QLabel(t("üretim:"))); r5.addWidget(self.sp_ns)
        r5.addWidget(QLabel("NVT:")); r5.addWidget(self.sp_nvt)
        r5.addWidget(QLabel("NPT:")); r5.addWidget(self.sp_npt)
        r5.addWidget(QLabel("T:")); r5.addWidget(self.sp_temp)
        r5.addStretch()
        f3.addRow(t("Süreler:"), r5)

        self.cb_gpu = QCheckBox(t("GPU kullan (-nb/-pme/-bonded gpu)"))
        self.cb_gpu.setChecked(bool(self.config.md_gpu))
        self.sp_omp = QSpinBox(); self.sp_omp.setRange(1, 128)
        self.sp_omp.setValue(min(int(self.config.md_ntomp), os.cpu_count() or 8))
        self.cb_prep_only = QCheckBox(t("yalnızca sistemi hazırla (koşma)"))
        self.cb_prep_only.setToolTip(
            t("Topoloji, kutu, çözücü ve index üretilir; EM/NVT/NPT/üretim "
              "koşulmaz. Sistemi başka bir makinede (örn. kümede) "
              "koşacaksanız.")
        )
        r6 = QHBoxLayout(); r6.setContentsMargins(0, 0, 0, 0)
        r6.addWidget(self.cb_gpu); r6.addWidget(QLabel(t("OpenMP iş parçacığı:")))
        r6.addWidget(self.sp_omp); r6.addWidget(self.cb_prep_only); r6.addStretch()
        f3.addRow(t("Donanım:"), r6)

        self.lbl_resume = QLabel(
            t("İş yarıda kalırsa aynı işi yeniden başlatmak kaldığı yerden "
              "devam eder: tamamlanmış adımlar atlanır, üretim "
              "checkpoint'ten (-cpi) sürer.")
        )
        self.lbl_resume.setWordWrap(True)
        self.lbl_resume.setObjectName("hint")
        f3.addRow("", self.lbl_resume)

        self.btn_install = QPushButton(t("acpype kur"))
        self.btn_gmx = QPushButton(t("GROMACS kur"))
        self.btn_gmx.setToolTip(
            t("Kaynaktan, CUDA ile, ~/tools altına derler (sudo gerekmez). "
              "Kuvvet alanları GROMACS'in kendisiyle gelir, ayrıca "
              "kurulmaz.")
        )
        self.btn_env = QPushButton(t("Ortamı denetle"))
        self.btn_run = QPushButton(t("MD başlat"))
        self.btn_run.setObjectName("primary")
        bar = QHBoxLayout(); bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.btn_install); bar.addWidget(self.btn_gmx)
        bar.addWidget(self.btn_env)
        bar.addStretch(); bar.addWidget(self.btn_run)
        f3.addRow("", bar)
        root.addWidget(gb3)
        root.addStretch()

        btn_rec.clicked.connect(self._pick_rec)
        btn_lig.clicked.connect(self._pick_lig)
        self.cb_auto_charge.toggled.connect(lambda on: self.sp_charge.setEnabled(not on))
        self.sp_charge.setEnabled(False)
        self.btn_env.clicked.connect(self._check_env)
        self.btn_run.clicked.connect(self._start)
        self.btn_install.clicked.connect(self._install_acpype)
        self.btn_gmx.clicked.connect(self._install_gromacs)

    def _pick_rec(self):
        p, _ = QFileDialog.getOpenFileName(
            self, t("Reseptör PDB"), "", "PDB (*.pdb *.ent)")
        if p:
            self.ed_rec.setText(p)

    def _pick_lig(self):
        p, _ = QFileDialog.getOpenFileName(
            self, t("Ligand pozu"), "", "Ligand (*.pdbqt *.mol2 *.sdf *.pdb)"
        )
        if p:
            self.ed_lig.setText(p)

    def set_ligand(self, path: str):
        self.ed_lig.setText(path)

    # ---- kuvvet alani / su modeli ----

    def _reload_force_fields(self):
        """Kurulu GROMACS'i okuyup iki listeyi de doldurur."""
        gmx = find_gmx(self.config.gmx_bin)
        self._gmx_path = gmx.path if gmx.ok else ""
        ffs = md.force_fields(self._gmx_path) if self._gmx_path else list(md.FALLBACK_FORCE_FIELDS)

        want = self.config.md_force_field or md.DEFAULT_FORCE_FIELD
        self.cmb_ff.blockSignals(True)
        self.cmb_ff.clear()
        self.cmb_ff.addItems(ffs)
        i = self.cmb_ff.findText(want)
        if i < 0:
            i = self.cmb_ff.findText(md.DEFAULT_FORCE_FIELD)
        self.cmb_ff.setCurrentIndex(max(0, i))
        self.cmb_ff.blockSignals(False)

        self._sync_water_models(self.cmb_ff.currentText(),
                                prefer=self.config.md_water or md.DEFAULT_WATER)

    def _sync_water_models(self, ff: str, prefer: str = ""):
        if not ff:
            return
        models = (md.water_models(self._gmx_path, ff) if self._gmx_path
                  else list(md.FALLBACK_WATER_MODELS))
        # Onceden dengelenmis kutusu olmayan bir modeli listeleme: secilirse
        # cozucu adimi ya duser ya da yanlis site sayisiyla kurar.
        models = [m for m in models if m in md.SOLVENT_BOX]
        native = md.FF_NATIVE_WATER.get(ff, "")
        target = prefer or self.cmb_water.currentText() or native

        self.cmb_water.blockSignals(True)
        self.cmb_water.clear()
        self.cmb_water.addItems(models)
        k = self.cmb_water.findText(target)
        if k < 0:
            k = self.cmb_water.findText(native)
        self.cmb_water.setCurrentIndex(max(0, k))
        self.cmb_water.blockSignals(False)

        self.lbl_ff_note.setText(
            t("Ligand her durumda GAFF2 / AM1-BCC ile parametrize edilir "
              "(acpype). Protein kuvvet alanları ve su modelleri kurulu "
              "GROMACS'ten okunuyor")
            + (f" ({self._gmx_path})." if self._gmx_path else
               t("; gmx bulunamadı, yedek liste gösteriliyor."))
        )
        self._sync_ff_warning(self.cmb_water.currentText())

    def _sync_ff_warning(self, water: str):
        ff = self.cmb_ff.currentText()
        native = md.FF_NATIVE_WATER.get(ff, "")
        if native and water and water != native:
            self.lbl_ff_warn.setText(
                t("Uyarı: {ff} kuvvet alanı {native} suyu içinde "
                  "türetildi; {water} ile koşmak parametrizasyonun dışına "
                  "çıkmaktır. Kasıtlı bir karşılaştırma yapmıyorsan geri "
                  "al.").format(ff=ff, native=native, water=water)
            )
            self.lbl_ff_warn.setVisible(True)
        else:
            self.lbl_ff_warn.setVisible(False)

    def _install_acpype(self):
        launcher = self._conda_or_warn()
        if not launcher:
            return
        acp = find_acpype(self.config.acpype_env)
        gmx = find_gmx(self.config.gmx_bin)
        q = (
            t("acpype + openbabel conda-forge'dan '{}' ortamına kurulacak "
              "(AmberTools'u bağımlılık olarak getirir).").format(ENV_NAME) + "\n"
            + t("Kurulumu yapan") + f": {launcher}\n"
            + t("İndirme birkaç GB.") + "\n\n"
        )
        if acp.ok:
            q += (t("Zaten çalışan bir acpype var:") + f"\n{acp.path}\n"
                  + t("Yine de kurulsun mu?"))
        else:
            q += t("Devam edilsin mi?")
        if not gmx.ok:
            # GROMACS'i buradan kurmuyoruz ve bunu sessizce gecmiyoruz:
            # conda-forge gromacs'i CPU derlemesi, kullanicinin kendi CUDA
            # derlemesinin yerine gecerse MD 100 kat yavaslar.
            q += "\n\n" + t("Not: GROMACS da bulunamadı. Bu tuş GROMACS "
                             "kurmaz: conda'daki paket CPU derlemesi ve "
                             "GPU'nuzu kullanmaz. GROMACS'i CUDA ile "
                             "kendiniz derleyin.")
        if self._launch_setup_job(
            kind="setup", label="acpype kurulumu",
            script=build_acpype_script(launcher),
            question=q, title="acpype kurulumu",
        ):
            QMessageBox.information(
                self, "acpype",
                t("Kurulum İşler sekmesinde başladı.") + "\n\n"
                + t("Bitince bu sekmede 'Ortamı denetle'ye basın.")
            )

    def _install_gromacs(self):
        """
        GROMACS'i kaynaktan, CUDA ile derleyen is.

        conda paketi bilerek kullanilmiyor: CPU derlemesi ve kullanicinin
        CUDA derlemesinin onune gecerse MD'yi sessizce iki mertebe
        yavaslatir. Ev dizinine kuruyoruz, sudo gerekmiyor.
        """
        from pathlib import Path as _P

        base = _P.home() / "tools"
        gmx = find_gmx(self.config.gmx_bin)
        q = (
            t("GROMACS kaynaktan derlenip {}/gromacs-<sürüm> altına "
              "kurulacak (sudo gerekmez).").format(base) + "\n\n"
            + t("Gerekli: CUDA Toolkit (nvcc), cmake, make, g++.") + "\n"
            + t("Derleme 20–60 dakika sürebilir; paralellik boş belleğe göre "
                "sınırlanır (nproc kadar nvcc bu makinede belleği "
                "taşırır).") + "\n\n"
            + t("Not: kuvvet alanları — ff19SB dahil — GROMACS'in kendisiyle "
                "gelir, ayrıca kurulmaz.") + "\n\n"
        )
        if gmx.ok:
            q += (t("Zaten kurulu:") + f"\n{gmx.path}\n({gmx.version}"
                  + (f", {gmx.detail}" if gmx.detail else "")
                  + ")\n" + t("Yine de yeni bir sürüm derlensin mi?"))
        else:
            q += t("Devam edilsin mi?")
        if self._launch_setup_job(
            kind="setup", label="GROMACS derleme",
            script=build_gromacs_script(prefix_base=base),
            question=q, title="GROMACS kurulumu",
        ):
            QMessageBox.information(
                self, "GROMACS",
                t("Derleme İşler sekmesinde başladı; uzun sürer.") + "\n\n"
                + t("Bitince bu sekmede 'Ortamı denetle'ye basın: yeni "
                    "kurulum ~/tools altında kendiliğinden bulunur.")
            )

    def _check_env(self):
        gmx = find_gmx(self.config.gmx_bin)
        acp = find_acpype(self.config.acpype_env)
        ob = find_obabel()
        lines = []
        for tool in (gmx, acp, ob):
            mark = "✓" if tool.ok else "✗"
            lines.append(f"{mark} {tool.name}: {tool.path or tool.detail}"
                         + (f"  ({tool.version})" if tool.version else "")
                         + (f"  [{tool.detail}]" if tool.ok and tool.detail else ""))
        QMessageBox.information(self, t("MD ortamı"), "\n".join(lines))

    def _start(self):
        rec = Path(self.ed_rec.text().strip() or ".").expanduser()
        lig = Path(self.ed_lig.text().strip() or ".").expanduser()
        if not rec.is_file():
            QMessageBox.warning(self, t("Reseptör"),
                                t("Geçerli bir reseptör PDB dosyası seçin."))
            return
        if rec.suffix.lower() == ".pdbqt":
            QMessageBox.warning(
                self, t("Reseptör"),
                t("pdb2gmx PDBQT okumaz: reseptörü PDB olarak verin.")
            )
            return
        if not lig.is_file():
            QMessageBox.warning(self, "Ligand", t("Geçerli bir ligand pozu seçin."))
            return

        gmx = find_gmx(self.config.gmx_bin)
        if not gmx.ok:
            QMessageBox.critical(self, "GROMACS", gmx.detail or t("gmx bulunamadı."))
            return
        acp = find_acpype(self.config.acpype_env)
        if not acp.ok:
            QMessageBox.critical(
                self, "acpype",
                t("acpype bulunamadı: ligandın GAFF2 topolojisi onsuz "
                  "üretilemez.") + "\n"
                + t("Kurulum: pip install acpype (AmberTools ortamının "
                    "içine).")
            )
            return
        ob = find_obabel()
        if lig.suffix.lower() in (".pdbqt", ".pdb") and not ob.ok:
            QMessageBox.critical(
                self, "OpenBabel",
                t("obabel bulunamadı: .pdbqt pozunu .mol2'ye çevirmek için "
                  "gerekli.")
            )
            return

        self.config.gmx_bin = gmx.path
        self.config.acpype_env = acp.path
        self.config.md_force_field = self.cmb_ff.currentText()
        self.config.md_water = self.cmb_water.currentText()
        self.config.md_ns = self.sp_ns.value()
        self.config.md_temp = self.sp_temp.value()
        self.config.md_ntomp = self.sp_omp.value()
        self.config.md_gpu = self.cb_gpu.isChecked()
        self.config.save()

        resname = (self.ed_resname.text().strip().upper() or "LIG")[:3]
        md_ns = self.sp_ns.value()
        temp = self.sp_temp.value()
        nvt_ps = float(self.sp_nvt.value())
        npt_ps = float(self.sp_npt.value())
        charge = None if self.cb_auto_charge.isChecked() else self.sp_charge.value()
        prep_only = self.cb_prep_only.isChecked()

        def make_script(job_dir: Path) -> str:
            md.render_mdp(
                out_dir=job_dir,
                temp=temp,
                nvt_ps=nvt_ps,
                npt_ps=npt_ps,
                md_ns=md_ns,
                xtc_grps="System",
                tc_grps="Solute Solvent",
            )
            return md.build_script(
                job_dir=job_dir,
                gmx=gmx.path,
                acpype=acp.path,
                obabel=ob.path or "obabel",
                receptor_pdb=str(rec),
                ligand_pose=str(lig),
                ligand_charge=charge,
                resname=resname,
                force_field=self.cmb_ff.currentText(),
                water=self.cmb_water.currentText(),
                box_dist=self.sp_dist.value(),
                box_type=self.cmb_box.currentText(),
                salt_conc=self.sp_salt.value(),
                md_ns=md_ns,
                nvt_ps=nvt_ps,
                npt_ps=npt_ps,
                temp=temp,
                ntomp=self.sp_omp.value(),
                gpu=self.cb_gpu.isChecked(),
                prep_only=prep_only,
            )

        label = f"{lig.stem} · " + (t("hazırlık") if prep_only else f"{md_ns:g} ns")
        job = self.manager.create(
            "md", label, make_script,
            params={"receptor": str(rec), "ligand": str(lig), "ns": md_ns},
        )
        job.outdir = str(job.dir)
        job.save()
        job.start()
        self.job_created.emit(job.job_id)
