from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtCore import Qt
from rdkit import Chem
from rdkit.Chem import Draw
import io
from PIL import Image
from PySide6.QtGui import QPixmap, QImage

class Viewer2D(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.label = QLabel("Ligand 2D Görünümü")
        self.label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.label)

    def show_ligand(self, ligand_path):
        try:
            mol = Chem.MolFromPDBFile(ligand_path, removeHs=False)
            if mol:
                img = Draw.MolToImage(mol, size=(300, 300))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                qimg = QImage.fromData(buf.getvalue(), "PNG")
                pix = QPixmap.fromImage(qimg)
                self.label.setPixmap(pix)
        except Exception as e:
            self.label.setText(f"Hata: {e}")
