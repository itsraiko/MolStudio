from PySide6.QtCore import QObject, Signal, QThread
from pathlib import Path
import os
import subprocess
import shutil
import re
import shlex
from typing import Sequence

# ---------- Yardımcılar ----------

def _is_valid_ligand_file(p: Path, receptor_path: Path) -> bool:
    if not p.is_file():
        return False
    if p.suffix.lower() != ".pdbqt":
        return False
    name = p.name.lower()
    # reseptör ve çıktı dosyalarını dışla
    if receptor_path and p.resolve() == receptor_path.resolve():
        return False
    if "receptor" in name:
        return False
    if name.endswith("_out.pdbqt"):
        return False
    if name.endswith(".pdbqt.pdbqt"):
        return False
    # Temel içerik kontrolü: dosya okunabilir ve ATOM veya HETATM içeriyor mu?
    try:
        with p.open("r", errors="ignore") as f:
            content = f.read(1024)  # İlk 1024 karakteri oku
            if "ATOM" not in content and "HETATM" not in content:
                return False
    except Exception:
        return False
    return True

def _has_multi_model_pdbqt(p: Path) -> bool:
    try:
        cnt = 0
        with p.open("r", errors="ignore") as f:
            for line in f:
                if line.strip().startswith("MODEL"):
                    cnt += 1
                    if cnt > 1:
                        return True
        return False
    except Exception:
        return False

def _split_pdbqt_models_py(input_path: Path, out_dir: Path) -> list[Path]:
    out = []
    out_dir.mkdir(parents=True, exist_ok=True)
    model_idx = 0
    buf = []
    in_model = False
    try:
        with input_path.open("r", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if s.startswith("MODEL"):
                    if buf:
                        model_idx += 1
                        out_p = out_dir / f"{input_path.stem}_model_{model_idx}.pdbqt"
                        out_p.write_text("".join(buf))
                        out.append(out_p)
                        buf = []
                    in_model = True
                    buf.append(line)
                elif s.startswith("ENDMDL"):
                    buf.append(line)
                    model_idx += 1
                    out_p = out_dir / f"{input_path.stem}_model_{model_idx}.pdbqt"
                    out_p.write_text("".join(buf))
                    out.append(out_p)
                    buf = []
                    in_model = False
                else:
                    buf.append(line)
        if buf:
            model_idx += 1
            out_p = out_dir / f"{input_path.stem}_model_{model_idx}.pdbqt"
            txt = "".join(buf)
            if "MODEL" not in txt:
                txt = f"MODEL        {model_idx}\n" + txt + "\nENDMDL\n"
            out_p.write_text(txt)
            out.append(out_p)
    except Exception:
        return out
    return out

def _append_error_log(path: Path, message: str) -> None:
    text = message.rstrip("\n")
    if not text:
        return
    try:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(text)
            fh.write("\n")
    except Exception:
        pass

def _expand_ligand_to_models(p: Path, scratch_dir: Path) -> list[Path]:
    if not _has_multi_model_pdbqt(p):
        return [p]
    # önce vina_split dene
    try:
        out_prefix = (scratch_dir / p.stem).as_posix()
        cmd = f"vina_split --input {shlex.quote(str(p))} --ligand --output_prefix {shlex.quote(out_prefix)}"
        proc = subprocess.run(cmd, shell=True, text=True, capture_output=True)
        if proc.returncode == 0:
            files = sorted(scratch_dir.glob(f"{p.stem}_*.pdbqt"))
            if files:
                return files
    except Exception:
        pass
    # sonra OpenBabel dene
    try:
        # -m çoklu çıkış üretir
        cmd = f"obabel -ipdbqt {shlex.quote(str(p))} -opdbqt -O {shlex.quote((scratch_dir/(p.stem + '_').as_posix() + '.pdbqt'))} -m"
        proc = subprocess.run(cmd, shell=True, text=True, capture_output=True)
        files = sorted(scratch_dir.glob(f"{p.stem}_*.pdbqt"))
        if proc.returncode == 0 and files:
            return files
    except Exception:
        pass
    # son çare: saf Python bölme
    return _split_pdbqt_models_py(p, scratch_dir)


def _extract_affinity_from_pdbqt(path: Path) -> tuple[float | None, int | None]:
    """
    Vina/QuickVina çıktısındaki REMARK satırlarını okuyarak bağlanma skorunu
    ve modele (pose) ait indeksi ayıklar.
    """
    best: tuple[int, float] | None = None
    current_model: int | None = None
    pose_counter = 0
    try:
        with path.open("r", errors="ignore") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue

                if line.upper().startswith("MODEL"):
                    parts = line.split()
                    current_model = None
                    for part in parts[1:]:
                        if part.isdigit():
                            current_model = int(part)
                            pose_counter = current_model
                            break
                    continue

                if "RESULT" not in line.upper():
                    continue

                numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", line)
                if not numbers:
                    continue
                try:
                    affinity = float(numbers[0])
                except ValueError:
                    continue

                if current_model is None:
                    pose_counter += 1
                    pose = pose_counter
                else:
                    pose = current_model

                if best is None or affinity < best[1]:
                    best = (pose, affinity)
                # Sonraki satırlar için model bilgisini sıfırla
                current_model = None
    except Exception:
        pass

    if best:
        return best[1], best[0]
    return None, None

def _extract_pose_details(path: Path) -> list[tuple[int, float]]:
    """
    Çoklu MODEL içeren bir PDBQT dosyasından (pose_index, affinity) listesi çıkar.
    """
    details: list[tuple[int, float]] = []
    current_pose: int | None = None
    pose_counter = 0
    try:
        with path.open("r", errors="ignore") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue
                if line.upper().startswith("MODEL"):
                    digits = [int(part) for part in line.split()[1:] if part.isdigit()]
                    if digits:
                        current_pose = digits[0]
                        pose_counter = current_pose
                    else:
                        pose_counter += 1
                        current_pose = pose_counter
                    continue
                if "VINA RESULT" not in line.upper():
                    continue
                numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", line)
                if not numbers:
                    continue
                try:
                    affinity = float(numbers[0])
                except ValueError:
                    continue
                pose_index = current_pose if current_pose is not None else (len(details) + 1)
                details.append((pose_index, affinity))
                current_pose = None
    except Exception:
        pass
    return details


def _extract_affinity_from_text(text: str) -> float | None:
    """
    AutoDock/QuickVina çıktı metninde görülen 'Affinity:' benzeri ifadelerden
    skor ayıklar.
    """
    if not text:
        return None
    for line in text.splitlines():
        match = re.search(r"Affinity\s*[:=]\s*(-?\d+(?:\.\d+)?)", line, re.IGNORECASE)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                continue
    return None


def _extract_pose_from_text(text: str) -> int | None:
    """Metin log'undan pose numarasını ayıkla."""
    if not text:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split()
        if len(parts) >= 2 and parts[0].isdigit():
            try:
                float(parts[1])
                return int(parts[0])
            except ValueError:
                pass
        match = re.search(r"POSE\s+(\d+)", stripped, re.IGNORECASE)
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                continue
    return None

# ---------- İşçi ----------

class DockWorker(QObject):
    sig_result_row = Signal(str, float, int, str)
    sig_finished = Signal(bool, str)
    sig_progress = Signal(int, int)   # işlenen, toplam
    sig_log = Signal(str)             # canlı çıktı satırı

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    # -- yardımcılar ----------------------------------------------------

    def _log(self, msg: str) -> None:
        self.sig_log.emit(msg.rstrip("\n"))

    def _stream_cmd(self, cmd: Sequence[str], log_file: Path,
                    on_line=None) -> int:
        """
        Komutu çalıştır, çıktısını satır satır hem log dosyasına hem de
        arayüze ver.

        Toplu bir subprocess.run yerine akış kullanmanın nedeni: bir
        kütüphane taraması dakikalarca sürüyor ve bitmeden hiçbir şey
        göstermeyen bir arayüz, çalışmayan bir arayüzden ayırt edilemiyor.
        """
        self._log("$ " + " ".join(shlex.quote(c) for c in cmd))
        try:
            proc = subprocess.Popen(
                list(cmd), text=True, bufsize=1,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
        except FileNotFoundError:
            self._log(f"HATA: çalıştırılabilir dosya bulunamadı: {cmd[0]}")
            return 127
        except Exception as e:
            self._log(f"HATA: başlatılamadı: {e}")
            return 1

        with log_file.open("a", encoding="utf-8", errors="ignore") as fh:
            assert proc.stdout is not None
            for line in proc.stdout:
                fh.write(line)
                stripped = line.rstrip("\n")
                if stripped:
                    self._log(stripped)
                if on_line:
                    on_line(stripped)
                if self._cancel:
                    proc.terminate()
                    self._log("iptal edildi")
                    break
        return proc.wait()

    # -- ana akış -------------------------------------------------------

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.sig_finished.emit(False, f"Hata: {e}")

    def _run(self):
        p = self.params
        bin_path = Path(p["vina_bin"]).expanduser()
        receptor = Path(p["receptor"]).expanduser()
        lig_dir = Path(p["ligand_dir"]).expanduser()
        center = p["center"]
        size = p["size"]

        if not bin_path.is_file():
            self.sig_finished.emit(False, f"vina_aco bulunamadı: {bin_path}")
            return
        if not receptor.is_file():
            self.sig_finished.emit(False, f"Reseptör bulunamadı: {receptor}")
            return

        out_dir = lig_dir / "_docking_out"
        out_dir.mkdir(exist_ok=True)
        split_dir = out_dir / "_split_models"
        split_dir.mkdir(exist_ok=True)
        poses_root = out_dir / "_poses"
        if poses_root.exists():
            shutil.rmtree(poses_root)
        poses_root.mkdir(exist_ok=True)
        run_log = out_dir / "vina_aco.log"
        try:
            run_log.unlink()
        except OSError:
            pass

        # ---- ligand listesi (çoklu MODEL içerenler ayrılır) ----
        ligands: list[Path] = []
        for f in sorted(lig_dir.iterdir()):
            if _is_valid_ligand_file(f, receptor):
                ligands.extend(_expand_ligand_to_models(f, split_dir))

        if not ligands:
            self.sig_progress.emit(0, 0)
            self.sig_finished.emit(
                False,
                "Ligand klasöründe uygun .pdbqt dosyası bulunamadı "
                "(reseptör ve _out dosyaları hariç tutulur).",
            )
            return

        total = len(ligands)
        self.sig_progress.emit(0, total)
        self._log(f"{total} ligand bulundu.")

        # ---- arama kutusu: config dosyası ----
        # Kutuyu komut satırında değil config'te vermek, kullanıcının aynı
        # kutuyu terminalde birebir tekrar edebilmesini sağlıyor.
        box = out_dir / "box.txt"
        box.write_text(
            f"center_x = {center[0]}\n"
            f"center_y = {center[1]}\n"
            f"center_z = {center[2]}\n"
            f"size_x = {size[0]}\n"
            f"size_y = {size[1]}\n"
            f"size_z = {size[2]}\n"
        )

        # ---- ligandları tek bir dizine topla ----
        # Vina-ACO reseptörü bir kez okuyup ızgaraları bir kez kuruyor;
        # bütün ligandları tek çağrıda vermek bu yüzden ligand başına
        # ayrı çağrıdan çok daha hızlı.
        stage_dir = out_dir / "_batch_ligands"
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        stage_dir.mkdir(parents=True, exist_ok=True)

        staged: dict[str, Path] = {}       # çıktı kökü -> özgün ligand
        for lig in ligands:
            stage_path = stage_dir / lig.name
            try:
                os.symlink(lig, stage_path)
            except (OSError, NotImplementedError):
                try:
                    shutil.copy2(lig, stage_path)
                except Exception as e:
                    self._log(f"UYARI: {lig.name} hazırlanamadı ({e})")
                    continue
            staged[stage_path.stem] = lig

        raw_dir = out_dir / "_raw_poses"
        if raw_dir.exists():
            shutil.rmtree(raw_dir)
        raw_dir.mkdir(parents=True, exist_ok=True)

        # ---- komut ----
        search = p.get("search", "aco")
        cmd = [
            str(bin_path),
            "--receptor", str(receptor),
            "--batch", str(stage_dir),
            "--config", str(box),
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

        # İlerleme: vina her ligand için bir "Performing docking" satırı
        # basıyor; sayarak kaçıncı ligandda olduğumuzu biliyoruz.
        state = {"n": 0}

        def on_line(line: str) -> None:
            if "Performing docking" in line:
                state["n"] += 1
                self.sig_progress.emit(min(state["n"], total), total)

        rc = self._stream_cmd(cmd, run_log, on_line)
        if self._cancel:
            self.sig_finished.emit(False, "Docking iptal edildi.")
            return

        # ---- sonuçları topla ----
        results_buffer: list[tuple[str, float, int, str]] = []
        success = 0
        failed = 0

        def collect(lig_path: Path, out_pdbqt: Path, aux_text: str) -> bool:
            pose_details = _extract_pose_details(out_pdbqt)
            if not pose_details:
                best_aff, best_pose = _extract_affinity_from_pdbqt(out_pdbqt)
                if best_aff is None:
                    best_aff = _extract_affinity_from_text(aux_text)
                if best_aff is None:
                    return False
                pose_details = [(best_pose or 1, float(best_aff))]
            pose_details.sort(key=lambda x: x[0])

            ligand_pose_dir = poses_root / lig_path.stem
            if ligand_pose_dir.exists():
                shutil.rmtree(ligand_pose_dir)
            if len(pose_details) > 1:
                pose_files = _split_pdbqt_models_py(out_pdbqt, ligand_pose_dir) or [out_pdbqt]
            else:
                pose_files = [out_pdbqt]

            fallback = pose_details[0][1]
            for idx, pose_file in enumerate(pose_files, start=1):
                if idx - 1 < len(pose_details):
                    pose_idx, affinity = pose_details[idx - 1]
                else:
                    pose_idx, affinity = idx, fallback
                results_buffer.append(
                    (lig_path.name, float(affinity), int(pose_idx), str(pose_file))
                )
            return True

        processed = 0
        for stem, lig in staged.items():
            raw_out = raw_dir / f"{stem}_out.pdbqt"
            final_out = out_dir / f"{stem}_out.pdbqt"
            err_txt = out_dir / f"{stem}.stderr.txt"

            if raw_out.exists():
                try:
                    if final_out.exists():
                        final_out.unlink()
                    shutil.move(str(raw_out), str(final_out))
                except Exception:
                    try:
                        shutil.copy2(raw_out, final_out)
                    except Exception as e:
                        failed += 1
                        _append_error_log(err_txt, f"{lig.name}: çıktı taşınamadı ({e}).")
                        processed += 1
                        continue
                if collect(lig, final_out, ""):
                    success += 1
                else:
                    failed += 1
                    _append_error_log(err_txt, f"{lig.name}: sonuç dosyası yorumlanamadı.")
            else:
                failed += 1
                _append_error_log(
                    err_txt,
                    f"{lig.name}: Vina-ACO çıktı üretmedi. Ayrıntı: {run_log.name}",
                )
            processed += 1

        self.sig_progress.emit(total, total)

        for name, affinity, pose_idx, pose_path in results_buffer:
            self.sig_result_row.emit(name, affinity, pose_idx, pose_path)

        # Ara dizinleri temizle; sonuçlar ve log kalır.
        for d in (stage_dir, raw_dir):
            try:
                shutil.rmtree(d)
            except Exception:
                pass

        if success == 0:
            self.sig_finished.emit(
                False,
                "Hiçbir ligand için sonuç alınamadı.\n"
                f"Çıkış kodu: {rc}. Ayrıntı: {run_log}",
            )
        else:
            msg = f"Docking tamamlandı. Başarılı: {success}, Başarısız: {failed}"
            if rc != 0:
                msg += f"\nvina_aco çıkış kodu: {rc} — bkz. {run_log.name}"
            self.sig_finished.emit(True, msg)


# ---------- Koşucu ----------

class DockRunner(QObject):
    sig_result_row = Signal(str, float, int, str)
    sig_finished = Signal(bool, str)
    sig_progress = Signal(int, int)
    sig_log = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: DockWorker | None = None

    def start_run(self, params: dict):
        if self._thread and self._thread.isRunning():
            return
        self._thread = QThread()
        self._worker = DockWorker(params)
        self._worker.moveToThread(self._thread)
        self._worker.sig_result_row.connect(self.sig_result_row)
        self._worker.sig_finished.connect(self._on_finished)
        self._worker.sig_progress.connect(self.sig_progress)
        self._worker.sig_log.connect(self.sig_log)
        self._thread.started.connect(self._worker.run)
        self._thread.start()

    def cancel(self):
        """Koşan docking'i durdur. İşçi akışın ortasında kendisi bakıyor."""
        if self._worker:
            self._worker.cancel()

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.isRunning())

    def _on_finished(self, ok: bool, msg: str):
        try:
            self.sig_finished.emit(ok, msg)
        finally:
            if self._thread:
                self._thread.quit()
                self._thread.wait(2000)
                self._thread = None
                self._worker = None
