from ui.preferences import t
from PySide6.QtWidgets import (
    QWidget, QFormLayout, QLineEdit, QPushButton, QFileDialog,
    QHBoxLayout, QComboBox, QDoubleSpinBox, QSpinBox, QMessageBox, QLabel
)
from PySide6.QtCore import QLocale, Qt, QThread, QObject, Signal
from pathlib import Path
import os
from core.config import Config
from core.autosite import (
    AutoSiteError, AutoSiteResult, detect_binding_site, find_autosite)
from core.vina_aco import find_vina_aco, ACO_PRESETS, PRESET_HINTS
from core.engines import (
    ENGINES, engine_version, find_engine, find_quickvina_gpu,
)


class ParamPanel(QWidget):

    # Kurulum penceresini acmasi icin ana pencereye sinyal.
    open_setup = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        form = QFormLayout(self)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFormAlignment(Qt.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.setContentsMargins(4, 4, 4, 4)

        # --- Motor ---
        self.cmb_engine = QComboBox()
        for key, eng in ENGINES.items():
            self.cmb_engine.addItem(eng.name, key)
        ie = self.cmb_engine.findData(getattr(self.config, "engine", "vina_aco"))
        self.cmb_engine.setCurrentIndex(ie if ie >= 0 else 0)
        self.lbl_engine_hint = QLabel()
        self.lbl_engine_hint.setWordWrap(True)
        self.lbl_engine_hint.setObjectName("hint")
        form.addRow(t("Docking motoru:"), self.cmb_engine)
        form.addRow("", self.lbl_engine_hint)

        # --- Motorun ikilisi ---
        self.ed_bin = QLineEdit()
        btn_bin = QPushButton(t("Seç…"))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self.ed_bin)
        row.addWidget(btn_bin)
        self.lbl_bin_row = t("Motor ikilisi:")
        form.addRow(self.lbl_bin_row, row)
        self._form = form

        # --- Receptor PDBQT ---
        self.ed_receptor = QLineEdit(self.config.receptor)
        btn_rec = QPushButton(t("Seç…"))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self.ed_receptor)
        row.addWidget(btn_rec)
        form.addRow(t("Reseptör (PDBQT):"), row)

        # --- Ligand Folder ---
        self.ed_lig_dir = QLineEdit(self.config.ligand_dir)
        btn_lig = QPushButton(t("Seç…"))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self.ed_lig_dir)
        row.addWidget(btn_lig)
        form.addRow(t("Ligand Klasörü:"), row)

        # --- Grid box (Center & Size) ---
        def spinbox():
            sb = QDoubleSpinBox()
            sb.setDecimals(3)
            sb.setRange(-9999, 9999)
            c_loc = QLocale.c() if hasattr(QLocale, "c") else QLocale(QLocale.C)
            sb.setLocale(c_loc)  # nokta (.) ondalık
            return sb

        self.cx, self.cy, self.cz = spinbox(), spinbox(), spinbox()
        self.sx, self.sy, self.sz = spinbox(), spinbox(), spinbox()

        self.cx.setValue(self.config.center[0])
        self.cy.setValue(self.config.center[1])
        self.cz.setValue(self.config.center[2])
        self.sx.setValue(self.config.size[0])
        self.sy.setValue(self.config.size[1])
        self.sz.setValue(self.config.size[2])

        rowc = QHBoxLayout()
        rowc.setContentsMargins(0, 0, 0, 0)
        rowc.setSpacing(6)
        rowc.addWidget(self.cx)
        rowc.addWidget(self.cy)
        rowc.addWidget(self.cz)
        rows = QHBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        rows.addWidget(self.sx)
        rows.addWidget(self.sy)
        rows.addWidget(self.sz)
        form.addRow("Center (x,y,z):", rowc)
        form.addRow("Size (x,y,z):", rows)

        self.btn_autosite = QPushButton(t("AutoSite ile Bul"))
        self.btn_autosite.setToolTip(
            t("AutoSite ile bağlanma cebini bul ve kutuyu doldur"))
        auto_row = QHBoxLayout()
        auto_row.setContentsMargins(0, 0, 0, 0)
        auto_row.setSpacing(6)
        auto_row.addWidget(self.btn_autosite)
        auto_row.addStretch()
        form.addRow("AutoSite:", auto_row)

        # --- Arama algoritması (Vina-ACO) ---
        self.cmb_search = QComboBox()
        self.cmb_search.addItem(t("ACO — karınca kolonisi"), "aco")
        self.cmb_search.addItem(t("MC — Vina Monte Carlo (stok davranış)"), "mc")
        self.cmb_search.setCurrentIndex(0 if self.config.search == "aco" else 1)
        form.addRow(t("Arama:"), self.cmb_search)

        self.cmb_preset = QComboBox()
        for key, label in ACO_PRESETS:
            self.cmb_preset.addItem(t(label), key)
        i = self.cmb_preset.findData(self.config.aco_preset)
        self.cmb_preset.setCurrentIndex(i if i >= 0 else 1)
        self.lbl_preset_hint = QLabel(t(PRESET_HINTS.get(self.config.aco_preset, "")))
        self.lbl_preset_hint.setWordWrap(True)
        self.lbl_preset_hint.setObjectName("hint")
        preset_col = QHBoxLayout()
        preset_col.setContentsMargins(0, 0, 0, 0)
        preset_col.addWidget(self.cmb_preset, 1)
        form.addRow(t("ACO ön ayarı:"), preset_col)
        form.addRow("", self.lbl_preset_hint)

        self.cmb_variant = QComboBox()
        self.cmb_variant.addItem(t("ACO_R — çözüm arşivi (varsayılan)"), "acor")
        self.cmb_variant.addItem(t("MMAS — PLANTS benzeri, karşılaştırma için"), "mmas")
        j = self.cmb_variant.findData(self.config.aco_variant)
        self.cmb_variant.setCurrentIndex(j if j >= 0 else 0)
        form.addRow(t("ACO varyantı:"), self.cmb_variant)

        self.cmb_scoring = QComboBox()
        self.cmb_scoring.addItems(["vina", "vinardo", "ad4"])
        k = self.cmb_scoring.findText(self.config.scoring)
        self.cmb_scoring.setCurrentIndex(k if k >= 0 else 0)
        form.addRow(t("Skorlama:"), self.cmb_scoring)

        # --- QuickVina2-GPU'ya özgü ---
        self.sp_qv_thread = QSpinBox()
        self.sp_qv_thread.setRange(1000, 1000000)
        self.sp_qv_thread.setSingleStep(1000)
        self.sp_qv_thread.setValue(int(getattr(self.config, "qv_thread", 8000)))
        self.sp_qv_depth = QSpinBox()
        self.sp_qv_depth.setRange(0, 200)
        self.sp_qv_depth.setValue(int(getattr(self.config, "qv_search_depth", 0)))
        self.sp_qv_depth.setSpecialValueText(t("sezgisel"))
        row_qv = QHBoxLayout()
        row_qv.setContentsMargins(0, 0, 0, 0)
        row_qv.setSpacing(6)
        row_qv.addWidget(QLabel(t("hat") + ":"))
        row_qv.addWidget(self.sp_qv_thread)
        row_qv.addWidget(QLabel(t("derinlik") + ":"))
        row_qv.addWidget(self.sp_qv_depth)
        row_qv.addStretch()
        self.row_qv_widget = QWidget()
        self.row_qv_widget.setLayout(row_qv)
        self.lbl_qv_row = t("GPU araması:")
        form.addRow(self.lbl_qv_row, self.row_qv_widget)
        self.sp_qv_thread.setToolTip(
            t("Paralel arama hattı sayısı. Büyük kutuda GPU belleğini "
              "doldurabilir; 8000 bu makinede sorunsuz çalıştı."))

        def intbox(lo, hi, val, suffix="", special=""):
            sb = QSpinBox()
            sb.setRange(lo, hi)
            sb.setValue(val)
            if suffix:
                sb.setSuffix(suffix)
            if special:
                sb.setSpecialValueText(special)
            return sb

        ncpu = os.cpu_count() or 1
        self.sp_cpu = intbox(0, 256, int(self.config.cpu), special=t("otomatik") + f" ({ncpu})")
        self.sp_exh = intbox(0, 512, int(self.config.exhaustiveness), special=t("ön ayardan"))
        self.sp_modes = intbox(1, 99, int(self.config.num_modes))
        self.sp_seed = intbox(0, 2_000_000_000, int(self.config.seed), special=t("rastgele"))

        row_run = QHBoxLayout()
        row_run.setContentsMargins(0, 0, 0, 0)
        row_run.setSpacing(6)
        for lbl, w in (("CPU", self.sp_cpu), (t("koloni"), self.sp_exh),
                       (t("poz"), self.sp_modes), (t("tohum"), self.sp_seed)):
            row_run.addWidget(QLabel(lbl + ":"))
            row_run.addWidget(w)
        row_run.addStretch()
        form.addRow(t("Koşu:"), row_run)

        self.sp_exh.setToolTip(
            t("ACO'da bu bağımsız koloni sayısıdır (Vina MC'deki anlamı "
              "değil); 0 bırakılırsa vina_aco kendi varsayılanını kullanır.")
        )

        self.cmb_search.currentIndexChanged.connect(self._sync_search_mode)
        self.cmb_preset.currentIndexChanged.connect(self._sync_preset_hint)
        self.cmb_engine.currentIndexChanged.connect(self._sync_engine)
        self._sync_search_mode()

        # --- Connections ---
        btn_bin.clicked.connect(self.pick_bin)
        btn_rec.clicked.connect(self.pick_rec)
        btn_lig.clicked.connect(self.pick_lig_dir)
        self.btn_autosite.clicked.connect(self.on_autosite_clicked)

        self._engine_key = None
        self._engine_bins: dict[str, str] = {}
        self._sync_engine()
        self._autosite_default_text = self.btn_autosite.text()
        self._autosite_thread: QThread | None = None
        self._autosite_worker: _AutoSiteWorker | None = None

    # ---------- Dosya Seçiciler ----------
    def pick_bin(self):
        eng = ENGINES.get(self.cmb_engine.currentData() or "vina_aco")
        path, _ = QFileDialog.getOpenFileName(
            self, t("{} ikilisi").format(eng.name if eng else "Docking"),
            "", "Executables (*)")
        if path:
            self.ed_bin.setText(path)

    def pick_rec(self):
        path, _ = QFileDialog.getOpenFileName(
            self, t("PDBQT Reseptör"), "", "PDBQT Files (*.pdbqt)")
        if path:
            self.ed_receptor.setText(path)

    def pick_lig_dir(self):
        path = QFileDialog.getExistingDirectory(self, t("Ligand Klasörü"))
        if path:
            self.ed_lig_dir.setText(path)

    # ---------- Doğrulama ----------
    def validate_all(self):
        bin_path = Path(self.ed_bin.text()).expanduser()
        rec = Path(self.ed_receptor.text()).expanduser()
        lig = Path(self.ed_lig_dir.text()).expanduser()

        key = self.cmb_engine.currentData() or "vina_aco"
        eng = ENGINES.get(key)
        if not bin_path.exists():
            return False, t("{} ikilisi bulunamadı.").format(
                eng.name if eng else key)
        if not rec.exists():
            return False, t("Reseptör PDBQT bulunamadı.")
        if not lig.exists():
            return False, t("Ligand klasörü bulunamadı.")

        if key == "quickvina_gpu":
            # Cekirdek .bin dosyalari olmadan ilk kosu dakikalarca
            # cekirdek derler ya da -- yol verilmezse -- segfault atar.
            kdir = Path(bin_path).resolve().parent
            missing = [k for k in ("Kernel1_Opt.bin", "Kernel2_Opt.bin")
                       if not (kdir / k).is_file()]
            if missing:
                return False, t(
                    "QuickVina2-GPU'nun OpenCL çekirdekleri eksik ({}). "
                    "İkilinin yanında olmaları gerekiyor; kurulum işini "
                    "yeniden çalıştırın.").format(", ".join(missing))

        # Kaydet
        self.config.engine = key
        if key == "quickvina_gpu":
            self.config.qv_gpu_bin = str(bin_path)
        else:
            self.config.vina_bin = str(bin_path)
        self.config.qv_thread = self.sp_qv_thread.value()
        self.config.qv_search_depth = self.sp_qv_depth.value()
        self.config.receptor = str(rec)
        self.config.ligand_dir = str(lig)
        self.config.center = [self.cx.value(), self.cy.value(), self.cz.value()]
        self.config.size = [self.sx.value(), self.sy.value(), self.sz.value()]
        self.config.search = self.cmb_search.currentData()
        self.config.aco_preset = self.cmb_preset.currentData()
        self.config.aco_variant = self.cmb_variant.currentData()
        self.config.scoring = self.cmb_scoring.currentText()
        self.config.cpu = self.sp_cpu.value()
        self.config.exhaustiveness = self.sp_exh.value()
        self.config.num_modes = self.sp_modes.value()
        self.config.seed = self.sp_seed.value()
        self.config.save()

        return True, t("Tüm yollar ve parametreler geçerli görünüyor.")

    # ---------- Parametre Toplama ----------
    def collect(self):
        ok, _ = self.validate_all()
        if not ok:
            return None
        key = self.config.engine
        return {
            "engine": key,
            "vina_bin": (self.config.qv_gpu_bin if key == "quickvina_gpu"
                         else self.config.vina_bin),
            "qv_thread": self.config.qv_thread,
            "qv_search_depth": self.config.qv_search_depth,
            "receptor": self.config.receptor,
            "ligand_dir": self.config.ligand_dir,
            "center": self.config.center,
            "size": self.config.size,
            "search": self.config.search,
            "aco_preset": self.config.aco_preset,
            "aco_variant": self.config.aco_variant,
            "scoring": self.config.scoring,
            "cpu": self.config.cpu,
            "exhaustiveness": self.config.exhaustiveness,
            "num_modes": self.config.num_modes,
            "seed": self.config.seed,
        }

    # ---------- Arama modu ----------
    def _sync_search_mode(self):
        """MC seçiliyse ACO'ya özgü alanlar anlamsız: kapat."""
        aco = self.cmb_search.currentData() == "aco"
        for w in (self.cmb_preset, self.cmb_variant, self.lbl_preset_hint):
            w.setEnabled(aco)
        self.sp_exh.setToolTip(
            t("ACO'da bağımsız koloni sayısı; 0 -> ön ayardan.")
            if aco else
            t("Vina MC'de arama yoğunluğu (stok varsayılan 8).")
        )

    def _sync_engine(self):
        """
        Motor degisince: ikili yolunu o motorunkiyle degistir, ilgisiz
        alanlari kapat.

        Yolu motora gore AYRI tutmak sart. Tek bir alanda saklayip
        motoru degistirmek, bir motorun ikilisini otekine vermek
        demek olur; QuickVina'ya vina_aco yolunu verince
        "bulunamadi" bile demiyor, baska bir hatayla dusuyor.
        """
        key = self.cmb_engine.currentData() or "vina_aco"
        eng = ENGINES.get(key)
        # Gorunur yoldaki degisikligi once eski motora yaz.
        prev = getattr(self, "_engine_key", None)
        if prev and prev != key:
            self._engine_bins[prev] = self.ed_bin.text().strip()
        self._engine_key = key

        found = self._engine_bins.get(key) or find_engine(key, self.config)
        self.ed_bin.setText(found)
        self.ed_bin.setPlaceholderText(
            "…/Vina-GPU-2.1/QuickVina2-GPU-2.1/QuickVina2-GPU-2-1"
            if key == "quickvina_gpu" else "…/Vina-ACO/bin/vina_aco")

        ver = engine_version(key, found) if found else ""
        hint = t(eng.what) if eng else ""
        if ver:
            hint += f"  ·  {ver}"
        elif not found:
            hint += "  ·  " + t("ikili bulunamadı (Araçlar → Kurulum ve ortam)")
        self.lbl_engine_hint.setText(hint)

        gpu = key == "quickvina_gpu"
        # ACO/MC arama secenekleri yalnizca Vina-ACO'da var.
        for w in (self.cmb_search, self.cmb_preset, self.cmb_variant,
                  self.lbl_preset_hint, self.sp_cpu, self.sp_exh):
            w.setEnabled(not gpu)
        # QuickVina yalnizca Vina skorlamasini biliyor.
        self.cmb_scoring.setEnabled(not gpu)
        if gpu:
            k = self.cmb_scoring.findText("vina")
            if k >= 0:
                self.cmb_scoring.setCurrentIndex(k)
        self.row_qv_widget.setEnabled(gpu)
        self._form.labelForField(self.row_qv_widget).setEnabled(gpu)
        if not gpu:
            self._sync_search_mode()

    def _sync_preset_hint(self):
        self.lbl_preset_hint.setText(
            t(PRESET_HINTS.get(self.cmb_preset.currentData(), "")))

    # ---------- AutoSite ----------
    def on_autosite_clicked(self):
        if self._autosite_thread is not None:
            return

        receptor = Path(self.ed_receptor.text()).expanduser()
        if not receptor.exists():
            QMessageBox.warning(self, "AutoSite",
                                t("Önce geçerli bir reseptör PDBQT dosyası seçin."))
            return

        self._set_autosite_busy(True)

        worker = _AutoSiteWorker(str(receptor), self.config.autosite_bin)
        thread = QThread(self)
        self._autosite_worker = worker
        self._autosite_thread = thread

        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_autosite_finished)
        worker.failed.connect(self._on_autosite_failed)
        worker.finished.connect(self._cleanup_autosite)
        worker.failed.connect(self._cleanup_autosite)
        thread.start()

    def _set_autosite_busy(self, busy: bool):
        if busy:
            self.btn_autosite.setEnabled(False)
            self.btn_autosite.setText(t("AutoSite çalışıyor..."))
        else:
            self.btn_autosite.setEnabled(True)
            self.btn_autosite.setText(self._autosite_default_text)

    def _cleanup_autosite(self, *_):
        if self._autosite_thread:
            self._autosite_thread.quit()
            self._autosite_thread.wait(2000)
            self._autosite_thread = None
        self._autosite_worker = None
        self._set_autosite_busy(False)

    def _on_autosite_finished(self, payload):
        result = payload if isinstance(payload, AutoSiteResult) else None
        if result is None:
            return

        self.cx.setValue(result.center[0])
        self.cy.setValue(result.center[1])
        self.cz.setValue(result.center[2])
        self.sx.setValue(result.size[0])
        self.sy.setValue(result.size[1])
        self.sz.setValue(result.size[2])

        self.config.center = [float(result.center[0]), float(result.center[1]), float(result.center[2])]
        self.config.size = [float(result.size[0]), float(result.size[1]), float(result.size[2])]

        if result.stdout:
            print("AutoSite stdout:\n" + result.stdout)
        if result.stderr:
            print("AutoSite stderr:\n" + result.stderr)

        lines = [
            f"Merkez: x={result.center[0]:.3f}, y={result.center[1]:.3f}, z={result.center[2]:.3f}",
            f"Boyut: sx={result.size[0]:.3f}, sy={result.size[1]:.3f}, sz={result.size[2]:.3f}",
        ]

        extra = []
        if result.score is not None:
            extra.append(t("Skor") + f": {result.score:.3f}")
        if result.points is not None:
            extra.append(t("Nokta sayısı") + f": {int(result.points)}")
        if result.radius_gyration is not None:
            extra.append(f"Rg: {result.radius_gyration:.2f}")
        if extra:
            lines.append(", ".join(extra))
        lines.append(t("Değerler alana işlendi. Kaydetmek için 'Yolu Doğrula' "
                       "butonunu kullanabilirsiniz."))

        QMessageBox.information(self, "AutoSite", "\n".join(lines))

    def _on_autosite_failed(self, payload):
        message = t("AutoSite çalıştırılırken hata oluştu.")
        details = ""

        if isinstance(payload, AutoSiteError):
            message = str(payload)
            detail_parts = []
            if payload.stderr and payload.stderr.strip():
                detail_parts.append(payload.stderr.strip())
            if payload.stdout and payload.stdout.strip():
                detail_parts.append(payload.stdout.strip())
            if detail_parts:
                details = "\n\n".join(detail_parts)
        elif isinstance(payload, Exception):
            message = str(payload)
        elif payload:
            message = str(payload)

        box = QMessageBox(self)
        box.setWindowTitle("AutoSite")
        box.setIcon(QMessageBox.Critical)
        box.setText(message)
        if details:
            box.setDetailedText(details)

        # AutoSite kurulu degilse hata bir cikmaz olmasin: buradan ya
        # kurulum penceresi acilsin ya da var olan bir kurulumun yolu
        # gosterilsin. Eskiden yalnizca "PATH'i kontrol edin" yaziyordu
        # ve arayuzde yol girilecek bir yer de yoktu.
        missing = not find_autosite(self.config.autosite_bin)
        if missing:
            btn_setup = box.addButton(t("Kurulum penceresi…"),
                                      QMessageBox.ActionRole)
            btn_pick = box.addButton(t("Yolu göster…"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is btn_setup:
                self.open_setup.emit()
            elif box.clickedButton() is btn_pick:
                self.pick_autosite()
            return
        box.exec()

    def pick_autosite(self):
        """ADFRsuite'in autosite ikilisini elle goster ve kaydet."""
        path, _ = QFileDialog.getOpenFileName(
            self, t("AutoSite ikilisi (ADFRsuite/bin/autosite)"), "",
            "Executables (*)")
        if not path:
            return
        self.config.autosite_bin = path
        self.config.save()
        QMessageBox.information(
            self, "AutoSite",
            t("AutoSite yolu kaydedildi:") + f"\n{path}")


class _AutoSiteWorker(QObject):
    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, receptor_path: str, autosite_bin: str = ""):
        super().__init__()
        self._receptor_path = receptor_path
        self._autosite_bin = autosite_bin

    def run(self):
        try:
            result = detect_binding_site(self._receptor_path,
                                         autosite_bin=self._autosite_bin or None)
        except Exception as exc:
            self.failed.emit(exc)
        else:
            self.finished.emit(result)
