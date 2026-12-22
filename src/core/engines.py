"""
Docking motorlari: hangi ikili, hangi bayraklar, cikti nerede.

Runner tek bir motora gore yazilmisti; birden fazla motor olunca
komut kurma isi buraya tasindi. Her motor bir Engine; runner yalnizca
`build_cmd` cagiriyor ve `progress_markers` ile ilerlemeyi sayiyor.

Iki motor da ayni PDBQT'yi okuyup `<stem>_out.pdbqt` yaziyor, bu yuzden
sonuc toplama kodu ortak kalabildi. Aralarindaki gercek fark arama:

- Vina-ACO  : CPU, karinca kolonisi. Poz tahmininde daha iyi, kutuphane
              taramasinda yavas.
- QuickVina2-GPU : OpenCL, binlerce paralel 'lane'. Tarama icin hizli
              (bu makinede tek ligand 2.4 s), ama OpenCL cekirdeklerine
              muhtac ve kutu buyudukce bellek yiyor.
"""
from __future__ import annotations

import os
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from core.vina_aco import find_vina_aco
from core.vina_aco import version as aco_version


@dataclass
class Engine:
    key: str
    name: str
    what: str
    batch: bool = True            # tek cagrida butun ligandlar
    scorings: list[str] = field(default_factory=list)
    installable: bool = True


# --------------------------------------------------------- QuickVina-GPU --

# Vina-GPU-2.1 demeti ucunu birden getiriyor. Makefile hepsinde ayni
# ada (<klasor>-2-1) derliyor; hazir gelen 'Vina-GPU' ikilisi ise eski
# bir derleme ve bu makinede boost 1.77'yi arayip dusuyor, o yuzden
# once Makefile'in urettigi ada bakiyoruz.
QV_VARIANTS = [
    ("QuickVina2-GPU-2.1", "QuickVina2-GPU-2-1"),
    ("QuickVina-W-GPU-2.1", "QuickVina-W-GPU-2-1"),
    ("AutoDock-Vina-GPU-2.1", "AutoDock-Vina-GPU-2-1"),
]
VINA_GPU_REPO = "https://github.com/DeltaGroupNJUPT/Vina-GPU-2.1.git"


def vina_gpu_roots() -> list[Path]:
    return [
        Path.home() / "tools" / "Vina-GPU-2.1",
        Path.home() / "Vina-GPU-2.1",
    ]


def find_quickvina_gpu(preferred: str = "") -> str:
    """QuickVina2-GPU ikilisini bul; bulamazsa bos string."""
    if preferred:
        p = Path(preferred).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    which = shutil.which("QuickVina2-GPU-2-1")
    if which:
        return str(which)
    for root in vina_gpu_roots():
        for sub, exe in QV_VARIANTS:
            cand = root / sub / exe
            if cand.is_file() and os.access(cand, os.X_OK):
                return str(cand)
    return ""


def quickvina_kernel_dir(bin_path: str) -> str:
    """
    OpenCL on-derlenmis cekirdeklerin (Kernel1_Opt.bin, Kernel2_Opt.bin)
    durdugu dizin -- ikilinin yani.

    Bu yol verilmezse program SEGFAULT atiyor. Olctum: --opencl_binary_path
    olmadan cikis 139, log "GPU Device: ..." satirinda kesiliyor. Varsayilan
    '.' oldugu icin kendi dizininden calistirinca calisiyor, baska yerden
    calistirinca cokuyor; GUI her zaman buradan calistirmiyor, bu yuzden
    bayragi her cagrida veriyoruz.
    """
    if not bin_path:
        return ""
    return str(Path(bin_path).resolve().parent)


def quickvina_version(bin_path: str) -> str:
    if not bin_path:
        return ""
    name = Path(bin_path).parent.name
    # --version yok; -h ciktisinin basligi da surum vermiyor. Cekirdek
    # dosyalari varsa calisir durumda demektir.
    kdir = Path(quickvina_kernel_dir(bin_path))
    kernels = all((kdir / k).is_file()
                  for k in ("Kernel1_Opt.bin", "Kernel2_Opt.bin"))
    return f"{name}" + ("" if kernels else " (OpenCL çekirdekleri eksik)")


def build_vina_gpu_script(target_dir: Path, variant: str = "QuickVina2-GPU-2.1") -> str:
    """Vina-GPU-2.1'i klonlayip QuickVina2-GPU'yu derleyen is."""
    q = shlex.quote
    tgt, var = q(str(target_dir)), q(variant)
    return "\n".join([
        "set -u",
        'echo "### QuickVina2-GPU derlemesi"',
        f"TARGET={tgt}", f"VAR={var}",
        "",
        'for t in git make gcc; do',
        '  command -v "$t" >/dev/null 2>&1 || { echo "HATA: $t yok"; exit 127; }',
        'done',
        '# OpenCL baslik ve kitapligi olmadan derleme link asamasinda duser.',
        'ls /etc/OpenCL/vendors/*.icd >/dev/null 2>&1 || {',
        '  echo "UYARI: /etc/OpenCL/vendors altinda ICD yok; GPU bulunamayabilir."; }',
        '[ -f /usr/include/CL/cl.h ] || echo "UYARI: CL/cl.h yok (opencl-headers gerekebilir)."',
        'ldconfig -p 2>/dev/null | grep -q libOpenCL.so || '
        'echo "UYARI: libOpenCL.so bulunamadi (ocl-icd-opencl-dev gerekebilir)."',
        "",
        'if [ -d "$TARGET/.git" ]; then',
        '  echo "depo var, guncelleniyor"; git -C "$TARGET" pull --ff-only || true',
        'else',
        f'  git clone --depth 1 {q(VINA_GPU_REPO)} "$TARGET" || '
        '{ echo "klonlanamadi"; exit 1; }',
        'fi',
        "",
        'cd "$TARGET/$VAR" || { echo "$VAR dizini yok"; exit 1; }',
        '# Makefile WORK_DIR\'i kendi makinesine gore sabitlenmis geliyor;',
        '# klonlandigi yere gore duzeltmezsek lib/ ve OpenCL/ bulunamaz.',
        'sed -i "s|^WORK_DIR=.*|WORK_DIR=$PWD|" Makefile',
        'echo "WORK_DIR=$PWD olarak ayarlandi"',
        'grep -E "^(WORK_DIR|BOOST_LIB_PATH|OPENCL_LIB_PATH|GPU_PLATFORM)" Makefile',
        "",
        'make clean >/dev/null 2>&1 || true',
        'make -j"$(nproc)" source || make source || '
        '{ echo "derleme dustu"; exit 1; }',
        "",
        'EXE=$(ls -1 *-GPU-2-1 2>/dev/null | head -1)',
        '[ -n "${EXE:-}" ] && [ -x "$EXE" ] || { echo "ikili uretilmedi"; exit 1; }',
        'echo; echo "========================================"',
        'echo "ikili: $PWD/$EXE"',
        '# Ilk calistirma cekirdekleri derleyip .bin olarak yaziyor;',
        '# bunu simdi yapmazsak ilk docking kosusu dakikalarca bekletir.',
        './"$EXE" --help >/dev/null 2>&1 || true',
        'for k in Kernel1_Opt.bin Kernel2_Opt.bin; do',
        '  [ -f "$k" ] && echo "cekirdek: $k" || '
        'echo "NOT: $k ilk kosuda uretilecek (bir kerelik gecikme)."',
        'done',
        'exit 0',
    ])


# ------------------------------------------------------------- komutlar --

def build_cmd(engine: str, *, bin_path: str, receptor: Path, stage_dir: Path,
              raw_dir: Path, box_file: Path,
              center: tuple[float, float, float],
              size: tuple[float, float, float], params: dict) -> list[str]:
    """Secilen motor icin calistirilacak komut satiri."""
    p = params
    if engine == "quickvina_gpu":
        kdir = quickvina_kernel_dir(bin_path)
        cmd = [
            bin_path,
            "--receptor", str(receptor),
            "--ligand_directory", str(stage_dir),
            "--output_directory", str(raw_dir),
            # Verilmezse segfault; bkz. quickvina_kernel_dir().
            "--opencl_binary_path", kdir,
            "--center_x", str(center[0]),
            "--center_y", str(center[1]),
            "--center_z", str(center[2]),
            "--size_x", str(size[0]),
            "--size_y", str(size[1]),
            "--size_z", str(size[2]),
            "--num_modes", str(int(p.get("num_modes", 9))),
        ]
        thread = int(p.get("qv_thread", 8000))
        if thread > 0:
            cmd += ["--thread", str(thread)]
        depth = int(p.get("qv_search_depth", 0))
        if depth > 0:
            cmd += ["--search_depth", str(depth)]
        if int(p.get("seed", 0)):
            cmd += ["--seed", str(int(p["seed"]))]
        return cmd

    # ---- Vina-ACO (varsayilan) ----
    search = p.get("search", "aco")
    cmd = [
        bin_path,
        "--receptor", str(receptor),
        "--batch", str(stage_dir),
        "--config", str(box_file),
        "--dir", str(raw_dir),
        "--search", search,
        "--cpu", str(int(p.get("cpu", 0))),
        "--num_modes", str(int(p.get("num_modes", 9))),
        "--seed", str(int(p.get("seed", 0))),
        "--scoring", str(p.get("scoring", "vina")),
    ]
    if search == "aco":
        cmd += ["--aco_preset", str(p.get("aco_preset", "balanced"))]
        variant = p.get("aco_variant", "acor")
        if variant:
            cmd += ["--aco_variant", str(variant)]
    exh = int(p.get("exhaustiveness", 0))
    if exh > 0:
        cmd += ["--exhaustiveness", str(exh)]
    if int(p.get("max_evals", 0)) > 0:
        cmd += ["--max_evals", str(int(p["max_evals"]))]
    return cmd


def progress_markers(engine: str) -> tuple[str, ...]:
    """Loga basilan, 'bir ligand daha bitti' anlamina gelen satirlar."""
    if engine == "quickvina_gpu":
        # Her ligand icin "Refining ligand <yol> results...done." basiyor.
        return ("Refining ligand",)
    return ("Performing docking",)


ENGINES: dict[str, Engine] = {
    "vina_aco": Engine(
        key="vina_aco", name="Vina-ACO",
        what="CPU, karınca kolonisi araması. Poz tahmininde daha iyi; "
             "büyük kütüphane taramasında yavaş.",
        scorings=["vina", "vinardo", "ad4"],
    ),
    "quickvina_gpu": Engine(
        key="quickvina_gpu", name="QuickVina2-GPU",
        what="OpenCL, binlerce paralel arama hattı. Kütüphane taraması "
             "için hızlı; skorlama fonksiyonu yalnızca Vina.",
        scorings=["vina"],
    ),
}


def find_engine(engine: str, cfg) -> str:
    """Motorun ikilisini config'teki tercihe gore bul."""
    if engine == "quickvina_gpu":
        return find_quickvina_gpu(getattr(cfg, "qv_gpu_bin", ""))
    return find_vina_aco(getattr(cfg, "vina_bin", ""))


def engine_version(engine: str, bin_path: str) -> str:
    if engine == "quickvina_gpu":
        return quickvina_version(bin_path)
    return aco_version(bin_path) if bin_path else ""
