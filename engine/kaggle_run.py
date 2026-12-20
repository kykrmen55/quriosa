"""Run a Python job on the owner's free Kaggle GPU and fetch its output files.

    python engine/kaggle_run.py JOB_SCRIPT.py OUT_DIR [--files a.png b.json ...] [--slug name]

Input files are uploaded once as a private Kaggle Dataset (not embedded in the script - a script with
images base64-inlined easily exceeds Kaggle's kernel size limit and the push is rejected with a plain
400 Bad Request). The job script can read them from ./inputs/<filename> - a small prelude copies them
there from /kaggle/input/<slug>-input/ before the job code runs.
Everything the job writes to /kaggle/working is downloaded into OUT_DIR.
Credentials: ~/.kaggle/access_token or env KAGGLE_API_TOKEN (never printed).
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def kaggle(*a, check=True, cwd=None):
    r = subprocess.run(["kaggle", *a], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if check and r.returncode:
        raise RuntimeError(f"kaggle {' '.join(a[:2])} failed ({r.returncode}): {r.stdout[-800:]} {r.stderr[-800:]}")
    return r.stdout


def user():
    out = kaggle("kernels", "list", "--mine", "--page-size", "1", "--csv")
    lines = [l for l in out.splitlines()[1:] if l.strip()]
    return lines[0].split("/")[0] if lines else None


def upload_dataset(files, me, slug):
    """Create or update a private dataset holding `files`, return its id "me/slug-input"."""
    ds_slug = f"{slug}-input"
    with tempfile.TemporaryDirectory() as td:
        for f in files:
            (Path(td) / Path(f).name).write_bytes(Path(f).read_bytes())
        exists = "ok" if kaggle("datasets", "status", f"{me}/{ds_slug}", check=False).strip() else ""
        meta = {"title": ds_slug, "id": f"{me}/{ds_slug}", "licenses": [{"name": "unknown"}]}
        (Path(td) / "dataset-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        if exists:
            print(kaggle("datasets", "version", "-p", td, "-m", "update", "-r", "zip", "--dir-mode", "zip",
                         check=False).strip()[-300:], flush=True)
        else:
            print(kaggle("datasets", "create", "-p", td, "-r", "zip", "--dir-mode", "zip").strip()[-300:], flush=True)
    for _ in range(20):  # new/updated dataset processes asynchronously; wait or the kernel push rejects it
        if kaggle("datasets", "status", f"{me}/{ds_slug}", check=False).strip().lower() == "ready":
            break
        time.sleep(15)
    return f"{me}/{ds_slug}"


def run(job, out_dir, files=(), slug="tiny-explorers-gen", timeout=3 * 3600, gpu=True):
    code = Path(job).read_text(encoding="utf-8")
    me = user() or "kkrmen"
    ds_sources = []
    pre = []
    if files:
        ds_id = upload_dataset(files, me, slug)
        ds_sources = [ds_id]
        pre = ["import os, shutil, time",
               "os.makedirs('inputs', exist_ok=True)",
               # Kaggle mounts an input dataset at /kaggle/input/<slug> on some kernels and at the
               # newer /kaggle/input/datasets/<user>/<slug> on others - and it can still be attaching
               # behind the scenes even once the kernel starts running, so check both and retry.
               f"_CANDS = ['/kaggle/input/{ds_id.split('/')[1]}', '/kaggle/input/datasets/{ds_id}']",
               "_SRC = None",
               "for _i in range(18):",
               "    _SRC = next((c for c in _CANDS if os.path.isdir(c)), None)",
               "    if _SRC: break",
               "    print('waiting for input dataset to attach...'); time.sleep(10)",
               "if _SRC is None: raise FileNotFoundError(f'input dataset never attached, tried {_CANDS}')",
               "for _f in os.listdir(_SRC):",
               "    _s, _d = os.path.join(_SRC, _f), os.path.join('inputs', _f)",
               "    shutil.copytree(_s, _d) if os.path.isdir(_s) else shutil.copy(_s, _d)"]
    with tempfile.TemporaryDirectory() as td:
        (Path(td) / "job.py").write_text("\n".join(pre) + "\n" + code, encoding="utf-8")
        (Path(td) / "kernel-metadata.json").write_text(json.dumps({
            "id": f"{me}/{slug}", "title": slug, "code_file": "job.py", "language": "python", "kernel_type": "script",
            "is_private": True, "enable_gpu": gpu, "enable_internet": True,
            "dataset_sources": ds_sources, "competition_sources": [], "kernel_sources": []}), encoding="utf-8")
        print(kaggle("kernels", "push", "-p", td).strip()[-500:], flush=True)
    t0 = time.time()
    status = ""
    while time.time() - t0 < timeout:
        time.sleep(30)
        status = kaggle("kernels", "status", f"{me}/{slug}", check=False)
        print(f"[{int(time.time() - t0)}s] {status.strip()[-80:]}", flush=True)
        if any(s in status.lower() for s in ("complete", "error", "cancel")):
            break
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    kaggle("kernels", "output", f"{me}/{slug}", "-p", str(out_dir), "-o", check=False)
    try:  # diagnostics: show what the kernel produced and the tail of its log, so an empty result is explainable
        got = sorted(p.name for p in Path(out_dir).rglob("*") if p.is_file())
        print(f"kernel output files: {got[:20]}", flush=True)
        for lg in Path(out_dir).glob("*.log"):
            print("---- kernel log tail ----\n" + lg.read_text(encoding="utf-8", errors="replace")[-2500:], flush=True)
    except Exception as e:
        print(f"(could not show kernel diagnostics: {e!r})", flush=True)
    if "complete" not in status.lower():
        log = Path(out_dir) / f"{slug}.log"
        raise RuntimeError(f"Kaggle job ended: {status.strip()[-200:]} (log: {log if log.exists() else 'none'})")
    return Path(out_dir)


if __name__ == "__main__":
    a = sys.argv[1:]
    files, slug = [], "tiny-explorers-gen"
    if "--slug" in a:
        i = a.index("--slug"); slug = a[i + 1]; del a[i:i + 2]
    if "--files" in a:
        i = a.index("--files"); files = a[i + 1:]; a = a[:i]
    run(a[0], a[1], files, slug)
