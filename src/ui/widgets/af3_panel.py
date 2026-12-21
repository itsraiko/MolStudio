"""
AlphaFold3 sekmesi.

Üç işi var:
  1. Sekanstan reseptör üretmek ve docking'e beslemek.
  2. Protein-ligand kompleksini doğrudan tahmin etmek (docking'e alternatif).
  3. Çıkan yapıların güven skorlarını okunur bir tabloda göstermek.

Varsayılan MSA kaynağı ColabFold: bu makinedeki AF3 kurulumunda
`public_databases` boş, dolayısıyla AF3'un kendi veri hattı sessizce
tek-sekans moduna düşüyor ve sonuç kullanılamaz hale geliyor.
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import af3
from core.config import Config
from core.jobs import JobManager
from core.setup_jobs import (
    AF3_WEIGHTS_FORM, build_af3_check_script, build_af3_install_script,
)
from ui.widgets.setup_mixin import SetupJobMixin
from core.tools import find_af3


class AF3Panel(SetupJobMixin, QWidget):
    job_created = Signal(str)
    receptor_ready = Signal(str)      # docking sekmesine PDB yolu gönder

    def __init__(self, config: Config, manager: JobManager):
        super().__init__()
        self.config = config
        self.manager = manager
        self._last_results: list[dict] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # ---------------- girdi ----------------
        gb_in = QGroupBox("Girdi")
        form = QFormLayout(gb_in)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.ed_af3 = QLineEdit(self.config.af3_dir or find_af3().path)
        self.ed_af3.setPlaceholderText("run_af3.sh içeren dizin")
        btn_af3 = QPushButton("Seç…")
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.ed_af3); row.addWidget(btn_af3)
        form.addRow("AF3 dizini:", row)

        self.ed_name = QLineEdit("job1")
        form.addRow("İş adı:", self.ed_name)

        self.ed_seq = QPlainTextEdit()
        self.ed_seq.setPlaceholderText(
            "Protein sekansı (tek harf) ya da FASTA yapıştırın…"
        )
        self.ed_seq.setMinimumHeight(90)
        btn_fasta = QPushButton("FASTA'dan yükle…")
        self.lbl_seqlen = QLabel("0 kalıntı")
        seq_bar = QHBoxLayout(); seq_bar.setContentsMargins(0, 0, 0, 0)
        seq_bar.addWidget(btn_fasta); seq_bar.addWidget(self.lbl_seqlen); seq_bar.addStretch()
        form.addRow("Sekans:", self.ed_seq)
        form.addRow("", seq_bar)

        self.ed_smiles = QLineEdit()
        self.ed_smiles.setPlaceholderText("boş bırakılırsa yalnızca protein katlanır")
        form.addRow("Ligand SMILES:", self.ed_smiles)

        self.lbl_stereo = QLabel(
            "Uyarı: AF3 SMILES'taki stereo etiketlerini yok sayar. Kiral bir merkez "
            "varsa (örn. dihidropirazol C5) elini rastgele seçer ve merkezi "
            "düzleştirebilir; pLDDT/ipTM bundan etkilenmez, yani normal kontroller "
            "sorunu göstermez. Çıkan yapının stereokimyasını ayrıca denetleyin."
        )
        self.lbl_stereo.setWordWrap(True)
        self.lbl_stereo.setObjectName("warn")
        form.addRow("", self.lbl_stereo)

        self.ed_ions = QLineEdit()
        self.ed_ions.setPlaceholderText("ZN, MG …  (virgülle ayırın)")
        self.ed_ions.setToolTip(
            "CCD kodları. Katalitik bir metal varsa mutlaka ekleyin: "
            "metalsiz katlanan bir aktif bölge gerçeğe uymaz."
        )
        form.addRow("İyonlar (CCD):", self.ed_ions)
        root.addWidget(gb_in)

        # ---------------- kosu ----------------
        gb_run = QGroupBox("Koşu")
        f2 = QFormLayout(gb_run)

        self.cmb_msa = QComboBox()
        self.cmb_msa.addItem("ColabFold MMseqs2 (önerilen)", "colabfold")
        self.cmb_msa.addItem("Dosyadan a3m", "file")
        self.cmb_msa.addItem("AF3'ün kendi veri hattı", "af3_pipeline")
        self.cmb_msa.addItem("MSA yok (tek sekans)", "none")
        f2.addRow("MSA kaynağı:", self.cmb_msa)

        self.ed_msa = QLineEdit()
        self.ed_msa.setEnabled(False)
        btn_msa = QPushButton("Seç…")
        row_msa = QHBoxLayout(); row_msa.setContentsMargins(0, 0, 0, 0)
        row_msa.addWidget(self.ed_msa); row_msa.addWidget(btn_msa)
        f2.addRow("a3m dosyası:", row_msa)

        self.lbl_msa_warn = QLabel("")
        self.lbl_msa_warn.setWordWrap(True)
        f2.addRow("", self.lbl_msa_warn)

        self.sp_tpl = QSpinBox(); self.sp_tpl.setRange(0, 10); self.sp_tpl.setValue(4)
        self.sp_tpl.setToolTip(
            "PDB'den yapısal şablon. AF3 en fazla 4 tanesini kullanır "
            "(pipeline.py'de sabit); daha fazlasını istemek sessizce ilk 4'ünü kullanır."
        )
        self.sp_seeds = QSpinBox(); self.sp_seeds.setRange(1, 200); self.sp_seeds.setValue(5)
        self.sp_batch = QSpinBox(); self.sp_batch.setRange(1, 50); self.sp_batch.setValue(5)
        self.sp_batch.setToolTip(
            "AF3 bir koşudaki bütün tohumları bellekte tutup sona kadar hiçbir şey "
            "yazmıyor: 50 tohumluk koşu 49'uncuda ölürse elde hiçbir şey kalmaz. "
            "Partiler diske inerek ilerler ve iş yeniden başlatılırsa kaldığı yerden devam eder."
        )
        row_seeds = QHBoxLayout(); row_seeds.setContentsMargins(0, 0, 0, 0)
        row_seeds.addWidget(QLabel("şablon:")); row_seeds.addWidget(self.sp_tpl)
        row_seeds.addWidget(QLabel("tohum:")); row_seeds.addWidget(self.sp_seeds)
        row_seeds.addWidget(QLabel("parti:")); row_seeds.addWidget(self.sp_batch)
        row_seeds.addStretch()
        f2.addRow("Ayarlar:", row_seeds)

        self.lbl_estimate = QLabel("")
        self.lbl_estimate.setObjectName("hint")
        f2.addRow("", self.lbl_estimate)

        self.btn_install = QPushButton("AF3 kur")
        self.btn_verify = QPushButton("Kurulumu denetle")
        self.btn_env = QPushButton("Ortamı denetle")
        self.btn_run = QPushButton("AlphaFold3 başlat")
        self.btn_run.setObjectName("primary")
        bar = QHBoxLayout(); bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.btn_install); bar.addWidget(self.btn_verify)
        bar.addWidget(self.btn_env)
        bar.addStretch(); bar.addWidget(self.btn_run)
        f2.addRow("", bar)
        root.addWidget(gb_run)

        # ---------------- sonuclar ----------------
        gb_res = QGroupBox("Yapılar")
        v = QVBoxLayout(gb_res)
        res_bar = QHBoxLayout(); res_bar.setContentsMargins(0, 0, 0, 0)
        self.btn_load = QPushButton("Sonuç dizini yükle…")
        self.btn_use = QPushButton("Seçili yapıyı reseptör olarak kullan")
        self.btn_use.setEnabled(False)
        res_bar.addWidget(self.btn_load); res_bar.addWidget(self.btn_use); res_bar.addStretch()
        v.addLayout(res_bar)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Tohum", "Örnek", "ranking", "pTM", "ipTM", "ligand ipTM", "çakışma"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v.addWidget(self.table)
        root.addWidget(gb_res, 1)

        # ---------------- bağlantılar ----------------
        btn_af3.clicked.connect(self._pick_af3)
        btn_fasta.clicked.connect(self._pick_fasta)
        btn_msa.clicked.connect(self._pick_msa)
        self.cmb_msa.currentIndexChanged.connect(self._sync_msa)
        self.ed_seq.textChanged.connect(self._sync_seq)
        self.sp_seeds.valueChanged.connect(self._sync_estimate)
        self.btn_env.clicked.connect(self._check_env)
        self.btn_run.clicked.connect(self._start)
        self.btn_install.clicked.connect(self._install_af3)
        self.btn_verify.clicked.connect(self._verify_af3)
        self.btn_load.clicked.connect(self._load_results)
        self.table.itemSelectionChanged.connect(
            lambda: self.btn_use.setEnabled(bool(self.table.selectedItems()))
        )
        self.btn_use.clicked.connect(self.use_as_receptor)
        self._sync_msa()
        self._sync_seq()

    # ---------------- yardımcılar ----------------
    def _sequence(self) -> str:
        raw = self.ed_seq.toPlainText()
        lines = [l for l in raw.splitlines() if not l.startswith(">")]
        return af3.clean_sequence("".join(lines))

    def _sync_seq(self):
        n = len(self._sequence())
        self.lbl_seqlen.setText(f"{n} kalıntı")
        self._sync_estimate()

    def _sync_estimate(self):
        n = len(self._sequence())
        seeds = self.sp_seeds.value()
        if not n:
            self.lbl_estimate.setText("")
            return
        # ~83 s/tohum, ~260 kalıntılık bir hedefte ölçüldü; süre kabaca
        # kalıntı sayısıyla ölçekleniyor. Kesin değil, mertebe için.
        per = 83.0 * max(1.0, n / 260.0)
        total = per * seeds
        self.lbl_estimate.setText(
            f"kaba tahmin: tohum başına ~{per:.0f} sn, toplam ~{total/60:.0f} dk "
            f"({seeds} tohum)"
        )

    def _sync_msa(self):
        mode = self.cmb_msa.currentData()
        self.ed_msa.setEnabled(mode == "file")
        warn = ""
        if mode == "af3_pipeline":
            d = Path(self.ed_af3.text().strip() or ".") / "public_databases"
            empty = (not d.is_dir()) or not any(d.iterdir()) if d.is_dir() else True
            if empty:
                warn = ("public_databases boş görünüyor: AF3 kendi hattını koşarsa "
                        "tek-sekans moduna düşer ve sonuç kullanılamaz. İş başlatılmaz.")
        elif mode == "none":
            warn = ("Tek-sekans modu: aynı girdide pTM 0.46 / ligand ipTM 0.06 "
                    "gözlendi. Yalnızca hızlı bir sağlama için anlamlı.")
        self.lbl_msa_warn.setText(warn)
        self.lbl_msa_warn.setObjectName("error" if warn else "")

    def _pick_af3(self):
        d = QFileDialog.getExistingDirectory(self, "AF3 dizini")
        if d:
            self.ed_af3.setText(d)
            self._sync_msa()

    def _pick_fasta(self):
        p, _ = QFileDialog.getOpenFileName(self, "FASTA", "", "FASTA (*.fasta *.fa *.faa *.txt)")
        if p:
            try:
                self.ed_seq.setPlainText(af3.read_fasta(p))
            except Exception as e:
                QMessageBox.warning(self, "FASTA", f"Okunamadı: {e}")

    def _pick_msa(self):
        p, _ = QFileDialog.getOpenFileName(self, "a3m", "", "MSA (*.a3m *.fasta)")
        if p:
            self.ed_msa.setText(p)

    # ------------------------------------------------- kurulum / denetim ----

    def _af3_dir(self) -> Path:
        return Path(self.ed_af3.text().strip() or
                    (Path.home() / "alphafold3")).expanduser()

    def _verify_af3(self):
        """Var olan kurulumu denetleyen bir iş kur."""
        d = self._af3_dir()
        if not d.is_dir():
            QMessageBox.warning(
                self, "AlphaFold3",
                f"Dizin yok:\n{d}\n\nÖnce 'AF3 dizini' alanını doldurun "
                "ya da 'AF3 kur' ile kurun."
            )
            return
        self._launch_setup_job(
            kind="setup", label=f"AF3 denetim ({d.name})",
            script=build_af3_check_script(d),
            question=(
                f"{d} denetlenecek.\n\n"
                "Bakılacaklar: run_af3.sh içindeki sabit yol, venv, "
                "'import alphafold3', jax'in gördüğü cihazlar, model "
                "ağırlıkları ve veri tabanı dizini.\n\n"
                "Hiçbir şey değiştirilmez. Devam edilsin mi?"
            ),
            title="AF3 kurulum denetimi",
        )

    def _install_af3(self):
        """
        AF3'ün kod tarafını kuran iş.

        Ağırlıklar bu işin dışında: Google parametreleri bir başvuru
        formuyla ve ayrı bir kullanım şartıyla veriyor, indirilebilir bir
        bağlantısı yok. Bunu baştan söylüyoruz; yoksa iş 'bitti' deyip
        kullanıcı ilk koşuda model bulunamadı hatasına çarpar.
        """
        d = self._af3_dir()
        q = (
            f"AlphaFold3 kodu şuraya kurulacak:\n{d}\n\n"
            "Yapılacaklar: depo klonlanır, python 3.11+ ile venv kurulur, "
            "jax[cuda12] ve alphafold3 derlenir, run_af3.sh yazılır.\n"
            "İndirme birkaç GB, derleme uzun sürebilir.\n\n"
            "YAPILMAYACAK — model ağırlıkları. AF3 parametreleri "
            "indirilemiyor; Google bir başvuru formuyla, ayrı bir kullanım "
            "şartıyla veriyor:\n"
            f"{AF3_WEIGHTS_FORM}\n"
            "Gelen af3.bin.zst dosyasını models/ içine elle koymanız "
            "gerekecek.\n\n"
            "Devam edilsin mi?"
        )
        if d.exists() and any(d.iterdir()):
            q = (f"UYARI: {d} boş değil; mevcut kurulum güncellenecek.\n\n") + q
        if self._launch_setup_job(
            kind="setup", label="AF3 kurulumu (kod)",
            script=build_af3_install_script(d),
            question=q, title="AlphaFold3 kurulumu",
        ):
            self.ed_af3.setText(str(d))
            QMessageBox.information(
                self, "AlphaFold3",
                "Kurulum İşler sekmesinde başladı.\n\n"
                "Bitince 'Kurulumu denetle' ile ağırlıkların yerinde olup "
                "olmadığına bakabilirsiniz."
            )

    def _check_env(self):
        info = find_af3(self.ed_af3.text().strip())
        if info.ok:
            QMessageBox.information(
                self, "AF3", f"Bulundu: {info.path}\n{info.detail}"
            )
        else:
            QMessageBox.warning(self, "AF3", info.detail or "AF3 bulunamadı.")

    # ---------------- iş başlat ----------------
    def _start(self):
        af3_dir = self.ed_af3.text().strip()
        info = find_af3(af3_dir)
        if not info.ok:
            QMessageBox.warning(self, "AF3", info.detail or "AF3 dizini geçersiz.")
            return
        af3_dir = info.path

        seq = self._sequence()
        if len(seq) < 10:
            QMessageBox.warning(self, "Sekans", "Geçerli bir protein sekansı girin.")
            return

        name = "".join(c if c.isalnum() or c in "-_" else "_"
                       for c in self.ed_name.text().strip()) or "job1"
        mode = self.cmb_msa.currentData()

        if mode == "af3_pipeline":
            d = Path(af3_dir) / "public_databases"
            if (not d.is_dir()) or not any(d.iterdir()):
                QMessageBox.critical(
                    self, "AF3",
                    "public_databases boş: AF3'ün kendi veri hattı burada "
                    "tek-sekans moduna düşer. ColabFold MSA'sını kullanın."
                )
                return
        if mode == "file" and not Path(self.ed_msa.text().strip() or ".").is_file():
            QMessageBox.warning(self, "MSA", "a3m dosyası seçilmedi.")
            return

        ions = [i.strip().upper() for i in self.ed_ions.text().split(",") if i.strip()]
        smiles = self.ed_smiles.text().strip()
        n_tpl = self.sp_tpl.value()
        seeds = self.sp_seeds.value()
        batch = min(self.sp_batch.value(), seeds)

        # --- işi kur ---
        def make_script(job_dir: Path) -> str:
            return af3.build_script(
                af3_dir=af3_dir,
                job_dir=job_dir,
                name=name,
                sequence=seq,
                smiles=smiles,
                ccd_ions=ions,
                msa_mode=mode,
                msa_file=self.ed_msa.text().strip(),
                n_templates=n_tpl,
                seeds_total=seeds,
                batch=batch,
            )

        job = self.manager.create(
            "af3", f"{name} ({seeds} tohum)", make_script,
            params={"name": name, "af3_dir": af3_dir, "seeds": seeds},
        )

        # Girdi JSON şablonları (şablon yolları koşu anında doldurulur)
        inputs = []
        for s in range(1, seeds + 1, batch):
            obj = af3.build_input_json(
                name, seq, seed=s, smiles=smiles, ccd_ions=ions,
                msa_path=str(job.dir / "query.a3m") if mode in ("colabfold", "file") else "",
                templates=[],
                run_data_pipeline=(mode == "af3_pipeline"),
            )
            inputs.append((f"input_s{s}.json", obj))
        af3.write_input_builder(job.dir, inputs)

        # Elle verilen a3m'i şimdi temizle: NUL byte ve standart dışı harfler
        # AF3'u ağırlıklar yüklendikten sonra durduruyor.
        if mode == "file":
            try:
                n = af3.sanitise_a3m(Path(self.ed_msa.text().strip()), job.dir / "query.a3m")
                print(f"a3m temizlendi: {n} dizi")
            except Exception as e:
                QMessageBox.warning(self, "MSA", f"a3m temizlenemedi: {e}")
                return

        # Şablon aranacaksa hits.json'u şimdi yaz (ağ işi, koşudan önce bitsin)
        if n_tpl > 0 and mode != "af3_pipeline":
            try:
                hits = af3.rcsb_sequence_hits(seq, n=max(n_tpl * 2, 10))
                (job.dir / "hits.json").write_text(json.dumps(hits, indent=1))
            except Exception as e:
                (job.dir / "hits.json").write_text("[]")
                QMessageBox.information(
                    self, "Şablonlar",
                    f"PDB araması yapılamadı ({e}).\nİş şablonsuz devam edecek."
                )

        job.outdir = str(job.dir / "results")
        job.save()
        job.start()
        self.job_created.emit(job.job_id)

    # ---------------- sonuçlar ----------------
    def _load_results(self):
        d = QFileDialog.getExistingDirectory(self, "AF3 sonuç dizini")
        if d:
            self.show_results(d)

    def show_results(self, results_dir: str):
        rows = af3.parse_results(results_dir)
        self._last_results = rows
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            def fmt(v):
                return "—" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
            cells = [
                fmt(row["seed"]), fmt(row["sample"]), fmt(row["ranking_score"]),
                fmt(row["ptm"]), fmt(row["iptm"]), fmt(row["ligand_iptm"]),
                "evet" if row["has_clash"] else "hayır",
            ]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, row["path"])
                self.table.setItem(r, c, item)
        if not rows:
            QMessageBox.information(self, "Sonuç", "Bu dizinde AF3 yapısı bulunamadı.")

    def selected_structure(self) -> str:
        items = self.table.selectedItems()
        return items[0].data(Qt.UserRole) if items else ""

    def use_as_receptor(self):
        p = self.selected_structure()
        if p:
            self.receptor_ready.emit(p)
