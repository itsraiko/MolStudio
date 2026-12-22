from __future__ import annotations
import json
from dataclasses import dataclass, asdict
from pathlib import Path

APP_DIR = Path.home() / ".molstudio"
_LEGACY_DIR = Path.home() / ".qvina_gui"


def _app_dir() -> Path:
    """
    Uygulamanin ayar ve is gecmisi dizini.

    Proje QuickVinaGPU-GUI adiyla baslamisti; ad degisince eski dizindeki
    ayarlar ve is gecmisi sessizce terk edilmesin diye bir kez tasiniyor.
    Tasima basarisiz olursa (izin, farkli dosya sistemi) eski dizin
    kullanilmaya devam ediyor -- veriyi kaybetmektense eski adla
    yasamak yeglenir.
    """
    if not APP_DIR.exists() and _LEGACY_DIR.is_dir():
        try:
            _LEGACY_DIR.rename(APP_DIR)
        except OSError:
            return _LEGACY_DIR
    return APP_DIR


CONF_DIR = _app_dir()
CONF_PATH = CONF_DIR / "config.json"


@dataclass
class Config:
    # ---- docking ----
    engine: str = "vina_aco"        # vina_aco | quickvina_gpu
    vina_bin: str = ""              # vina_aco ikilisi
    qv_gpu_bin: str = ""            # QuickVina2-GPU-2-1 ikilisi
    qv_thread: int = 8000           # paralel arama hatti (GPU)
    qv_search_depth: int = 0        # 0 -> sezgisel
    autosite_bin: str = ""          # ADFRsuite/bin/autosite (istege bagli)
    receptor: str = ""
    ligand_dir: str = ""
    center: list[float] = None
    size: list[float] = None
    search: str = "aco"             # aco | mc
    aco_preset: str = "balanced"    # fast | balanced | accurate
    aco_variant: str = "acor"       # acor | mmas
    exhaustiveness: int = 0         # 0 -> vina_aco'nun kendi varsayılanı
    num_modes: int = 9
    cpu: int = 0                    # 0 -> bütün çekirdekler
    seed: int = 0
    scoring: str = "vina"           # vina | vinardo | ad4

    # ---- hazırlık (Meeko) ----
    meeko_env: str = ""             # mk_prepare_* iceren ortam ya da yol
    prep_charge_model: str = "gasteiger"
    prep_ph: float = 7.4
    prep_protonate: bool = True

    # ---- harici araçlar ----
    af3_dir: str = ""
    amber_env: str = ""             # AmberTools içeren conda ortamı (ad ya da yol)
    acpype_env: str = ""
    gmx_bin: str = ""
    obabel_bin: str = ""

    # ---- MD varsayılanları ----
    md_force_field: str = "amber19sb"
    md_water: str = "opc"
    md_ns: float = 20.0
    md_temp: float = 300.0
    md_ntomp: int = 8
    md_gpu: bool = True

    # ---- MM-GBSA varsayılanları ----
    gbsa_parallel: int = 4

    # ---- görünüm ----
    theme: str = "dark"

    # ---- çalışma kökü ----
    work_root: str = ""             # boşsa ~/.molstudio/work

    def __post_init__(self):
        if self.center is None:
            self.center = [0.0, 0.0, 0.0]
        if self.size is None:
            self.size = [20.0, 20.0, 20.0]

    @staticmethod
    def load() -> "Config":
        """
        Eski config.json içinde artık kullanılmayan alanlar kalsın diye
        yüklerken yalnızca bilinen alanları alıyoruz (güvenli migrasyon).

        `vina_cuda_bin` bilerek taşınmıyor: o bir QuickVina-GPU ikilisiydi,
        Vina-ACO değil. Yolu sessizce `vina_bin`e kopyalamak, çalışmayacak
        bir ikiliyi çalışır gibi göstermek olurdu.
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

    # ---- türetilmiş ----
    @property
    def work_dir(self) -> Path:
        p = Path(self.work_root).expanduser() if self.work_root else CONF_DIR / "work"
        p.mkdir(parents=True, exist_ok=True)
        return p
