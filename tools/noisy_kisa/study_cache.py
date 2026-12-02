"""Provenance for recomputable development artifacts in the Windows KISA studies."""
import errno
import json
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from analysis import DBS, NOISE, ROOT
from workflow import BUILD, sha, tool


@contextmanager
def _writer_lock(marker):
    import msvcrt
    # A byte-range lock is released by Windows even if the worker is interrupted.
    with marker.with_suffix(".lock").open("a+b") as lock:
        lock.seek(0)
        while True:
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as error:
                if error.errno != errno.EACCES:
                    raise
                time.sleep(0.25)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def cached_tool(name, settings, inputs, outputs, generate):
    """generate(stage) writes fresh files with the basenames in outputs, all in one directory."""
    marker = outputs[0].with_name(outputs[0].name + ".cache.json")
    marker.parent.mkdir(parents=True, exist_ok=True)
    executable = BUILD / f"noisy_{name}.exe"
    runtimes = sorted(BUILD.glob("*.dll")) if name == "id_train" else [BUILD/"onnxruntime.dll"]
    files = (executable, *runtimes, *inputs)
    with _writer_lock(marker):
        sources = {p.as_posix(): sha(p) for p in files}
        identity = dict(tool=name, settings=settings, sources=sources)
        if marker.is_file():
            try:
                previous = json.loads(marker.read_text(encoding="utf-8"))
            except (UnicodeError, json.JSONDecodeError):
                previous = {}
            if (isinstance(previous, dict) and previous.get("identity") == identity
                    and all(p.is_file() for p in outputs)
                    and previous.get("outputs") == {p.name: sha(p) for p in outputs}):
                return
        with tempfile.TemporaryDirectory(dir=marker.parent) as tmp:
            stage = Path(tmp)
            generate(stage)
            digests = {p.name: sha(stage/p.name) for p in outputs}
            if any(sha(p) != sources[p.as_posix()] for p in files):
                raise ValueError(f"Inputs changed while producing {outputs[0]}")
            receipt = stage / marker.name
            receipt.write_text(json.dumps(dict(identity=identity, outputs=digests), indent=2), encoding="utf-8")
            for p in outputs:
                (stage/p.name).replace(p)
            receipt.replace(marker)


def fvc2002_inputs(mode, seed):
    # The native studies enumerate original names, then open those names in the selected folder.
    originals = Path("data/fvc") / DBS[1]
    names = sorted(p.name for p in originals.iterdir() if p.suffix.lower() in (".tif", ".tiff"))
    if len(names) != 80:
        raise ValueError(f"Expected 80 original FVC2002 images, found {len(names)}")
    folder = ROOT/"images"/f"{mode}-{seed}"/DBS[1] if seed else originals
    manifest = ROOT/f"manifest-{seed}.csv" if seed else Path("log/noisy-kisa/originals.csv")
    return [manifest, *(folder/name for name in names)]


def train_refinement(label, mode, steps, export, masked, dev_seeds):
    work = ROOT / "refinement"
    inputs = [Path("models/release/deepprint_id_b.onnx")]
    # Banks read by id_train::loadData for fold 4, starting with training view 12.
    epochs = (steps + 19) // 20
    stems = ["0-clean"]
    stems.extend(f"5119-draw{i}" for i in range(12, 12 + 3 * epochs))
    stems.extend(f"{s}-{m}" for s in dev_seeds for m in NOISE if m != "mixed")
    for db in DBS:
        banks = work/"masked" if masked and db == DBS[1] else ROOT/"id-study/features"
        inputs.extend(banks/db/(stem+ext) for stem in stems for ext in (".csv", ".f32"))
    outputs = [work/(label+".csv"), work/(label+"-batches.csv")]
    if export:
        outputs.append(work/(label+".onnx"))
    args = [mode, steps, int(export), int(masked)]
    def generate(stage):
        # A new label path also forces the native trainer to export the newly trained ONNX.
        tool("id_train", "refine", (stage/label).resolve().relative_to(work.resolve()), *args)
    cached_tool("id_train", ["refine", *args], inputs, outputs, generate)
    return outputs[0]
