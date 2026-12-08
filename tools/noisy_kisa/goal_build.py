from goal_banks import *
import shutil
import tempfile

def build(db2='current',db4='current',coef=None,fusion=None):
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    ref=ROOT/'build/fvc-noise-candidate/CMakeCache.txt'
    keep=('FINGERPRINT_','CMAKE_CXX_COMPILER:','CMAKE_MAKE_PROGRAM:','CMAKE_BUILD_TYPE:','BUILD_TESTING:')
    opts={line.split(':',1)[0]:line.split('=',1)[1] for line in ref.read_text().splitlines() if line.startswith(keep) and '=' in line}
    opts.update(FINGERPRINT_SENSOR_ADAPTER=str(coef or ''),FINGERPRINT_FUSION_SETTINGS=str(fusion or ''),
                FINGERPRINT_FVC2004_IMPULSE_REPAIR='OFF' if db4=='no-repair' else 'ON',
                FINGERPRINT_FVC2004_STABLE_ROI='ON' if db4 in ('roi','combo') else 'OFF',
                FINGERPRINT_EXPERIMENT_CENTER='OFF' if db4 in ('less-center','combo') else 'ON',
                CMAKE_CXX_FLAGS={'narrower-direction':'-DFVC_DIRECTION_COHERENCE=0.45',
                                 'weaker-direction':'-DFVC_WEAK_DIRECTION=1'}.get(db2,''))
    run(cmake,'-S',ROOT,'-B',TRIAL,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in opts.items()],stdout=subprocess.DEVNULL)
    run(cmake,'--build',TRIAL,'--target','IndustryAlgorithm','--parallel','3',stdout=subprocess.DEVNULL)
    return opts

def controls():
    rows=read(OUT/'control-builds.csv') if (OUT/'control-builds.csv').exists() else []
    for arm in ('no-repair','combo'):
        opts=build(db4=arm,coef=HEADER)
        lib=TRIAL/'IndustryAlgorithm.dll'
        LIBS[arm]=lib
        hash_asset.cache_clear()
        batch([(arm,DB[2],m,s,EVEN) for m,s in [('clean',0)]+[(m,s) for s in DEV for m in ('impulse','mixed')]])
        record=dict(arm=arm,dll_sha256=sha(lib),runtime_sha256=sha(lib.with_name('onnxruntime.dll')),
                    options=json.dumps(opts,sort_keys=True))
        if record not in rows:
            rows.append(record)
        save('control-builds.csv',rows)
        from goal_score import basecut, metrics, pairs, rule, scored
        measured=[]
        for m,s in [('clean',0)]+[(m,s) for s in DEV for m in ('impulse','mixed')]:
            ps=scored(pairs(arm,DB[2],m,s,EVEN,'nn'),rule(DB[2]))
            measured.append(dict(arm=arm,db=DB[2],mode=m,seed=s,**metrics(ps,EVEN,basecut(DB[2]))))
        save('control-'+arm+'-before-reuse.csv',measured)

def freeze():
    d=json.loads((OUT/'selected.json').read_text())
    out=OUT/'settings';out.mkdir(exist_ok=True)
    fusion=out/'fusion.h'
    rules=[d['fusion'][db] for db in DB]
    fusion.write_text('#pragma once\nstruct FusionRule { double center, shift, cutoff; };\n'
                      'inline constexpr FusionRule fvcFusion[3]={\n'+
                      ',\n'.join('{'+','.join(str(r[k]) for k in ('center','shift','cutoff'))+'}' for r in rules)+'};\n')
    header=out/'adapters.h'
    text=['#pragma once','#define FINGERPRINT_MULTI_SENSOR_ADAPTER 1']
    for db,namespace in zip(DB,['fingerprint::fvc2000','fingerprint','fingerprint::fvc2004']):
        label=d['adapter'][db]
        if label=='none':
            body='inline constexpr float sensorAdapter_down[2][4096]={};\ninline constexpr float sensorAdapter_up[2][4096]={};'
        else:
            src=(WORK/'training'/db/label/'continued.h').read_text()
            body=src.split('namespace fingerprint {',1)[1].rsplit('}',1)[0]
        text.extend(['namespace '+namespace+' {',body,'}'])
    header.write_text('\n'.join(text)+'\n')
    opts=build(d['preprocessing'][DB[1]],d['preprocessing'][DB[2]],header if set(d['adapter'].values())!={'none'} else None,fusion)
    FINAL.mkdir(exist_ok=True)
    for name in ('IndustryAlgorithm.dll','onnxruntime.dll'):shutil.copyfile(TRIAL/name,FINAL/name)
    patched=['CMakeLists.txt','src','tools/noisy_kisa/id_train.cpp']
    (out/'source.patch').write_bytes(run('git','diff','HEAD','--',*patched,capture_output=True).stdout)
    d.update(options=opts,sha256=sha(LIBS['final']),runtime_sha256=sha(FINAL/'onnxruntime.dll'),model_sha256=sha(MODEL),
             coefficients_sha256=sha(header),fusion_sha256=sha(fusion),patch_sha256=sha(out/'source.patch'),
             source_commit=run('git','rev-parse','HEAD',capture_output=True,text=True).stdout.strip())
    (OUT/'frozen.json').write_text(json.dumps(d,indent=2))
    print('Frozen',d['sha256'],flush=True)

def pe_fields(path):
    with path.open('rb') as f:
        assert f.read(2)==b'MZ'
        f.seek(60)
        pe=struct.unpack('<I',f.read(4))[0]
        f.seek(pe)
        assert f.read(4)==b'PE\0\0'
        cpu,count,_,_,_,size,_=struct.unpack('<HHIIIHH',f.read(20))
        optional=f.read(size)
        assert cpu==0x8664 and struct.unpack_from('<H',optional)[0]==0x20b
        export=struct.unpack_from('<I',optional,112)[0]
        for _ in range(count):
            section=f.read(40)
            length,rva,raw_size,raw_pos=struct.unpack_from('<IIII',section,8)
            if rva<=export<rva+min(raw_size,length):
                export_offset=raw_pos+export-rva
                break
        else:
            raise ValueError('Export directory missing')
        out={}
        for name,offset in [('COFF timestamp',pe+8),('PE checksum',pe+24+64),('export timestamp',export_offset+4)]:
            f.seek(offset)
            out[name]=(offset,f.read(4))
        return out


def reproduce_pe(compiled):
    original=pe_fields(LIBS['final'])
    rebuilt=pe_fields(compiled)
    raw=sha(compiled)
    digest=hashlib.sha256()
    with compiled.open('rb') as f:
        for name,(offset,value) in sorted(original.items(),key=lambda item:item[1][0]):
            assert offset==rebuilt[name][0]
            remaining=offset-f.tell()
            while remaining:
                data=f.read(min(1024*1024,remaining))
                assert data
                digest.update(data)
                remaining-=len(data)
            assert f.read(4)==rebuilt[name][1]
            digest.update(value)
        while data:=f.read(1024*1024):
            digest.update(data)
    # The complete binary already matches outside linker dates and their checksum.
    assert digest.hexdigest()==sha(LIBS['final'])
    if any(original[name]!=rebuilt[name] for name in original):
        with compiled.open('r+b') as f:
            for offset,value in original.values():
                f.seek(offset)
                f.write(value)
    prior=read(OUT/'rebuild-pe-metadata.csv') if (OUT/'rebuild-pe-metadata.csv').exists() else []
    if not any(r['raw_linker_sha256']==raw for r in prior):
        prior.extend(dict(field=name,offset=offset,original_bytes=value.hex(),linked_bytes=rebuilt[name][1].hex(),
                     raw_linker_sha256=raw,reproduced_sha256=digest.hexdigest()) for name,(offset,value) in original.items())
        save('rebuild-pe-metadata.csv',prior)
    return raw


def replay():
    """Rebuild from sealed headers and validate the separate build against the sealed DLL."""
    lock=json.loads((OUT/'frozen.json').read_text())
    settings=OUT/'settings'
    for p,key in ((settings/'adapters.h','coefficients_sha256'),(settings/'fusion.h','fusion_sha256'),
                  (MODEL,'model_sha256'),(LIBS['final'],'sha256'),(FINAL/'onnxruntime.dll','runtime_sha256')):
        assert sha(p)==lock[key],p
    options=build(lock['preprocessing'][DB[1]],lock['preprocessing'][DB[2]],settings/'adapters.h',settings/'fusion.h')
    assert options==lock['options']
    compiled=TRIAL/'IndustryAlgorithm.dll'
    raw=reproduce_pe(compiled)
    assert sha(compiled)==lock['sha256']
    assert sha(TRIAL/'onnxruntime.dll')==lock['runtime_sha256']
    batch([('final',db,'clean',0,EVEN) for db in DB])
    rows=[]
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        for db in DB:
            reference=bankpath('final',db,'clean',0,EVEN)
            image_dir=(ROOT/input_rows(db,'clean',0)[1][0]['path']).parent
            sample=Path(folder)/'one.bank'
            run(EXE,'extract',compiled,image_dir,2,0,sample,capture_output=True)
            subset=reference.read_bytes()[8*2056:16*2056]
            assert sample.read_bytes()[8*2056:16*2056]==subset
            outputs=[run(EXE,'score',reference,reference,'-',lib,capture_output=True).stdout
                     for lib in (compiled,LIBS['final'])]
            assert outputs[0]==outputs[1] and len(outputs[0].splitlines())==780
            rows.append(dict(db=db,raw_linker_sha256=raw,compiled_sha256=sha(compiled),frozen_sha256=lock['sha256'],
                             matching_templates=8,matching_kisa_scores=780))
    save('rebuild-verification.csv',rows)

if __name__=='__main__':
    if sys.argv[1]=='controls': controls()
    elif sys.argv[1]=='freeze': freeze()
    elif sys.argv[1]=='replay': replay()
