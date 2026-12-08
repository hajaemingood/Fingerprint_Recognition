"""Run the dist-anchored study in order, reusing one experimental CMake build tree."""
from time import perf_counter
import sys
from dist_screen import direction
from dist_run import DB,OUT,parity,read,save
from dist_diagnostics import association,compile_probe,filters,geometry,repair
from dist_final_run import freeze,final

def main():
    start=sys.argv[1] if len(sys.argv)>1 else 'baseline'
    if start=='verify':
        from dist_replay import verify
        verify()
        return
    def direction_evidence():
        filters('direction',DB[1])
        for arm in ('direction','quality'):association(DB[1],arm,'direction')
    def report():
        from dist_report import report as write
        write()
    stages=[('baseline',parity),('direction',direction),('probe',compile_probe),('evidence',direction_evidence),
            ('geometry',geometry),('repair',repair),('freeze',freeze),('final',final),('report',report)]
    first=[n for n,_ in stages].index(start)
    path=OUT/'timings.csv'
    times=read(path) if first and path.exists() else []
    for name,fn in stages[first:]:
        print('stage',name,flush=True)
        t=perf_counter();fn()
        times=[r for r in times if r['stage']!=name]+[dict(stage=name,wall_seconds=perf_counter()-t)]
        save(path,times)

if __name__=='__main__':main()
