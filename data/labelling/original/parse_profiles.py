import re, json
md = open('profiles.md').read()
# cut off maturity/weak sections
blocks = re.split(r'\n### ', md)
profiles = {}
for b in blocks[1:]:
    title = b.split('\n',1)[0]
    pid = re.match(r'(P\d+)', title).group(1)
    lines = b.split('\n')
    comp_line = next(l for l in lines if l.startswith('**Components:**'))
    comps = []
    for part in comp_line.replace('**Components:**','').split(' · '):
        m = re.match(r'\s*(C\d+\.\d+) ([\w ]+?): (.*?) \(([^)]*)\)\.?\s*$', part.strip())
        if not m: raise SystemExit(f'bad comp {pid}: {part}')
        cid, kind, desc, refs = m.groups()
        # expand refs like Q6.2–Q6.4
        ids = []
        for r in re.split(r',\s*', refs):
            r = r.strip()
            mm = re.match(r'Q(\d+)\.(\d+)[–-]Q\d+\.(\d+)', r)
            if mm:
                p,a,z = mm.groups(); ids += [f'Q{p}.{i}' for i in range(int(a), int(z)+1)]
            elif re.match(r'Q\d+\.(\d+|S\d)$', r): ids.append(r)
        comps.append(dict(id=cid, kind=kind.strip(), description=desc, passage_ids=ids))
    passages = {}
    for l in lines:
        m = re.match(r'- (Q\d+\.(?:\d+|S\d))( \(synthetic[^)]*\))? "(.*)"\s*$', l)
        if m:
            passages[m.group(1)] = dict(text=m.group(3), provenance='synthetic' if m.group(2) else 'public')
    known = next((l for l in lines if l.startswith('**Known:**')), '')
    summary = lines[3] if len(lines) > 3 else ''
    profiles[pid] = dict(id=pid, title=title, summary=summary, known=known, components=comps, passages=passages)
for pid,p in profiles.items():
    for c in p['components']:
        miss = [i for i in c['passage_ids'] if i not in p['passages']]
        if miss: print('MISSING', pid, c['id'], miss)
json.dump(profiles, open('profiles_6_31.json','w'), indent=1, ensure_ascii=False)
print(len(profiles), sum(len(p['components']) for p in profiles.values()))
print(profiles['P6']['summary'][:100]); print(profiles['P6']['passages'].get('Q6.S1'))
