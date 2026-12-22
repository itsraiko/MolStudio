"""
Kalici is kuyrugu.

AF3 ve MD saatler, bazen gunler suruyor. Bu yuzden isler GUI'nin icindeki
bir QThread'de degil, kendi oturumunda (setsid) ayri birer surec olarak
kosuyor: GUI kapansa, cokse, kullanici baska bir seye gecse bile is devam
eder ve tekrar acildiginda kuyrukta kaldigi yerden gorunur.

Her isin diskte bir dizini var:

    ~/.molstudio/jobs/<job_id>/
        job.json   -- ne oldugu, parametreleri, cikti dizini
        run.sh     -- uretilen kabuk script'i (okunabilir, elle de kosar)
        log.txt    -- birlesik stdout+stderr, canli
        status     -- QUEUED | RUNNING | DONE | FAILED <rc> | CANCELLED
        pid        -- surec grubu id'si

Durumu belirleyen tek kaynak 'status' dosyasi; run.sh bir trap ile onu
kendi yaziyor. GUI yalnizca okuyor. Boylece GUI'nin ayakta olup olmamasi
durumu etkilemiyor.

run.sh'in elle de kosabilir olmasi bilerek: bir is dustugunde kullanici
ayni komutu terminalde tekrar edip hatayi yerinde gorebiliyor.
"""
from __future__ import annotations

import json
import os
import signal
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

# Dizin config ile ORTAK: eski ada tasima orada bir kez yapiliyor, burada
# ikinci bir kopya tutmak iki dizinin birbirinden ayrilmasi demekti.
from core.config import CONF_DIR  # noqa: E402

JOBS_DIR = CONF_DIR / "jobs"

QUEUED = "QUEUED"
RUNNING = "RUNNING"
DONE = "DONE"
FAILED = "FAILED"
CANCELLED = "CANCELLED"


@dataclass
class Job:
    job_id: str
    kind: str                      # af3 | mmgbsa | md | docking
    label: str                     # kuyrukta gorunen ad
    workdir: str                   # isin kendi dizini (log, script)
    outdir: str = ""               # sonuclarin yazildigi yer
    params: dict = field(default_factory=dict)
    created: float = 0.0

    # ---- disk ----
    @property
    def dir(self) -> Path:
        return Path(self.workdir)

    @property
    def log_path(self) -> Path:
        return self.dir / "log.txt"

    @property
    def script_path(self) -> Path:
        return self.dir / "run.sh"

    def _read(self, name: str) -> str:
        try:
            return (self.dir / name).read_text().strip()
        except Exception:
            return ""

    def _write(self, name: str, text: str) -> None:
        try:
            (self.dir / name).write_text(text)
        except Exception:
            pass

    # ---- durum ----
    @property
    def pid(self) -> int:
        try:
            return int(self._read("pid"))
        except ValueError:
            return 0

    def _alive(self) -> bool:
        pid = self.pid
        if pid <= 0:
            return False
        return Path(f"/proc/{pid}").exists()

    @property
    def status(self) -> str:
        raw = self._read("status") or QUEUED
        state = raw.split()[0] if raw else QUEUED
        # RUNNING yaziliyken surec yoksa is olmustur: GUI kapaliyken
        # makine yeniden baslamis ya da surec oldurulmus olabilir. Bunu
        # "kosuyor" diye gostermek yanlis olur.
        if state == RUNNING and not self._alive():
            self._write("status", f"{FAILED} surec kayboldu")
            return FAILED
        return state

    @property
    def status_detail(self) -> str:
        raw = self._read("status")
        parts = raw.split(None, 1)
        return parts[1] if len(parts) > 1 else ""

    @property
    def active(self) -> bool:
        return self.status in (QUEUED, RUNNING)

    def elapsed(self) -> float:
        started = self._read("started")
        try:
            t0 = float(started)
        except ValueError:
            return 0.0
        ended = self._read("ended")
        try:
            t1 = float(ended)
        except ValueError:
            t1 = time.time() if self.status == RUNNING else t0
        return max(0.0, t1 - t0)

    def tail(self, lines: int = 400) -> str:
        try:
            with self.log_path.open("r", errors="ignore") as fh:
                return "".join(fh.readlines()[-lines:])
        except Exception:
            return ""

    # ---- yasam dongusu ----
    def start(self) -> None:
        if self.status == RUNNING:
            return
        self._write("status", RUNNING)
        self._write("started", str(time.time()))
        log = self.log_path.open("ab", buffering=0)
        try:
            import subprocess

            proc = subprocess.Popen(
                ["bash", str(self.script_path)],
                cwd=str(self.dir),
                stdout=log,
                stderr=log,
                stdin=subprocess.DEVNULL,
                start_new_session=True,   # setsid: GUI kapaninca olmesin
            )
            self._write("pid", str(proc.pid))
        except Exception as e:
            self._write("status", f"{FAILED} baslatilamadi: {e}")
        finally:
            log.close()

    def cancel(self) -> None:
        pid = self.pid
        if pid > 0:
            # Tum surec grubunu vur: gmx/sander alt surecleri geride kalmasin.
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(pid, sig)
                except Exception:
                    try:
                        os.kill(pid, sig)
                    except Exception:
                        pass
                time.sleep(0.6)
                if not Path(f"/proc/{pid}").exists():
                    break
        self._write("status", CANCELLED)
        self._write("ended", str(time.time()))

    # ---- serilestirme ----
    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "job.json").write_text(
            json.dumps(
                {
                    "job_id": self.job_id,
                    "kind": self.kind,
                    "label": self.label,
                    "workdir": self.workdir,
                    "outdir": self.outdir,
                    "params": self.params,
                    "created": self.created,
                },
                indent=2,
            )
        )

    @staticmethod
    def load(d: Path) -> "Job | None":
        try:
            data = json.loads((d / "job.json").read_text())
            data.setdefault("outdir", "")
            data.setdefault("params", {})
            data.setdefault("created", 0.0)
            data["workdir"] = str(d)   # dizin tasindiysa gercege uy
            return Job(**data)
        except Exception:
            return None


class JobManager:
    """Isleri uretir ve diskten okur. Durumu bellekte tutmaz."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else JOBS_DIR
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self, kind: str, label: str, script, params: dict | None = None,
               outdir: str = "") -> Job:
        """
        script: hazir bir kabuk govdesi, ya da job_dir alip govdeyi dondüren
        bir fonksiyon. Ikincisi sart, cunku AF3/MD script'lerindeki yollar
        isin kendi dizinine gore kuruluyor ve o dizin ancak is yaratildiktan
        sonra belli oluyor.
        """
        job_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{uuid.uuid4().hex[:6]}"
        d = self.root / job_id
        d.mkdir(parents=True, exist_ok=True)
        job = Job(
            job_id=job_id,
            kind=kind,
            label=label,
            workdir=str(d),
            outdir=outdir,
            params=params or {},
            created=time.time(),
        )
        job.save()
        body = script(d) if callable(script) else script
        job.script_path.write_text(_wrap_script(body, d))
        job.script_path.chmod(0o755)
        (d / "status").write_text(QUEUED)
        job.log_path.touch()
        return job

    def all(self) -> list[Job]:
        jobs = []
        for d in self.root.iterdir() if self.root.is_dir() else []:
            if d.is_dir():
                j = Job.load(d)
                if j:
                    jobs.append(j)
        jobs.sort(key=lambda j: j.created, reverse=True)
        return jobs

    def get(self, job_id: str) -> Job | None:
        return Job.load(self.root / job_id)

    def running_count(self, kind: str = "") -> int:
        return sum(1 for j in self.all() if j.status == RUNNING and (not kind or j.kind == kind))

    def purge_finished(self) -> int:
        """Bitmis islerin kaydini sil. Sonuc dizinlerine dokunmaz."""
        import shutil

        n = 0
        for j in self.all():
            if not j.active:
                try:
                    shutil.rmtree(j.dir)
                    n += 1
                except Exception:
                    pass
        return n


def _wrap_script(body: str, d: Path) -> str:
    """
    Govdeyi, durumu kendi bildiren bir kabukla sar.

    'set -o pipefail' var ama 'set -e' yok: adimlarin bir kismi (ornegin
    analiz) dustugunde geri kalani bosa gitmesin diye hatayi script'in
    kendisi ele aliyor. Son durumu exit kodu belirliyor.
    """
    return f"""#!/usr/bin/env bash
# MolStudio tarafindan uretildi. Elle de kosabilirsiniz:
#     bash {d}/run.sh
set -uo pipefail
cd "{d}"

# Durum dosyalarinin yolu MUTLAK. Govde kendi calisma dizinine gecerse
# (MD, MM-GBSA ve hazirlik scriptleri geciyor) goreli yazmak status ve
# ended dosyalarini o dizine birakiyordu; is dizininde status QUEUED/
# RUNNING olarak kaliyor, surec bitince de "surec kayboldu" ile
# BASARISIZ gorunuyordu. Is aslinda basariyla bitmis oluyordu.
_jobdir="{d}"

_finish() {{
  rc=$?
  date +%s > "$_jobdir/ended"
  if [ "${{_cancelled:-0}}" = 1 ]; then
    echo CANCELLED > "$_jobdir/status"
  elif [ $rc -eq 0 ]; then
    echo DONE > "$_jobdir/status"
  else
    echo "FAILED exit $rc" > "$_jobdir/status"
  fi
  echo "[$(date '+%F %T')] bitti, exit=$rc"
  exit $rc
}}
trap _finish EXIT
trap '_cancelled=1' TERM INT

echo "[$(date '+%F %T')] baslıyor: {d}"

# Govde ALT KABUKTA kosuyor. Bir govde kendi EXIT trap'ini kurarsa
# (gecici dizin silmek icin, ki hazirlik scripti oyle yapiyordu)
# bash'te tek EXIT trap'i oldugu icin yukaridaki _finish'i eziyor:
# is bitiyor ama status RUNNING kaliyor ve surec kaybolunca
# BASARISIZ gorunuyor. Alt kabukta govdenin trap'i kendi cikisinda
# calisiyor, _finish ise disarida duruyor.
(
{body}
)
"""
