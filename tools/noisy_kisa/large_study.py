"""Reproduce the 18-arm screen and all supporting measurements from the repository root."""
from pathlib import Path
import sys
from time import perf_counter
import subprocess

from goal_banks import ROOT,save
from large_baselines import OUT

def main():
    stages=('large_baselines','large_inputs','large_screen','large_compat','large_report')
    times=[]
    for stage in stages:
        start=perf_counter()
        subprocess.run([sys.executable,'-B',str(Path(__file__).with_name(stage+'.py'))],cwd=ROOT,check=True)
        times.append(dict(stage=stage,wall_seconds=perf_counter()-start))
        save(OUT/'timings.csv',times)

if __name__=='__main__': main()
