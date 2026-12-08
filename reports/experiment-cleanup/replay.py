"""Create or replay an exact binary delta against the retained release backbone."""
import argparse
import gzip
import hashlib
import io
import mmap
import struct
from pathlib import Path

BASE = Path("models/release/deepprint_texminu_512.onnx")
BASE_SHA = "a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb"
BLOCK = 262144

def model_digest(image):
    """Walk PE resource type 10, select the model by its UTF-16 resource name."""
    u16 = lambda off: struct.unpack_from("<H", image, off)[0]
    u32 = lambda off: struct.unpack_from("<I", image, off)[0]
    pe = u32(60)
    opt = pe + 24
    sections = opt + u16(pe + 20)
    def raw(rva):
        for i in range(u16(pe + 6)):
            header = sections + 40*i
            start = u32(header + 12)
            if start <= rva < start + u32(header + 16):
                return rva - start + u32(header + 20)
        raise ValueError("Resource RVA outside sections")
    res = raw(u32(opt + (112 if u16(opt)==0x20b else 96) + 16))
    def entries(offset):
        for index in range(u16(offset+12) + u16(offset+14)):
            n,v = struct.unpack_from("<II", image, offset+16+index*8)
            if n >> 31:
                s = res + (n & 0x7fffffff)
                n = image[s+2:s+2+2*u16(s)].decode("utf-16-le")
            yield n,res+(v & 0x7fffffff)
    for t,group in entries(res):
        if t != 10: continue
        for name,langs in entries(group):
            if name != "DEEPPRINT_EMBEDDING_MODEL": continue
            for _,entry in entries(langs):
                start,size = raw(u32(entry)),u32(entry+4)
                with memoryview(image)[start:start+size] as view:
                    return hashlib.sha256(view).hexdigest()
    raise ValueError("Embedding model missing")

def replay(patch, base, dest=None):
    digest = hashlib.sha256()
    with gzip.open(patch, "rb") as f:
        assert f.read(4)==b"FVC1"
        while opcode := f.read(1):
            a,b = struct.unpack("<QQ",f.read(16))
            if opcode not in (b"C",b"L"): raise ValueError("Unknown opcode")
            for i in range(0,b,1048576):
                size=min(1048576,b-i)
                data=base[a+i:a+i+size] if opcode==b"C" else f.read(size)
                if len(data)!=size: raise ValueError("Incomplete delta")
                digest.update(data)
                if dest is not None: dest.write(data)
    return digest.hexdigest()

def make(path, base, directory):
    with path.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as image:
        digest = hashlib.sha256(image).hexdigest()
        model = model_digest(image) if path.suffix.lower()==".dll" else digest
        patch = directory/(digest+".delta.gz")
        if not patch.exists():
            segments=[]
            shift=0
            end=0
            for off in range(0,len(base)-BLOCK+1,BLOCK):
                hint=off+shift
                sample=base[off:off+BLOCK]
                loc=hint
                if loc<end or image[loc:loc+BLOCK]!=sample:
                    probe=sample[512:576]
                    if len(set(probe))<8: continue
                    radius=8388608 if off%(16*BLOCK)==0 else 32768
                    pos=image.find(probe,max(end,hint-radius),min(len(image),hint+radius+576))
                    loc=pos-512
                    if loc<end or image[loc:loc+BLOCK]!=sample: continue
                if loc>end: segments.append((b"L",end,loc-end))
                if segments and segments[-1][0]==b"C" and segments[-1][1]+segments[-1][2]==off:
                    op,start,size=segments.pop()
                    segments.append((op,start,size+BLOCK))
                else: segments.append((b"C",off,BLOCK))
                end=loc+BLOCK
                shift=loc-off
            if end<len(image): segments.append((b"L",end,len(image)-end))
            with gzip.open(patch,"wb",compresslevel=2) as out_file:
                out_file.write(b"FVC1")
                for op,start,size in segments:
                    out_file.write(op+struct.pack("<QQ",start if op==b"C" else 0,size))
                    if op==b"L":
                        for i in range(0,size,1048576): out_file.write(image[start+i:start+min(size,i+1048576)])
        if replay(patch,base)!=digest: raise ValueError(f"Restoration failed for {path}")
    return digest,model,patch

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    with BASE.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as base:
        if hashlib.sha256(base).hexdigest()!=BASE_SHA: raise ValueError("Unexpected release backbone")
        expected=args.patch.name.split(".")[0]
        if replay(args.patch,base)!=expected: raise ValueError("Invalid patch")
        with args.output.open("xb") as dest:
            if replay(args.patch,base,dest)!=expected: raise ValueError("Output digest mismatch")
