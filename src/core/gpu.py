import subprocess
import shutil

def _run_nvsmi(cmd):
    try:
        out = subprocess.check_output(cmd, text=True)
        lines = []
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3:
                idx = int(parts[0])
                name = parts[1]
                # "8192 MiB" -> 8192
                mem = int(parts[2].split()[0])
                lines.append({"id": idx, "name": name, "mem": mem})
        return lines
    except Exception:
        return []

def query_gpus():
    # 1) PATH'te nvidia-smi
    if shutil.which("nvidia-smi"):
        res = _run_nvsmi(["nvidia-smi", "--query-gpu=index,name,memory.total", "--format=csv,noheader"])
        if res:
            return res
    # 2) /usr/bin/nvidia-smi deneyelim
    res = _run_nvsmi(["/usr/bin/nvidia-smi", "--query-gpu=index,name,memory.total", "--format=csv,noheader"])
    if res:
        return res
    # 3) fallback
    return [{"id": 0, "name": "GPU bulunamadı (nvidia-smi yok)", "mem": 0}]

