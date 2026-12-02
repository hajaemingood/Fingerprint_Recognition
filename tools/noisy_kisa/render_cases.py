"""Render clean/noisy pixels from selected development errors. Large image material stays local."""
from pathlib import Path
import struct
import os
import subprocess
import zlib
from html import escape
from analysis import DBS,ROOT,REPORT,read


def pgm(path):
    with path.open("rb") as f:
        assert f.readline().strip()==b"P5"
        w,h=map(int,f.readline().split())
        assert f.readline().strip()==b"255"
        data=f.read()
        assert len(data)==w*h
        return w,h,data


def png(path,w,h,data):
    def chunk(name,value):
        crc=zlib.crc32(name+value)
        return struct.pack(">I",len(value))+name+value+struct.pack(">I",crc)
    scan=b"".join(b"\0"+data[i*w:(i+1)*w] for i in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,0,0,0,0))+
                     chunk(b"IDAT",zlib.compress(scan,6))+chunk(b"IEND",b""))


def render():
    db=DBS[1];source=ROOT/"geometry"/db;dest=source/"review";dest.mkdir(exist_ok=True)
    content=['<!doctype html><meta charset="utf-8"><title>FVC2002 paired images</title>',
             '<style>body{font:16px system-ui;max-width:1050px;margin:2em auto} th,td{padding:3px;text-align:left} img{width:175px;height:150px;object-fit:contain;background:white} table{border-collapse:collapse}</style>',
             '<h1>FVC2002 개발 촬영본 비교</h1><p>각 쌍의 등록 영상과 비교 영상을 같은 위치에서 원본과 대조했다. 점수와 임계값은 0~1000 정수다.</p>']
    for case in read(REPORT/"fvc2002-error-cases.csv"):
        if case["condition"] not in ("g40","impulse"):continue
        mode=case["condition"];name=case["case"]
        content.append(f'<h2>{escape(mode)} · {escape(name)} · {case["i"]} / {case["j"]}</h2><p>{case["clean"]} → {case["noisy"]}, 판정 임계값 {case["threshold"]}, 같은 범주 {case["group_count"]}쌍.</p>')
        content.append('<table><tr><th>촬영</th><th>원래 해상도</th><th>299×299</th><th>ONNX 전경</th><th>ONNX 이진화</th></tr>')
        snapshots=[]
        for identity in (case["i"],case["j"]):
            for condition in ("clean",mode):
                prefix=f"{condition}-{identity}"
                raw=(Path("data/fvc") if condition=="clean" else ROOT/"images"/f"{condition}-2203")/db/f"{identity}.tif"
                raw_pgm=dest/f"{prefix}-raw.pgm"
                if not raw_pgm.exists():subprocess.run([os.environ.get("KISA_STUDY_CAPTURE",str(ROOT/"research/noisy_capture.exe")),"pgm",str(raw),str(raw_pgm)],check=True)
                sources=[raw_pgm]+[source/f"{prefix}-{kind}.pgm" for kind in ("input","mask","binary")]
                tags=[]
                for f in sources:
                    pic=dest/(f.stem+".png");dims=pgm(f)
                    if not pic.exists():png(pic,*dims)
                    tags.append(f'<td><img src="{pic.name}"></td>')
                    snapshots.append(dims)
                content.append(f'<tr><th>{identity}<br>{condition}</th>'+''.join(tags)+'</tr>')
        content.append('</table>')
        # The identical row/column ordering is also available as a single PNG for inspection.
        side=160;canvas=bytearray([255])*(side*4*side*4)
        for k,(w,h,pixels) in enumerate(snapshots):
            scale=min((side-4)/w,(side-4)/h);nw,nh=round(w*scale),round(h*scale)
            left=(k%4)*side+(side-nw)//2;top=(k//4)*side+(side-nh)//2
            for y in range(nh):
                pos=(top+y)*side*4+left;sy=min(h-1,int(y/scale))
                canvas[pos:pos+nw]=bytes(pixels[sy*w+min(w-1,int(x/scale))] for x in range(nw))
        png(dest/f"{mode}-{name}.png",side*4,side*4,canvas)
    (dest/"index.html").write_text('\n'.join(content),encoding="utf8")


if __name__=="__main__":render()
