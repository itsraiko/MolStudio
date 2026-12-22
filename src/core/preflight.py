"""
Ortam denetimi: hangi dis arac var, hangisi yok, yoksa ne calismaz.

Tek dogru kaynak burasi. Kurulum penceresi de, acilista gosterilen
bant da, 'main.py --check' de bu listeyi okuyor; ayri ayri tutulan iki
liste er gec birbirinden ayrilirdi.

Denetim ucuz degil: her arac icin bir alt surec calistirip surum
sorguluyor, bu makinede toplam ~3 saniye. Bu yuzden arayuz onu acilista
ayri bir is parcaciginda calistiriyor, pencereyi bekletmiyor.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.autosite import find_autosite
from core.engines import find_quickvina_gpu, quickvina_version
from core.prepare import (
    find_mk_ligand, find_mk_receptor, find_scrub, meeko_version,
)
from core.tools import (
    find_acpype, find_af3, find_amber_env, find_gmx, find_obabel,
)
from core.vina_aco import find_vina_aco, version as aco_version


@dataclass
class Check:
    key: str
    name: str
    what: str              # ne ise yaradigi
    needed_for: list[str]  # bu olmazsa calismayan sekmeler
    ok: bool = False
    path: str = ""
    version: str = ""
    detail: str = ""
    required: bool = True   # False = olmasa da arayuz is gorur
    note: str = ""          # kalici uyari (kurulamayan parcalar gibi)
    installable: bool = True


def check_all(cfg) -> list[Check]:
    """Butun dis araclari sirayla denetle."""
    out: list[Check] = []

    aco = find_vina_aco()
    out.append(Check(
        key="vina_aco", name="Vina-ACO",
        what="Docking motoru (karinca kolonisi + Vina 1.2.7).",
        needed_for=["Docking"],
        ok=bool(aco), path=aco or "", version=aco_version(aco) if aco else "",
        detail="" if aco else "vina_aco bulunamadı",
    ))

    qv = find_quickvina_gpu(getattr(cfg, "qv_gpu_bin", ""))
    out.append(Check(
        key="quickvina_gpu", name="QuickVina2-GPU",
        what="İkinci docking motoru (OpenCL). Vina-ACO varken zorunlu "
             "değil; kütüphane taramasında çok daha hızlı.",
        needed_for=["Docking"],
        ok=bool(qv), path=qv or "",
        version=quickvina_version(qv) if qv else "",
        detail="" if qv else "QuickVina2-GPU-2-1 bulunamadı",
        required=False,
    ))

    mk_l = find_mk_ligand(getattr(cfg, "meeko_env", ""))
    mk_r = find_mk_receptor(getattr(cfg, "meeko_env", ""))
    scrub = find_scrub(getattr(cfg, "meeko_env", ""))
    out.append(Check(
        key="meeko", name="Meeko",
        what="SDF/MOL2/MOL/PDB ve SMILES → PDBQT. Hazırlık sekmesinin "
             "tamamı buna bağlı.",
        needed_for=["Hazırlık"],
        ok=bool(mk_l and mk_r), path=mk_l or "",
        version=meeko_version(mk_l) if mk_l else "",
        detail="" if (mk_l and mk_r) else "mk_prepare_ligand/receptor bulunamadı",
        note=("" if scrub or not mk_l else
              "scrub.py yok: SMILES girdisi ve protonasyon çalışmaz."),
    ))

    af3 = find_af3(getattr(cfg, "af3_dir", ""))
    out.append(Check(
        key="af3", name="AlphaFold3",
        what="Yapı tahmini ve protein-ligand ko-katlama.",
        needed_for=["AlphaFold3"],
        ok=af3.ok, path=af3.path, version=af3.version, detail=af3.detail,
        note=("Model ağırlıkları kurulamaz: indirilebilir bağlantıları yok, "
              "Google başvuru formuyla veriliyor."),
    ))

    amber = find_amber_env(getattr(cfg, "amber_env", ""))
    out.append(Check(
        key="amber", name="AmberTools",
        what="MM-GBSA'nın tamamı: antechamber, parmchk2, tleap, sander, "
             "ambpdb, MMPBSA.py. Ayrı bir MMPBSA kurulumu yok.",
        needed_for=["MM-GBSA"],
        ok=amber.ok, path=amber.path, version=amber.version,
        detail=amber.detail,
    ))

    acp = find_acpype(getattr(cfg, "acpype_env", ""))
    out.append(Check(
        key="acpype", name="acpype",
        what="MD ligand parametrizasyonu (GAFF2 / AM1-BCC).",
        needed_for=["MD"],
        ok=acp.ok, path=acp.path, version=acp.version, detail=acp.detail,
    ))

    gmx = find_gmx(getattr(cfg, "gmx_bin", ""))
    out.append(Check(
        key="gromacs", name="GROMACS",
        what="MD motoru. Kuvvet alanları (ff19SB dahil) kendisiyle gelir.",
        needed_for=["MD"],
        ok=gmx.ok, path=gmx.path, version=gmx.version, detail=gmx.detail,
        note=("" if (not gmx.ok or "cuda" in gmx.detail.lower())
              else "Bu derlemede GPU desteği yok; MD CPU'da koşar ve "
                   "mertebe kadar yavaştır."),
    ))

    asite = find_autosite(getattr(cfg, "autosite_bin", ""))
    out.append(Check(
        key="autosite", name="AutoSite",
        what="Bağlanma cebini otomatik bulur (ADFRsuite). Zorunlu değil: "
             "kutu merkezini elle de girebilirsiniz.",
        needed_for=["Docking"],
        ok=bool(asite), path=asite or "",
        detail="" if asite else "autosite bulunamadı",
        required=False,
    ))

    ob = find_obabel()
    out.append(Check(
        key="obabel", name="Open Babel",
        what="Format dönüşümü (pdbqt/sdf → mol2). AmberTools ve acpype "
             "kurulumlarıyla birlikte gelir.",
        needed_for=["MM-GBSA", "MD"],
        ok=ob.ok, path=ob.path, version=ob.version, detail=ob.detail,
        installable=False,
    ))

    return out


def missing(checks: list[Check]) -> list[Check]:
    """Olmadan ilgili sekmenin calismadigi, eksik araclar."""
    return [c for c in checks if not c.ok and c.required]


def optional_missing(checks: list[Check]) -> list[Check]:
    """Eksik ama isi durdurmayan araclar (AutoSite gibi)."""
    return [c for c in checks if not c.ok and not c.required]


def warnings(checks: list[Check]) -> list[Check]:
    """Kurulu ama bir seyi eksik olanlar (GPU'suz GROMACS gibi)."""
    return [c for c in checks if c.ok and c.note and c.key != "af3"]


def blocked_tabs(checks: list[Check]) -> dict[str, list[str]]:
    """Eksik arac -> calismayacak sekmeler."""
    out: dict[str, list[str]] = {}
    for c in missing(checks):
        for tab in c.needed_for:
            out.setdefault(tab, []).append(c.name)
    return out


def format_text(checks: list[Check]) -> str:
    """'main.py --check' ciktisi."""
    lines = ["Ortam denetimi", "=" * 46]
    for c in checks:
        mark = "OK  " if c.ok else "YOK "
        detail = c.path or c.detail
        extra = " ".join(x for x in (c.version, c.detail) if x and c.path)
        lines.append(f"{mark} {c.name:<12} {detail}")
        if extra:
            lines.append(f"     {extra}")
        if c.note:
            lines.append(f"     not: {c.note}")
    miss = missing(checks)
    extra_miss = optional_missing(checks)
    lines.append("=" * 46)
    if miss:
        blocked = blocked_tabs(checks)
        lines.append(f"{len(miss)} araç eksik: "
                     + ", ".join(c.name for c in miss))
        for tab, names in sorted(blocked.items()):
            lines.append(f"  {tab} sekmesi çalışmaz ({', '.join(names)})")
        lines.append("Kurmak için: arayüzde Araçlar → Kurulum ve ortam, "
                     "ya da ./install.sh")
    else:
        n = len(checks) - len(extra_miss)
        lines.append(f"Zorunlu araçlar yerinde ({n}/{len(checks)}).")
    if extra_miss:
        lines.append("İsteğe bağlı, eksik: "
                     + ", ".join(c.name for c in extra_miss))
    return "\n".join(lines)
