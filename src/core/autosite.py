from __future__ import annotations

import csv
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


class AutoSiteError(RuntimeError):
    """AutoSite komutu sırasında oluşan hata."""

    def __init__(self, message: str, stdout: str = "", stderr: str = ""):
        super().__init__(message)
        self.stdout = stdout
        self.stderr = stderr


@dataclass
class AutoSiteResult:
    center: tuple[float, float, float]
    size: tuple[float, float, float]
    cluster_id: int | None = None
    total_energy: float | None = None
    points: int | None = None
    radius_gyration: float | None = None
    average_energy: float | None = None
    buriedness: float | None = None
    score: float | None = None
    stdout: str = ""
    stderr: str = ""


def detect_binding_site(
    receptor_path: str | Path,
    autosite_bin: str | None = None,
    top_n: int = 1,
    padding: float = 4.0,
    min_size: float = 8.0,
) -> AutoSiteResult:
    """
    AutoSite komutunu çalıştırarak verilen reseptör için en iyi bağlanma
    bölgesinin merkez ve boyutlarını döndürür.
    """
    receptor = Path(receptor_path).expanduser()
    if not receptor.exists():
        raise AutoSiteError(f"Reseptör bulunamadı: {receptor}")

    autosite_exec = _resolve_autosite_bin(autosite_bin)

    tmp_root = Path(tempfile.mkdtemp(prefix="autosite_"))
    out_dir = tmp_root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    stdout = ""
    stderr = ""

    try:
        cmd = [autosite_exec, "-r", str(receptor), "-o", str(out_dir)]
        if top_n:
            cmd.extend(["-n", str(top_n)])

        proc = subprocess.run(cmd, capture_output=True, text=True)
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        if proc.returncode != 0:
            raise AutoSiteError(
                f"AutoSite komutu {proc.returncode} koduyla başarısız oldu.",
                stdout=stdout,
                stderr=stderr,
            )

        cluster_file = _find_primary_cluster_file(out_dir, receptor.stem)
        coords = _parse_pdb_coords(cluster_file)
        center = _compute_center(coords)
        size = _compute_size(coords, padding=padding, min_size=min_size)

        stats = _parse_summary(out_dir, receptor.stem)

        return AutoSiteResult(
            center=center,
            size=size,
            cluster_id=stats.get("cluster_id"),
            total_energy=stats.get("total_energy"),
            points=stats.get("points"),
            radius_gyration=stats.get("radius_gyration"),
            average_energy=stats.get("average_energy"),
            buriedness=stats.get("buriedness"),
            score=stats.get("score"),
            stdout=stdout,
            stderr=stderr,
        )
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _resolve_autosite_bin(autosite_bin: str | None) -> str:
    if autosite_bin:
        path = Path(autosite_bin).expanduser()
        if not path.exists():
            raise AutoSiteError(f"AutoSite yolu bulunamadı: {path}")
        return str(path)

    from shutil import which

    detected = which("autosite")
    if detected:
        return detected

    default_path = Path.home() / "ADFRsuite-1.0" / "bin" / "autosite"
    if default_path.exists():
        return str(default_path)

    raise AutoSiteError("AutoSite yürütülebilir dosyası bulunamadı. Lütfen PATH ayarlarını kontrol edin.")


def _find_primary_cluster_file(out_dir: Path, receptor_stem: str) -> Path:
    candidates = sorted(out_dir.glob(f"{receptor_stem}_cl_*.pdb"))
    if not candidates:
        raise AutoSiteError("AutoSite çıktısında herhangi bir küme dosyası (.pdb) bulunamadı.")
    return candidates[0]


def _parse_pdb_coords(pdb_path: Path) -> list[tuple[float, float, float]]:
    coords: list[tuple[float, float, float]] = []
    try:
        with pdb_path.open("r", errors="ignore") as fh:
            for line in fh:
                if not line.startswith(("ATOM", "HETATM")):
                    continue
                try:
                    x = float(line[30:38])
                    y = float(line[38:46])
                    z = float(line[46:54])
                    coords.append((x, y, z))
                except ValueError:
                    continue
    except OSError as exc:
        raise AutoSiteError(f"AutoSite küme dosyası okunamadı: {pdb_path}") from exc

    if not coords:
        raise AutoSiteError(f"AutoSite küme dosyasından koordinat okunamadı: {pdb_path}")
    return coords


def _compute_center(coords: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    zs = [c[2] for c in coords]
    cx = (min(xs) + max(xs)) / 2.0
    cy = (min(ys) + max(ys)) / 2.0
    cz = (min(zs) + max(zs)) / 2.0
    return (_round3(cx), _round3(cy), _round3(cz))


def _compute_size(
    coords: list[tuple[float, float, float]],
    padding: float,
    min_size: float,
) -> tuple[float, float, float]:
    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    zs = [c[2] for c in coords]
    dx = max(xs) - min(xs)
    dy = max(ys) - min(ys)
    dz = max(zs) - min(zs)

    sx = max(dx + padding, min_size)
    sy = max(dy + padding, min_size)
    sz = max(dz + padding, min_size)

    return (_round3(sx), _round3(sy), _round3(sz))


def _parse_summary(out_dir: Path, receptor_stem: str) -> dict[str, float | int | None]:
    summary_file = out_dir / f"{receptor_stem}_summary.csv"
    stats: dict[str, float | int | None] = {
        "cluster_id": None,
        "total_energy": None,
        "points": None,
        "radius_gyration": None,
        "average_energy": None,
        "buriedness": None,
        "score": None,
    }
    if not summary_file.exists():
        return stats

    try:
        with summary_file.open("r", newline="") as fh:
            reader = csv.reader(fh)
            next(reader, None)  # header
            row = next(reader, None)
            if not row:
                return stats
            try:
                stats["cluster_id"] = int(row[0])
            except (ValueError, IndexError):
                pass
            try:
                stats["total_energy"] = float(row[1])
            except (ValueError, IndexError):
                pass
            try:
                stats["points"] = int(float(row[2]))
            except (ValueError, IndexError):
                pass
            try:
                stats["radius_gyration"] = float(row[3])
            except (ValueError, IndexError):
                pass
            try:
                stats["average_energy"] = float(row[4])
            except (ValueError, IndexError):
                pass
            try:
                stats["buriedness"] = float(row[5])
            except (ValueError, IndexError):
                pass
            try:
                stats["score"] = float(row[6])
            except (ValueError, IndexError):
                pass
    except OSError:
        return stats

    return stats


def _round3(value: float) -> float:
    return round(value, 3)
