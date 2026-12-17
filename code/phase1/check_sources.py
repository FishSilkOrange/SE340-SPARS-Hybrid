"""Compare the stock inputs in code/experiment to the pinned clean checkout."""
import hashlib
from pathlib import Path
import subprocess
import sys

code = Path(__file__).resolve().parent.parent
src = code / 'upstream'
ref = '2127ad480d0466d1289c1386c6cf1eb761a85c37'
expected = subprocess.check_output(['git','-C',src,'rev-parse','HEAD'],text=True).strip()
if expected!=ref or subprocess.check_output(['git','-C',src,'status','--porcelain']):
    sys.exit('Upstream HEAD or worktree differs')
skip={'.gradle','.idea','.cxx','local.properties','build'}

def files(folder):
    return {path.relative_to(folder) for path in folder.rglob('*')
            if path.is_file() and not skip.intersection(path.relative_to(folder).parts)}

a,b=src/'Spars',code/'experiment'/'Spars'
paths=files(a)
if paths!=files(b):
    sys.exit(f'Unexpected or missing files: {paths^files(b)}')
digest=hashlib.sha256()
for rel in sorted(paths):
    raw=(a/rel).read_bytes()
    if raw!=(b/rel).read_bytes():
        sys.exit(f'Content changed: {rel}')
    digest.update((rel.as_posix()+'\0').encode()+hashlib.sha256(raw).digest())
print(f'Upstream verified: {ref}')
print(f'Identical build inputs: {len(paths)} files')
print('Excluded components:', ', '.join(sorted(skip)))
print('Tree SHA-256:',digest.hexdigest())
