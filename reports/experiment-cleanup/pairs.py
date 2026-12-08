from inventory import *
from zipfile import ZipFile, ZIP_DEFLATED
import io

def describe(data):
    if b'"' in data:
        with io.TextIOWrapper(io.BytesIO(data),encoding='latin-1',newline='') as stream:
            count=sum(1 for _ in csv.reader(stream))
    else:
        count=data.count(b'\n')+int(bool(data) and not data.endswith(b'\n'))
    return hashlib.sha256(data).hexdigest(),max(0,count-1)

def main():
    paths=[]
    for folder in (exp,root/'log'):
        for p in walk(folder):
            if p.suffix=='.pairs':
                paths.append(p)
            elif p.suffix=='.csv':
                with p.open('rb') as f: header=f.readline(8192).lower()
                if 'pair' in p.stem.lower() or any(s in header for s in (b'i,j,',b'shot_a,',b'shot1,',b'shot_i,',b'enroll_path,',b'enroll_file,',b'gallery_path,')):paths.append(p)
    paths.extend(out.glob('before-*.pairs'))
    archive=out/'pair-scores.zip'
    records=[]
    with ZipFile(archive,'w',ZIP_DEFLATED,compresslevel=3) as z:
        for p in sorted(paths):
            name=p.relative_to(root).as_posix()
            data=p.read_bytes()
            h,n=describe(data)
            z.writestr(name,data)
            records.append(dict(path=name,bytes=len(data),source_sha256=h,source_data_rows=n))
    with ZipFile(archive) as z:
        assert len(z.namelist())==len(records)
        for r in records:
            h,n=describe(z.read(r['path']))
            assert (h,n)==(r['source_sha256'],r['source_data_rows'])
            r.update(archive_sha256=h,archive_data_rows=n)
    put(out/'pair-archive-index.csv',records)
    print(len(records),sum(r['source_data_rows'] for r in records),archive.stat().st_size)
if __name__=='__main__':main()
