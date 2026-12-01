"""Resolve public photo links from the named player's profile. Optional local copies
for publication only if the publisher has the appropriate image rights."""
import argparse, concurrent.futures, json, re, time, unicodedata, mimetypes
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import Request, urlopen
ROOT=Path(__file__).resolve().parent
BASE='https://mastercaller.com'
TOURNAMENT=BASE+'/tournaments/pdc-world-championship/2027'

def norm(s):
    s=unicodedata.normalize('NFKD',s.replace('ł','l').replace('Ł','L').replace('’',"'")).encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z0-9]','',s)
def slug(s):
    s=unicodedata.normalize('NFKD',s.replace('ł','l').replace('Ł','L').replace('’',"'")).encode('ascii','ignore').decode().lower().replace("'",'')
    return re.sub(r'[^a-z0-9]+','-',s).strip('-')
def fetch(url, limit=5_000_000):
    req=Request(url,headers={'User-Agent':'DartsBracketPhotoLinks/2.0 (fan project; public player profiles)','Accept':'*/*'})
    with urlopen(req,timeout=12) as res:
        data=res.read(limit+1)
        if len(data)>limit: raise ValueError('Response too large')
        return data,res.headers.get_content_type()
class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.links=[]; self.images=[]; self.current=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a': self.current=[a.get('href',''),'']
        if tag=='img': self.images.append((a.get('src',''),a.get('alt',''),a.get('data-src','')))
    def handle_data(self,data):
        if self.current: self.current[1]+=data
    def handle_endtag(self,tag):
        if tag=='a' and self.current: self.links.append(self.current); self.current=None

def parse(url):
    p=Links();p.feed(fetch(url)[0].decode('utf-8','replace'));return p

def image_type(data):
    if data.startswith(b'\xff\xd8\xff'): return '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'): return '.png'
    if data[:4]==b'RIFF' and data[8:12]==b'WEBP': return '.webp'
    return None

def candidates(name,profile,known):
    if known and known.get('url'): yield known
    try:
        p=parse(profile)
        # Profile photo links contain the player's name (often surname-first).
        for raw in [x[0] for x in p.links]+[y for x in p.images for y in (x[0],x[2])]:
            target=urljoin(profile,raw); u=urlsplit(target)
            if u.hostname!='stats.idarts.nl' or '/content/attachments/players/' not in u.path.lower(): continue
            filename=norm(unquote(u.path.rsplit('/',1)[-1])); parts=[norm(x) for x in re.split(r'[\s-]+',name) if len(norm(x))>2]
            if len(parts)>=2 and all(x in filename for x in parts):
                yield {'url':target,'source':'Mastercaller / iDarts','link':profile}
    except Exception as e: print('Profile:',name,str(e)[:100],flush=True)
    yield {'url':'https://www.pdc-europe.tv/images/players/'+slug(name)+'.webp','source':'PDC Europe','portrait':True,'link':'https://www.pdc-europe.tv/spieler/'+slug(name)}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--local',action='store_true',help='Store copies only if you have image rights');args=ap.parse_args()
    s=(ROOT/'index.html').read_text(); draw=re.search(r'const draw=`(.*?)`\.split',s,re.S).group(1)
    names=[n for l in draw.splitlines() for n in l.split('|')[1:]]
    existing=json.loads((ROOT/'photos.json').read_text())
    try:
        links=parse(TOURNAMENT).links
        profiles={norm(re.sub(r'\s*\(\d+\)\s*$','',t.strip())):urljoin(BASE,u) for u,t in links if '/players/' in u and t.strip()}
    except Exception as e: print('Tournament lookup:',e,flush=True); profiles={}
    if args.local: (ROOT/'player-photos').mkdir(exist_ok=True)
    def work(name):
        time.sleep(.3); seen=set(); profile=profiles.get(norm(name),BASE+'/players/'+slug(name))
        for candidate in candidates(name,profile,existing.get(name)):
            url=candidate['url']
            if url in seen: continue
            seen.add(url)
            try:
                data,typ=fetch(url); ext=image_type(data)
                if not ext or len(data)<3000: continue
                entry={k:v for k,v in candidate.items() if k!='local'}
                if args.local:
                    rel='player-photos/'+slug(name)+ext; (ROOT/rel).write_bytes(data); entry['local']='./'+rel
                print('Found:',name,flush=True);return name,entry
            except Exception: continue
        print('Missing:',name,flush=True);return name,existing.get(name)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        result={n:v for n,v in pool.map(work,names) if v}
    (ROOT/'photos.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(f'{len(result)} / {len(names)} photo links; {sum(bool(v.get("local")) for v in result.values())} local copies.')
if __name__=='__main__':main()
