"""Standalone ZIP worker. Communicates with Projects over stdin/stdout."""
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import zipfile


def pack(root, target, notes):
    root = root.resolve(strict=True)
    if not root.is_dir() or target.resolve().is_relative_to(root):
        raise ValueError("Choose a destination outside the project folder.")
    if target.exists():
        raise FileExistsError(target)
    metadata = json.dumps({"version": 1, "notes": notes}, ensure_ascii=False).encode()
    if len(metadata) > 16 * 1024**2:
        raise ValueError("Project metadata too large")
    skipped: list[str] = []
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staging = Path(temp) / "archive.zip"
        with zipfile.ZipFile(staging, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            archive.writestr("molstudio.json", metadata)

            def walk(folder):
                for entry in sorted(folder.iterdir()):
                    key = entry.relative_to(root).as_posix()
                    if "\\" in key or ":" in key:
                        raise ValueError(key)
                    if entry.is_symlink():
                        # Docking ciktisi ligandlari _batch_ligands/ altina
                        # sembolik bagla diziyor (runner.py). Dosyaya giden
                        # bagi icerigiyle yaziyoruz; dizine gideni atliyoruz,
                        # yoksa dongu ya da proje disi agaclar iceri girer.
                        try:
                            kind = entry.stat()
                        except OSError:
                            skipped.append(key + " (broken link)")
                            continue
                        if not stat.S_ISREG(kind.st_mode):
                            skipped.append(key + " (link to folder)")
                            continue
                        archive.write(entry, "files/" + key)
                        continue
                    if entry.is_dir():
                        archive.write(entry, "files/" + key)
                        walk(entry)
                    elif entry.is_file():
                        archive.write(entry, "files/" + key)
                    else:
                        skipped.append(key + " (special file)")
            walk(root)
        _move_into_place(staging, target)
    result = {"archive": str(target)}
    if skipped:
        result["skipped"] = skipped
    return result


def _move_into_place(staging, target):
    """
    Hazirlanan zip'i hedefe tasi.

    os.link tercih ediliyor: hedef bu arada olustuysa hata verip ustune
    yazmiyor. Ama sabit bag her dosya sisteminde yok (FAT/exFAT bellek,
    bazi ag paylasimlari); orada os.replace ile tasiyoruz.
    """
    try:
        os.link(staging, target)
        return
    except FileExistsError:
        raise
    except OSError:
        pass
    if target.exists():
        raise FileExistsError(target)
    os.replace(staging, target)


def restore(source, parent):
    with zipfile.ZipFile(source) as archive:
        info = archive.getinfo("molstudio.json")
        if info.file_size > 16 * 1024**2:
            raise ValueError("Project metadata too large")
        meta = json.loads(archive.read(info))
        if meta.get("version") != 1 or not isinstance(meta.get("notes"), str):
            raise ValueError("Invalid MolStudio archive")
        if sum(i.file_size for i in archive.infolist()) > shutil.disk_usage(parent).free:
            raise ValueError("Insufficient disk space")
        root = Path(tempfile.mkdtemp(prefix=source.stem + "-", dir=parent))
        try:
            for item in archive.infolist():
                if item.filename == "molstudio.json":
                    continue
                parts = item.filename.rstrip("/").split("/")
                if (len(parts) < 2 or parts[0] != "files" or "\\" in item.filename
                        or any(p in ("", ".", "..") or ":" in p for p in parts)):
                    raise ValueError("Invalid archive path")
                path = root.joinpath(*parts[1:])
                if item.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as src, path.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    if item.external_attr >> 16 & 0o100:
                        path.chmod(0o700)
            return {"folder": str(root), "notes": meta["notes"]}
        except Exception:
            shutil.rmtree(root)
            raise


if __name__ == "__main__":
    try:
        mode, source, destination = sys.argv[1:]
        args = Path(source), Path(destination)
        result = pack(*args, json.load(sys.stdin)) if mode == "pack" else restore(*args)
        print(json.dumps(result))
    except Exception as error:
        sys.exit(str(error))
