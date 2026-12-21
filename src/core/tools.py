"""
Harici arac kesfi.

AF3, AmberTools ve GROMACS bu GUI'nin icinde degil; makinede ayri ayri
kurulu. Burasi onlari bulur, bulamadiginda da nedenini soyler -- panellerin
"Ortami Denetle" dugmesi bunu kullanir.

Aramanin sirasi her zaman ayni: once kullanicinin config'te verdigi yol,
sonra bilinen conda ortamlari, sonra PATH. Boylece config'teki bir deger
sessizce gormezden gelinmez.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()
CONDA_ROOT = HOME / "miniforge3"
CONDA_ENVS = CONDA_ROOT / "envs"

# MM-GBSA icin gereken AmberTools araclari. mmgbsa_workflow.bash bunlarin
# hepsini acilista ariyor; ayni listeyi burada da tutuyoruz ki kullanici
# eksigi isi kuyruga atmadan once gorsun.
AMBER_TOOLS = ["antechamber", "parmchk2", "tleap", "sander", "ambpdb", "MMPBSA.py"]


@dataclass
class ToolInfo:
    name: str
    path: str = ""
    version: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.path)


# Koşan denetim alt süreçleri. Ortam denetimi araç başına bir süreç
# çalıştırıyor; takılmış bir araç 20 saniye boyunca pencereyi kapanmaktan
# alıkoyuyordu. cancel_checks() hem koşanı öldürüyor hem kalanları atlatıyor.
_LIVE: set = set()
_LIVE_LOCK = threading.Lock()
_CANCELLED = threading.Event()


def cancel_checks() -> None:
    """Koşan ortam denetimini iptal et: canlıyı öldür, kalanı atla."""
    _CANCELLED.set()
    with _LIVE_LOCK:
        live = list(_LIVE)
    for proc in live:
        try:
            proc.kill()
        except Exception:
            pass


def resume_checks() -> None:
    """İptali geri al; yeni bir denetimden önce çağrılır."""
    _CANCELLED.clear()


def checks_cancelled() -> bool:
    return _CANCELLED.is_set()


def _run_capture(cmd: list[str], timeout: int = 20) -> str:
    if _CANCELLED.is_set():
        return ""
    try:
        proc = subprocess.Popen(cmd, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception:
        return ""
    with _LIVE_LOCK:
        _LIVE.add(proc)
    try:
        out, err = proc.communicate(timeout=timeout)
        return (out or "") + (err or "")
    except Exception:
        try:
            proc.kill()
            proc.communicate(timeout=5)
        except Exception:
            pass
        return ""
    finally:
        with _LIVE_LOCK:
            _LIVE.discard(proc)


def list_conda_envs() -> list[str]:
    if not CONDA_ENVS.is_dir():
        return []
    return sorted(p.name for p in CONDA_ENVS.iterdir() if (p / "bin").is_dir())


def conda_env_dir(env: str) -> Path | None:
    """Ortam adini ya da dogrudan bir yolu kabul eder."""
    if not env:
        return None
    p = Path(env).expanduser()
    if (p / "bin").is_dir():
        return p
    p = CONDA_ENVS / env
    if (p / "bin").is_dir():
        return p
    return None


def env_bin(env: str, tool: str) -> str:
    d = conda_env_dir(env)
    if d is None:
        return ""
    cand = d / "bin" / tool
    return str(cand) if cand.exists() else ""


def find_amber_env(preferred: str = "") -> ToolInfo:
    """
    AmberTools'un tamaminin bulundugu bir conda ortami bul.

    MM-GBSA'yi bu ortamin icinde, 'conda run' ile degil dogrudan PATH'i
    one alarak kosturuyoruz: conda run cikti tamponlamasi yuzunden canli
    log'u bozuyor.
    """
    candidates = [preferred] if preferred else []
    candidates += ["amber", "ambertools", "mdprep", "atad2b"]
    candidates += [e for e in list_conda_envs() if e not in candidates]

    for env in candidates:
        d = conda_env_dir(env)
        if d is None:
            continue
        missing = [t for t in AMBER_TOOLS if not (d / "bin" / t).exists()]
        if not missing:
            return ToolInfo("AmberTools", str(d), detail=f"conda ortami: {d.name}")

    # PATH'te duruyor olabilir (kaynak kurulum, AMBERHOME)
    if all(shutil.which(t) for t in AMBER_TOOLS):
        amberhome = os.environ.get("AMBERHOME", "")
        root = amberhome or str(Path(shutil.which("tleap")).parent.parent)
        return ToolInfo("AmberTools", root, detail="PATH uzerinden")

    # En iyi kismi adayi raporla ki kullanici neyin eksik oldugunu gorsun
    for env in candidates:
        d = conda_env_dir(env)
        if d is None:
            continue
        present = [t for t in AMBER_TOOLS if (d / "bin" / t).exists()]
        if present:
            missing = [t for t in AMBER_TOOLS if t not in present]
            return ToolInfo(
                "AmberTools",
                detail=f"'{d.name}' ortaminda eksik: {', '.join(missing)}",
            )
    return ToolInfo("AmberTools", detail="AmberTools bulunamadi (conda ortami yok)")


def find_gmx(preferred: str = "") -> ToolInfo:
    cands = [preferred] if preferred else []
    cands += [
        shutil.which("gmx") or "",
        "/usr/local/gromacs-2026/bin/gmx",
        "/usr/local/gromacs/bin/gmx",
        shutil.which("gmx_mpi") or "",
    ]
    # "GROMACS kur" dugmesi sudo istememek icin ev dizinine kuruyor;
    # en yeni surum once denensin diye ters siralaniyor.
    for d in sorted(Path.home().glob("tools/gromacs-*"), reverse=True):
        cands.append(str(d / "bin" / "gmx"))
    for env in list_conda_envs():
        cands.append(env_bin(env, "gmx"))
    for c in cands:
        if c and Path(c).expanduser().is_file() and os.access(Path(c).expanduser(), os.X_OK):
            out = _run_capture([str(Path(c).expanduser()), "--version"])
            ver = ""
            for line in out.splitlines():
                if "GROMACS version" in line:
                    ver = line.split(":", 1)[-1].strip()
                    break
            # 'GPU support:' ile deger arasindaki bosluk sayisi surume gore
            # degisiyor; sabit bosluklu karsilastirma CUDA'li bir derlemeyi
            # CPU gibi gosteriyordu.
            gpu = ""
            for line in out.splitlines():
                if line.strip().lower().startswith("gpu support:"):
                    val = line.split(":", 1)[1].strip()
                    gpu = "" if val.lower() in ("disabled", "none", "") else val
                    break
            return ToolInfo("GROMACS", str(Path(c).expanduser()), ver, gpu)
    return ToolInfo("GROMACS", detail="gmx bulunamadi")


def find_acpype(preferred_env: str = "") -> ToolInfo:
    """Ligand GAFF2 topolojisi icin. Amber ortamiyla ayni olmak zorunda degil."""
    cands = [env_bin(preferred_env, "acpype")] if preferred_env else []
    cands.append(shutil.which("acpype") or "")
    for env in ["mdprep", "amber", "molenv"] + list_conda_envs():
        cands.append(env_bin(env, "acpype"))
    for c in cands:
        if c and Path(c).is_file():
            return ToolInfo("acpype", c)
    return ToolInfo("acpype", detail="acpype bulunamadi (pip install acpype)")


def find_af3(preferred: str = "") -> ToolInfo:
    """
    AF3 kurulumu yola bagli: run_af3.sh icindeki AF3=... mutlak yolu,
    model ve veritabani dizinlerini de sabitliyor. Bu yuzden kurulumu
    tasiyip tasimadigini anlamak icin script'i okuyup yolu dogruluyoruz.
    """
    cands = [preferred] if preferred else []
    cands += [str(HOME / "alphafold3"), str(HOME / "alphafold3_run3"), str(HOME / "af3")]
    for c in cands:
        if not c:
            continue
        d = Path(c).expanduser()
        runner = d / "run_af3.sh"
        if not runner.is_file():
            continue
        detail_bits = []
        if not (d / "models").is_dir():
            detail_bits.append("models/ yok")
        if not (d / "venv" / "bin" / "python").is_file():
            detail_bits.append("venv/ yok")
        txt = runner.read_text(errors="ignore")
        for line in txt.splitlines():
            if line.startswith("AF3="):
                hard = line.split("=", 1)[1].strip()
                if hard and Path(hard) != d:
                    detail_bits.append(
                        f"run_af3.sh icindeki AF3={hard} bu dizin degil -- "
                        "kurulum tasinmis, script'teki yolu duzeltin"
                    )
                break
        if detail_bits:
            return ToolInfo("AlphaFold3", str(d), detail="; ".join(detail_bits))
        return ToolInfo("AlphaFold3", str(d), detail="run_af3.sh hazir")
    return ToolInfo("AlphaFold3", detail="run_af3.sh iceren bir AF3 dizini bulunamadi")


def find_obabel() -> ToolInfo:
    c = shutil.which("obabel") or ""
    if not c:
        for env in ["molenv", "mdprep", "amber"] + list_conda_envs():
            c = env_bin(env, "obabel")
            if c:
                break
    if c:
        return ToolInfo("OpenBabel", c, _run_capture([c, "-V"]).strip().splitlines()[0] if c else "")
    return ToolInfo("OpenBabel", detail="obabel bulunamadi (pdbqt -> mol2 cevrimi icin gerekli)")


def environment_report(cfg) -> list[ToolInfo]:
    """Panellerin gosterdigi tek satirlik ozetler."""
    return [
        find_af3(getattr(cfg, "af3_dir", "")),
        find_amber_env(getattr(cfg, "amber_env", "")),
        find_gmx(getattr(cfg, "gmx_bin", "")),
        find_acpype(getattr(cfg, "acpype_env", "")),
        find_obabel(),
    ]
