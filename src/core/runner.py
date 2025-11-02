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
    sig_progress = Signal(int, int)  # processed, total

    def __init__(self, params: dict):
        super().__init__()
        self.params = params

    def _run_cmd(self, cmd: Sequence[str]) -> tuple[int, str]:
        """Komutu çalıştır, birleşik stderr+stdout döndür."""
        proc = subprocess.run(list(cmd), text=True, capture_output=True)
        combined = "\n".join(part for part in (proc.stderr, proc.stdout) if part)
        return proc.returncode, combined

    def run(self):
        try:
            bin_path = Path(self.params["vina_cuda_bin"]).expanduser()
            receptor = Path(self.params["receptor"]).expanduser()
            lig_dir = Path(self.params["ligand_dir"]).expanduser()
            center = self.params["center"]
            size = self.params["size"]
            cpu_fallback = bool(self.params.get("cpu_fallback", True))

            out_dir = lig_dir / "_docking_out"
            out_dir.mkdir(exist_ok=True)
            split_dir = out_dir / "_split_models"
            split_dir.mkdir(exist_ok=True)
            poses_root = out_dir / "_poses"
            if poses_root.exists():
                shutil.rmtree(poses_root)
            poses_root.mkdir(exist_ok=True)

            # Ligand listesi (multi-MODEL ise ayır)
            ligands = []
            for p in sorted(lig_dir.iterdir()):
                if _is_valid_ligand_file(p, receptor):
                    ligands.extend(_expand_ligand_to_models(p, split_dir))

            if not ligands:
                self.sig_progress.emit(0, 0)
                self.sig_finished.emit(False, "Ligand klasöründe uygun .pdbqt dosyası bulunamadı (receptor/çıktı dosyaları hariç).")
                return

            success = 0
            failed  = 0
            total = len(ligands)
            processed = 0
            results_buffer: list[tuple[str, float, int, str]] = []  # buffer rows, emit after docking ends
            self.sig_progress.emit(processed, total)

            def collect_results(lig_path: Path, out_pdbqt: Path, aux_text: str | None) -> bool:
                pose_details = _extract_pose_details(out_pdbqt)
                if not pose_details:
                    best_aff, best_pose = _extract_affinity_from_pdbqt(out_pdbqt)
                    if best_aff is None:
                        best_aff = _extract_affinity_from_text(aux_text or "")
                    if best_pose is None:
                        best_pose = _extract_pose_from_text(aux_text or "")
                    if best_aff is None:
                        best_aff = 0.0
                    best_pose = best_pose or 1
                    pose_details = [(best_pose, float(best_aff))]
                if not pose_details:
                    return False
                pose_details.sort(key=lambda x: x[0])

                ligand_pose_dir = poses_root / lig_path.stem
                if ligand_pose_dir.exists():
                    shutil.rmtree(ligand_pose_dir)
                if len(pose_details) > 1:
                    pose_files = _split_pdbqt_models_py(out_pdbqt, ligand_pose_dir)
                    if not pose_files:
                        pose_files = [out_pdbqt]
                else:
                    pose_files = [out_pdbqt]

                fallback_affinity = pose_details[0][1] if pose_details else 0.0
                for idx, pose_file in enumerate(pose_files, start=1):
                    if idx - 1 < len(pose_details):
                        pose_idx, affinity = pose_details[idx - 1]
                    else:
                        pose_idx, affinity = idx, fallback_affinity
                    results_buffer.append((lig_path.name, float(affinity), int(pose_idx), str(pose_file)))
                return True

            vina_path = shutil.which("vina") if cpu_fallback else None

            stage_dir = out_dir / "_batch_ligands"
            if stage_dir.exists():
                shutil.rmtree(stage_dir)
            stage_dir.mkdir(parents=True, exist_ok=True)

            gpu_out_dir = out_dir / "_gpu_raw"
            if gpu_out_dir.exists():
                shutil.rmtree(gpu_out_dir)
            gpu_out_dir.mkdir(parents=True, exist_ok=True)

            staged_info: list[tuple[Path, Path | None]] = []
            for lig in ligands:
                err_txt = out_dir / f"{lig.stem}.stderr.txt"
                if err_txt.exists():
                    try:
                        err_txt.unlink()
                    except Exception:
                        pass
                existing_out = gpu_out_dir / f"{lig.stem}_out.pdbqt"
                if existing_out.exists():
                    try:
                        existing_out.unlink()
                    except Exception:
                        pass
                final_out = out_dir / f"{lig.stem}_out.pdbqt"
                if final_out.exists():
                    try:
                        final_out.unlink()
                    except Exception:
                        pass
                stage_path = stage_dir / lig.name
                if stage_path.exists():
                    try:
                        if stage_path.is_dir():
                            shutil.rmtree(stage_path)
                        else:
                            stage_path.unlink()
                    except Exception:
                        pass
                staged_ok = False
                try:
                    os.symlink(lig, stage_path)
                    staged_ok = True
                except (OSError, NotImplementedError):
                    try:
                        shutil.copy2(lig, stage_path)
                        staged_ok = True
                    except Exception as staging_err:
                        _append_error_log(err_txt, f"{lig.name}: GPU öncesi staging başarısız ({staging_err}). CPU fallback denenecek.")
                staged_info.append((lig, stage_path if staged_ok else None))

            gpu_cmd = [
                str(bin_path),
                "--receptor", str(receptor),
                "--center_x", str(center[0]),
                "--center_y", str(center[1]),
                "--center_z", str(center[2]),
                "--size_x", str(size[0]),
                "--size_y", str(size[1]),
                "--size_z", str(size[2]),
                "--ligand_directory", str(stage_dir),
                "--output_directory", str(gpu_out_dir),
                "--opencl_binary_path", "/home/alican/Vina-GPU-2.1/QuickVina2-GPU-2.1",
                "--thread", "5000",
            ]

            rc, output = self._run_cmd(gpu_cmd)

            if rc != 0 and "Missing thread" in (output or ""):
                gpu_cmd_retry = list(gpu_cmd)
                try:
                    idx = gpu_cmd_retry.index("--thread")
                    gpu_cmd_retry[idx + 1] = "8000"
                except (ValueError, IndexError):
                    gpu_cmd_retry.extend(["--thread", "8000"])
                rc, output = self._run_cmd(gpu_cmd_retry)

            batch_log = out_dir / "gpu_batch.stderr.txt"
            if output:
                try:
                    batch_log.write_text(output)
                except Exception:
                    pass

            missing_for_fallback: list[tuple[Path, Path]] = []

            for lig, staged in staged_info:
                err_txt = out_dir / f"{lig.stem}.stderr.txt"
                if staged is None:
                    missing_for_fallback.append((lig, err_txt))
                    continue

                out_name = f"{Path(staged).stem}_out.pdbqt"
                gpu_out_file = gpu_out_dir / out_name
                final_out = out_dir / out_name

                if gpu_out_file.exists():
                    try:
                        if final_out.exists():
                            final_out.unlink()
                    except Exception:
                        pass
                    try:
                        shutil.move(gpu_out_file, final_out)
                    except Exception:
                        try:
                            shutil.copy2(gpu_out_file, final_out)
                        except Exception:
                            _append_error_log(err_txt, f"{lig.name}: GPU çıktısı taşınamadı.")
                            missing_for_fallback.append((lig, err_txt))
                            continue

                    if collect_results(lig, final_out, output):
                        success += 1
                    else:
                        failed += 1
                        _append_error_log(err_txt, f"{lig.name}: Sonuç dosyası yorumlanamadı.")
                    processed += 1
                    self.sig_progress.emit(processed, total)
                else:
                    missing_for_fallback.append((lig, err_txt))

            if missing_for_fallback and cpu_fallback and not vina_path:
                cpu_fallback = False  # CPU yolu seçili ancak sistemde bulunamadı

            for lig, err_txt in missing_for_fallback:
                out_pdbqt = out_dir / f"{lig.stem}_out.pdbqt"
                if out_pdbqt.exists():
                    try:
                        out_pdbqt.unlink()
                    except Exception:
                        pass

                if cpu_fallback and vina_path:
                    vina_cmd = [
                        vina_path,
                        "--receptor", str(receptor),
                        "--ligand", str(lig),
                        "--center_x", str(center[0]),
                        "--center_y", str(center[1]),
                        "--center_z", str(center[2]),
                        "--size_x", str(size[0]),
                        "--size_y", str(size[1]),
                        "--size_z", str(size[2]),
                        "--out", str(out_pdbqt),
                    ]
                    rc_cpu, cpu_output = self._run_cmd(vina_cmd)
                    if rc_cpu == 0 and out_pdbqt.exists():
                        if collect_results(lig, out_pdbqt, cpu_output):
                            success += 1
                        else:
                            failed += 1
                            _append_error_log(err_txt, f"{lig.name}: CPU sonucu yorumlanamadı.")
                    else:
                        failed += 1
                        msg = (cpu_output or "").strip() or f"Exit code {rc_cpu}"
                        _append_error_log(err_txt, f"{lig.name}: CPU Vina başarısız. {msg}")
                        if cpu_output:
                            try:
                                err_txt.write_text(cpu_output)
                            except Exception:
                                pass
                else:
                    failed += 1
                    if rc != 0 and output:
                        _append_error_log(err_txt, f"{lig.name}: GPU hatası, CPU fallback kapalı. {output.strip()}")
                    else:
                        _append_error_log(err_txt, f"{lig.name}: GPU çıktı dosyası bulunamadı.")

                processed += 1
                self.sig_progress.emit(processed, total)

            try:
                shutil.rmtree(stage_dir)
            except Exception:
                pass
            try:
                shutil.rmtree(gpu_out_dir)
            except Exception:
                pass

            for lig_name, affinity, pose_idx, pose_path in results_buffer:
                self.sig_result_row.emit(lig_name, affinity, pose_idx, pose_path)


            # **Erken başarı mesajı yok**: bittiğinde özet ver
            if success == 0:
                self.sig_finished.emit(False, "Hiçbir docking başarıyla tamamlanamadı. Ayrıntı için *_stderr.txt dosyalarına bakınız.")
            else:
                summary = f"Docking tamamlandı. Başarılı: {success}, Başarısız: {failed}"
                if rc != 0:
                    summary += f"\nGPU komutu hata kodu: {rc}. Ayrıntı için gpu_batch.stderr.txt dosyasını inceleyin."
                self.sig_finished.emit(True, summary)

        except Exception as e:
            try:
                if "processed" in locals() and "total" in locals():
                    self.sig_progress.emit(processed, total)
            except Exception:
                pass
            self.sig_finished.emit(False, f"Hata: {e}")

# ---------- Koşucu ----------

class DockRunner(QObject):
    sig_result_row = Signal(str, float, int, str)
    sig_finished = Signal(bool, str)
    sig_progress = Signal(int, int)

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
        self._thread.started.connect(self._worker.run)
        self._thread.start()

    def _on_finished(self, ok: bool, msg: str):
        try:
            self.sig_finished.emit(ok, msg)
        finally:
            if self._thread:
                self._thread.quit()
                self._thread.wait(2000)
                self._thread = None
                self._worker = None
