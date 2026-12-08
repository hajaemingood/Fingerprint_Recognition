from inventory import *
from replay import BASE, BASE_SHA, make
import mmap

def main():
    patches = out/"deltas"
    patches.mkdir(exist_ok=True)
    paths = [d/"IndustryAlgorithm.dll" for d in sorted((k/"dll").iterdir()) if d.is_dir() and d.name not in keep]
    assert len(paths)==38
    paths.extend(p for p in sorted((k/"training").glob("*.onnx")) if p.name!="4-independent.onnx")
    paths.extend(sorted((k/"fvc2002-clean-tuning").rglob("*.onnx")))
    records=[]
    with BASE.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as base:
        assert hashlib.sha256(base).hexdigest()==BASE_SHA
        for path in paths:
            digest,model,patch=make(path,base,patches)
            records.append(dict(path=path.relative_to(root).as_posix(),sha256=digest,embedded_or_model_sha256=model,
                                delta=patch.relative_to(root).as_posix(),delta_bytes=patch.stat().st_size,
                                verified_replay_sha256=digest))
            put(out/"binary-replay.csv",records)
            print(path.name,path.parent.name,patch.stat().st_size,flush=True)
if __name__=="__main__":main()
