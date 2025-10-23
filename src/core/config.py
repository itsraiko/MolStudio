from __future__ import annotations
import json
from dataclasses import dataclass, asdict
from pathlib import Path

CONF_DIR = Path.home() / ".qvina_gui"
CONF_PATH = CONF_DIR / "config.json"

@dataclass
class Config:
    vina_cuda_bin: str = ""
    receptor: str = ""
    ligand_dir: str = ""
    center: list[float] = None
    size: list[float] = None
    gpu_id: int = 0
    cpu_fallback: bool = True

    def __post_init__(self):
        if self.center is None:
            self.center = [0.0, 0.0, 0.0]
        if self.size is None:
            self.size = [20.0, 20.0, 20.0]

    @staticmethod
    def load() -> "Config":
        """
        Eski config.json içinde exhaustiveness/num_modes kalsın diye
        yüklerken yalnızca bilinen alanları alıyoruz (güvenli migrasyon).
        """
        try:
            if CONF_PATH.exists():
                data = json.loads(CONF_PATH.read_text())
                known = set(Config.__annotations__.keys())
                filtered = {k: v for k, v in data.items() if k in known}
                return Config(**filtered)
        except Exception:
            pass
        return Config()

    def save(self):
        try:
            CONF_DIR.mkdir(parents=True, exist_ok=True)
            CONF_PATH.write_text(json.dumps(asdict(self), indent=2))
        except Exception as e:
            # UI'yi çökertmeyelim
            print(f"Config save error: {e}")

