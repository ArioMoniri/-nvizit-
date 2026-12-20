import sys,re
# resolve all conflict hunks in a file: ours then theirs
for p in sys.argv[1:]:
    s=open(p,encoding='utf-8').read()
    out=[];mode=None
    for line in s.splitlines(keepends=True):
        if line.startswith('<<<<<<< '): mode='o';continue
        if line.startswith('||||||| ') and mode: mode='b';continue
        if line.startswith('=======') and mode: mode='t';continue
        if line.startswith('>>>>>>> ') and mode: mode=None;continue
        if mode=='b': continue
        out.append(line)
    open(p,'w',encoding='utf-8').write(''.join(out))
