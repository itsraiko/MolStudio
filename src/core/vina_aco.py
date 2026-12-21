"""
Vina-ACO ikilisinin bulunmasi ve kurulmasi.

Vina-ACO, AutoDock Vina 1.2.7'nin global aramasi karinca kolonisi ile
degistirilmis hali. Skorlama fonksiyonu, izgaralar, BFGS yerel eniyilemesi
ve PDBQT ciktisi degismiyor; yalnizca pozlarin nasil arandigi degisiyor.
`--search mc` ile stok Vina davranisina donuyor, bu yuzden ayri bir Vina
kurulumuna gerek kalmiyor.

Hazir ikili dagitilmiyor: derlemek gerekiyor (C++14, CMake >= 3.16, Boost).
build_setup_script() bunu yapan isi uretiyor.
"""
from __future__ import annotations

import os
import shlex
import shutil
from pathlib import Path

REPO_URL = "https://github.com/CinarogluLab/Vina-ACO.git"

ACO_PRESETS = [
    ("fast", "fast — yüksek hacimli tarama"),
    ("balanced", "balanced — genel kullanım (varsayılan)"),
    ("accurate", "accurate — poz tahmini, esnek ligandlar"),
]

# Depo kendi karşılaştırmasında verdiği sayılar (PoseBusters + Astex Diverse,
# 501 kompleks, üç tohum, tek çekirdek). Başka bir makinede farklı çıkar;
# burada mutlak değer değil, ön ayarlar arasındaki denge önemli.
PRESET_HINTS = {
    "fast": "top-1 %36.7 · ~0.63 s/ligand — tarama hızı için",
    "balanced": "top-1 %41.7 · ~0.83 s/ligand — Vina exh 1'e yakın doğruluk, ~9 kat az değerlendirme",
    "accurate": "top-1 %47.0 · ~2.19 s/ligand — Vina exh 8 (%50.4, ~37.9 s) ile kıyaslanabilir",
}


def find_vina_aco(preferred: str = "") -> str:
    """Bilinen yerlerde vina_aco ara; bulamazsa bos string."""
    cands = [preferred] if preferred else []
    cands += [
        shutil.which("vina_aco") or "",
        str(Path.home() / "tools" / "Vina-ACO" / "bin" / "vina_aco"),
        str(Path.home() / "Vina-ACO" / "bin" / "vina_aco"),
        str(Path(__file__).resolve().parent.parent.parent / "bin" / "vina_aco"),
    ]
    for c in cands:
        if not c:
            continue
        p = Path(c).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return ""


def version(bin_path: str) -> str:
    # core.tools._run_capture uzerinden: iptal edilebilir olmasi icin.
    # Dogrudan subprocess.run cagirinca takilan bir ikili, pencerenin
    # kapanmasini 20 saniye bekletiyordu.
    from core.tools import _run_capture

    out = _run_capture([bin_path, "--version"]).strip().splitlines()
    return out[0] if out else ""


def build_setup_script(target_dir: Path) -> str:
    """
    Vina-ACO'yu klonlayip derleyen isin run.sh govdesi.

    build.sh BOOST_ROOT yoksa CONDA_PREFIX'e bakiyor. GUI bir conda
    ortamindan baslatilmissa bu, Boost'u o ortamda arattirip derlemeyi
    dusurebilir; bu yuzden ikisini de temizleyip sistem Boost'una
    birakiyoruz.
    """
    q = shlex.quote
    d = q(str(target_dir))
    return f"""
echo "### Vina-ACO kuruluyor -> {target_dir}"

for t in git cmake g++; do
  command -v "$t" >/dev/null || {{ echo "HATA: $t yok"; exit 127; }}
done
cmake --version | head -1
g++ --version | head -1

if [ -d {d}/.git ]; then
  echo "depo var, guncelleniyor"
  git -C {d} pull --ff-only || echo "UYARI: guncellenemedi, mevcut kopya derlenecek"
else
  mkdir -p "$(dirname {d})"
  git clone {q(REPO_URL)} {d} || {{ echo "klonlanamadi"; exit 1; }}
fi

cd {d}
echo "surum: $(git rev-parse --short HEAD)"

# build.sh BOOST_ROOT yoksa CONDA_PREFIX'i kullaniyor; ikisini de temizleyip
# sistem Boost'uyla derliyoruz (conda ortamindaki Boost cogu zaman eksik).
env -u CONDA_PREFIX -u BOOST_ROOT bash build.sh || {{
  echo "derleme dustu. Boost gelistirme paketleri kurulu mu?"
  echo "  sudo apt install libboost-all-dev cmake g++"
  exit 1
}}

[ -x {d}/bin/vina_aco ] || {{ echo "ikili uretilmedi"; exit 1; }}
{d}/bin/vina_aco --version
echo "KURULDU: {target_dir}/bin/vina_aco"
"""
