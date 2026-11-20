import re,sys
lines=open(sys.argv[1]).read().split('\n')
for i,l in enumerate(lines):
    for m in re.finditer(r'│\s*([A-Z_]+\[\d+\])\s*│',l):
        col=m.start(); info=[]
        for j in range(i+1,min(i+40,len(lines))):
            seg=lines[j][col:col+37]
            if '└' in seg: break
            t=seg.strip('│ ').strip()
            if t and not t.startswith('---') and 'ExecutionTime' not in t: info.append(t)
        print(m.group(1),' | '.join(info))
