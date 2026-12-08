"""Use the retained candidate configuration in a disposable build directory."""
from inventory import *
import subprocess,tempfile
def main():
    cache=root/'build/fvc-noise-candidate/CMakeCache.txt'
    cmake=root/'build/dependencies/cmake/bin/cmake.exe'
    selected=('FINGERPRINT_','CMAKE_CXX_COMPILER:','CMAKE_MAKE_PROGRAM:','CMAKE_BUILD_TYPE:','BUILD_TESTING:')
    opts=['-D'+line for line in cache.read_text().splitlines() if line.startswith(selected) and '=' in line]
    with tempfile.TemporaryDirectory(prefix='fvc-cleanup-build-') as td:
        with (out/'build-after.log').open('w',encoding='utf-8') as log:
            for args in (['-S',str(root),'-B',td,'-G','MinGW Makefiles',*opts],['--build',td,'--target','IndustryAlgorithm','--parallel','3']):
                subprocess.run([str(cmake),*args],stdout=log,stderr=subprocess.STDOUT,check=True)
        assert (Path(td)/'IndustryAlgorithm.dll').stat().st_size>0
        assert sha(Path(td)/'onnxruntime.dll')==sha(root/'build/fvc-noise-candidate/onnxruntime.dll')
if __name__=='__main__':main()
