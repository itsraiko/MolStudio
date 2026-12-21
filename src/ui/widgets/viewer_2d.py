from ui.preferences import t
from pathlib import Path
import tempfile
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QPushButton,
    QFileDialog,
    QMessageBox,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

try:
    from pandamap.core import HybridProtLigMapper, parse_pdbqt
except ImportError:  # PandaMap henüz kurulmamış olabilir
    HybridProtLigMapper = None
    parse_pdbqt = None

class Viewer2D(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self._pixmap = None

        self.btn_save = QPushButton(t("2D Görüntüyü Kaydet"))
        self.btn_save.clicked.connect(self.save_screenshot)
        layout.addWidget(self.btn_save)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignCenter)

        self.label = QLabel(t("Ligand 2D Görünümü"))
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

        self.scroll.setWidget(self.label)
        layout.addWidget(self.scroll)

    def show_interaction_map(self, receptor_path: str, ligand_path: str):
        if HybridProtLigMapper is None or parse_pdbqt is None:
            self._set_status(t("PandaMap paketi yüklenmemiş. Lütfen `pip install "
                              "pandamap` komutunu çalıştırın."))
            return

        rec_path = Path(receptor_path) if receptor_path else None
        lig_path = Path(ligand_path) if ligand_path else None

        if not rec_path or not rec_path.exists():
            self._set_status(t("Reseptör dosyası bulunamadı."))
            return
        if not lig_path or not lig_path.exists():
            self._set_status(t("Ligand dosyası bulunamadı."))
            return

        self._set_status(t("PandaMap 2D etkileşim haritası oluşturuluyor…"))

        try:
            with tempfile.TemporaryDirectory(prefix="pandamap_viewer_") as tmpdir:
                tmpdir_path = Path(tmpdir)
                rec_file = self._prepare_structure_file(rec_path, tmpdir_path, "receptor", is_ligand=False)
                lig_file = self._prepare_structure_file(lig_path, tmpdir_path, "ligand", is_ligand=True)
                if rec_file is None or lig_file is None:
                    self._set_status(t("Dosyalar PandaMap için hazırlanamadı."))
                    return

                combined = tmpdir_path / "complex.pdb"
                self._merge_structures(rec_file, lig_file, combined)

                mapper = HybridProtLigMapper(str(combined))
                output_image = tmpdir_path / "pandamap.png"
                mapper.run_analysis(
                    output_file=str(output_image),
                    use_dssp=False,
                    generate_report=False,
                )

                pixmap = QPixmap(str(output_image))
                if pixmap.isNull():
                    raise ValueError(t("PandaMap çıktısı yüklenemedi."))
                self._display_pixmap(pixmap)
        except Exception as exc:
            self._set_status(t("PandaMap hatası") + f": {exc}")

    def _prepare_structure_file(self, source: Path, tmpdir: Path, prefix: str, *, is_ligand: bool) -> Path | None:
        try:
            suffix = source.suffix.lower()
            if suffix == ".pdbqt":
                converted_path = Path(parse_pdbqt(str(source)))
                text = converted_path.read_text()
                try:
                    converted_path.unlink()
                except OSError:
                    pass
                target_suffix = ".pdb"
            else:
                text = source.read_text()
                target_suffix = suffix if suffix else ".pdb"

            text = self._strip_models(text)
            if is_ligand:
                text = self._normalize_ligand_block(text)

            dest = tmpdir / f"{prefix}{target_suffix}"
            dest.write_text(text)
            return dest
        except Exception:
            return None

    def _strip_models(self, text: str) -> str:
        lines = []
        for line in text.splitlines():
            if line.startswith("MODEL") or line.startswith("ENDMDL"):
                continue
            lines.append(line)
        return "\n".join(lines)

    def _normalize_ligand_block(self, text: str) -> str:
        normalized = []
        for line in text.splitlines():
            if line.startswith(("ATOM  ", "HETATM")):
                normalized.append(self._format_as_hetatm(line))
            else:
                normalized.append(line)
        return "\n".join(normalized)

    def _format_as_hetatm(self, line: str) -> str:
        # Ensure line has room for residue name replacement
        padded = line.ljust(80)
        chars = list(padded)
        chars[0:6] = list("HETATM")
        res_name = list("LIG")
        for idx, ch in enumerate(res_name):
            chars[17 + idx] = ch
        return "".join(chars).rstrip()

    def _merge_structures(self, receptor_file: Path, ligand_file: Path, dest: Path) -> None:
        def _clean_text(path: Path) -> str:
            text = path.read_text()
            lines = text.splitlines()
            while lines and lines[-1].strip() in {"END", "ENDMDL"}:
                lines.pop()
            return "\n".join(lines)

        rec_txt = _clean_text(receptor_file)
        lig_txt = _clean_text(ligand_file)
        dest.write_text(f"{rec_txt}\n{lig_txt}\nEND\n")

    def _display_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self.label.setWordWrap(False)
        self.label.setText("")
        self._update_scaled_pixmap()

    def _set_status(self, message: str) -> None:
        self._pixmap = None
        self.label.setWordWrap(True)
        self.label.setPixmap(QPixmap())
        self.label.setText(message)

    def _update_scaled_pixmap(self) -> None:
        if self._pixmap is None:
            return
        viewport = self.scroll.viewport().size()
        if viewport.width() <= 0 or viewport.height() <= 0:
            return
        scaled = self._pixmap.scaled(
            viewport,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        self.label.setPixmap(scaled)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scaled_pixmap()

    def save_screenshot(self):
        if self._pixmap is None or self._pixmap.isNull():
            QMessageBox.warning(self, t("Kaydetme Hatası"),
                                t("Kaydedilecek 2D görüntü yok."))
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            t("2D Görüntüyü Kaydet"),
            "complex_2d.png",
            t("PNG Dosyaları (*.png);;JPEG Dosyaları (*.jpg *.jpeg);;Tüm Dosyalar (*)"),
        )
        if not filename:
            return
        if self._pixmap.save(filename):
            QMessageBox.information(self, t("Kaydedildi"), t("2D görüntü kaydedildi."))
        else:
            QMessageBox.warning(self, t("Kaydetme Hatası"), t("Dosya kaydedilemedi."))
