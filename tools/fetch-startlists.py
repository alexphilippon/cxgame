#!/usr/bin/env python3
"""Télécharge les start lists listées dans data/startlist-sources.json (course -> URL du PDF), les convertit en « dossard|NOM Prénom|pays »
et les enregistre avec tools/startlist.js. Ne remplace jamais une start list si la lecture du PDF paraît douteuse. Ne touche pas aux courses déjà courues."""
import json, re, subprocess, sys, urllib.request, datetime, os
UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36'}
NAT = set('BEL NED FRA GBR GER ITA IRL USA UKR CZE LUX NOR DEN SUI ESP CAN AUS POL AUT SWE FIN HUN SVK SLO JPN NZL BRA COL MEX ARG RSA ISR POR LAT EST LTU DEU CHE GRE CRO ROU BUL TUR KOR CHN'.split())
today = datetime.date.today().isoformat()
src = json.load(open('data/startlist-sources.json'))
sys.path.insert(0, 'tools')
os.makedirs('data/raw/startlists', exist_ok=True)
def _natbyname():
    try:
        d = json.load(open('data/startlists.json'))['races']
        return {x['name'].upper(): x['nat'] for v in d.values() for x in v['start'] if x.get('nat') and x.get('name')}
    except Exception:
        return {}
NATBYNAME = _natbyname()
def parse(text):
    rows = []
    for l in text.splitlines():
        f = [x.strip() for x in re.split(r'\s{2,}', l.strip()) if x.strip()]
        if not f or not re.fullmatch(r'\d{1,3}', f[0]): continue
        nat = next((x for x in f[1:] if re.fullmatch(r'[A-Z]{3}', x) and x in NAT), None)
        if not nat:   # « NED CLUB » collés quand la colonne Nat n'est séparée du club que par une espace
            m = re.search(r'\b\d{9,11}\s+([A-Z]{3})\b', l)
            if m and m.group(1) in NAT: nat = m.group(1)
        name = next((x for x in f[1:] if re.search(r'[a-zà-ÿ]', x) and re.search(r'[A-ZÀ-Ý]{2}', x) and not re.fullmatch(r'[A-Z]{3}', x)), None)
        if name: name = re.sub(r'\s*\b\d{9,11}\b\s*', ' ', name).strip()   # identifiant UCI parfois collé au nom
        if name and not nat and any(re.fullmatch(r'(?i)(men|women)\s+elite', x) for x in f[1:]): nat = '-'   # liste sans colonne nationalité (Beringen) : nat inconnue
        if name and nat: rows.append((int(f[0]), name, nat))
    return rows
CNAT = {'Belgium':'BEL','Czechia':'CZE','Czech Republic':'CZE','Estonia':'EST','France':'FRA','Germany':'GER','Great Britain':'GBR','Italy':'ITA','Luxembourg':'LUX','Netherlands':'NED','Norway':'NOR','Portugal':'POR','Spain':'ESP','Switzerland':'SUI','Ireland':'IRL','Denmark':'DEN','Austria':'AUT','Poland':'POL','Sweden':'SWE','Finland':'FIN','Hungary':'HUN','Slovakia':'SVK','Slovenia':'SLO','Ukraine':'UKR','Latvia':'LAT','Lithuania':'LTU','Greece':'GRE','Croatia':'CRO','Romania':'ROU','Bulgaria':'BUL','Turkey':'TUR','Türkiye':'TUR','Israel':'ISR','Serbia':'SRB','Iceland':'ISL','Moldova':'MDA','North Macedonia':'MKD','Macedonia':'MKD','Kosovo':'KOS'}
def parse_uec(text):
    # Start list officielle UEC (ChronoRace) : « Nr  NOM Prénom  NAT  YOB  UCI », souvent sur deux colonnes côte à côte. Le rang UCI peut manquer.
    rows = []
    for l in text.splitlines():
        for m in re.finditer(r'(?<!\d)(\d{1,3})\s+([^\d]+?)\s+([A-Z]{3})\s+(\d{4})(?:[ ]{1,15}(\d{1,3})(?=\s{3,}|\s*$))?', l):
            rows.append((int(m.group(1)), re.sub(r'\s+', ' ', m.group(2).strip()), m.group(3), m.group(5) or ''))
    return rows
def parse_wc(text):
    # Start list Coupe du monde (ChronoRace, deux colonnes) : flux « [rang] dossard [marqueurs] NOM Prénom / club … NAT YOB [rang] ». On coupe à chaque « NAT YOB ».
    text = text.split('Legend:')[0]
    text = '\n'.join(l for l in text.splitlines() if not re.search(r'Name / Team|^(Entries|Report created|Timing and results|Start time|CYCLO-CROSS|FRI )|^(Men|Women) Elite$', l.strip()))
    rows = []; pos = 0
    for m in re.finditer(r'\b([A-Z]{3})\s+(?:19|20)\d\d\b', text):
        chunk = text[pos:m.start()]; pos = m.end()
        if m.group(1) not in NAT: continue
        toks = []; name = None
        for l in chunk.splitlines():
            l = l.strip()
            while True:
                l2 = re.sub(r'^(\d{1,3})\b\s*', lambda mm: (toks.append(mm.group(1)), '')[1], l)
                l2 = re.sub(r'^(?:WCh|NCh|CCh|WCL|S-|N|\*)(?=\s|$)\s*', '', l2)
                if l2 == l: break
                l = l2
            if l: name = l; break
        if not name or not toks: continue
        rows.append((int(toks[-1]), re.sub(r'\s+', ' ', name), m.group(1)))
    return rows
def parse_entry(text):
    # « NOM Prénom  UCI ID(11 chiffres)  Nation (nom anglais) » ; pas de dossard
    rows = []
    for l in text.splitlines():
        m = re.match(r'^\s*(.+?)\s+(\d{11})\s+(.+?)\s*$', l)
        if m: rows.append((re.sub(r'\s+', ' ', m.group(1).strip()), CNAT.get(m.group(3).strip(), '')))
    return rows
rc = 0
for rid, url in src.items():
    entry = isinstance(url, dict) and bool(url.get('entry')); uec = isinstance(url, dict) and bool(url.get('uec')); wc = isinstance(url, dict) and bool(url.get('wc'))
    if isinstance(url, dict): url = url['url']
    ev = rid.split('-')[0]
    date = subprocess.run(['node', '-e', f"console.log(require('./js/data.js').RACES['{rid}'].date)"], capture_output=True, text=True).stdout.strip()
    if date and date < today: print(rid, ': course passée, ignorée'); continue
    try:
        b = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        if b[:4] != b'%PDF': raise Exception('pas un PDF')
    except Exception as e:
        print(rid, ': téléchargement impossible', e); continue
    open(f'data/raw/startlists/{rid}.pdf', 'wb').write(b)
    txt = subprocess.run(['pdftotext', '-layout', f'data/raw/startlists/{rid}.pdf', '-'], capture_output=True, text=True).stdout
    open(f'data/raw/startlists/{rid}.txt', 'w').write(txt)
    if entry:
        cur = json.load(open('data/startlists.json')).get('races', {}).get(rid) if os.path.exists('data/startlists.json') else None
        if cur and not cur.get('entry'): print(rid, ': start list officielle déjà présente, entry list ignorée'); continue
        er = parse_entry(txt)
        if len(er) < 5 or len({a for a, _ in er}) != len(er): print(rid, ': entry list douteuse (', len(er), 'lignes )'); rc = 1; continue
        open(f'/tmp/sl-{rid}.txt', 'w').write('\n'.join(f'|{a}|{b_}' for a, b_ in er) + '\n')
        r = subprocess.run(['node', 'tools/startlist.js', rid, f'/tmp/sl-{rid}.txt', '--source', url, '--entry'], capture_output=True, text=True)
        print(r.stdout.strip(), r.stderr.strip()); rc = rc or r.returncode; continue
    if wc:
        txt = subprocess.run(['pdftotext', '-raw', f'data/raw/startlists/{rid}.pdf', '-'], capture_output=True, text=True).stdout
        ur = sorted(parse_wc(txt))
        if len(ur) < 5 or len({r[0] for r in ur}) != len(ur): print(rid, ': start list CM douteuse (', len(ur), 'lignes ), inchangée'); rc = 1; continue
        open(f'/tmp/sl-{rid}.txt', 'w').write('\n'.join(f'{a}|{b_}|{c}' for a, b_, c in ur) + '\n')
        r = subprocess.run(['node', 'tools/startlist.js', rid, f'/tmp/sl-{rid}.txt', '--source', url], capture_output=True, text=True)
        print(r.stdout.strip(), r.stderr.strip()); rc = rc or r.returncode; continue
    if uec:
        ur = sorted(parse_uec(txt))
        if len(ur) < 5 or [r[0] for r in ur] != list(range(1, len(ur) + 1)): print(rid, ': start list UEC douteuse (', len(ur), 'lignes, dossards non contigus ), inchangée'); rc = 1; continue
        open(f'/tmp/sl-{rid}.txt', 'w').write('\n'.join(f'{a}|{b_}|{c}|{d}' for a, b_, c, d in ur) + '\n')
        r = subprocess.run(['node', 'tools/startlist.js', rid, f'/tmp/sl-{rid}.txt', '--source', url], capture_output=True, text=True)
        print(r.stdout.strip(), r.stderr.strip()); rc = rc or r.returncode; continue
    rows = parse(txt)
    rows = [(a, b_, NATBYNAME.get(b_.upper(), c) if c == '-' else c) for a, b_, c in rows]   # nationalité connue par d'autres start lists
    bibs = [r[0] for r in rows]
    if len(rows) < 10 or len(set(bibs)) != len(bibs):
        print(rid, ': lecture douteuse (', len(rows), 'lignes ), start list inchangée'); rc = 1; continue
    open(f'/tmp/sl-{rid}.txt', 'w').write('\n'.join(f'{a}|{b_}|{"" if c == "-" else c}' for a, b_, c in rows) + '\n')
    r = subprocess.run(['node', 'tools/startlist.js', rid, f'/tmp/sl-{rid}.txt', '--source', url], capture_output=True, text=True)
    print(r.stdout.strip(), r.stderr.strip()); rc = rc or r.returncode
sys.exit(0)
