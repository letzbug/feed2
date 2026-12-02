import json, sys, re, subprocess, tempfile, shutil, os
from datetime import datetime
from html import unescape
from io import BytesIO
from pathlib import Path
from urllib.request import Request, urlopen
from PIL import Image, ImageDraw, ImageFont, ImageOps
API='https://www.unipop.lu/wp-json/wp/v2/fb'
SECONDS=6; MAX_POSTS=10; W,H=840,504
ROOT=Path(__file__).resolve().parents[1]
def get(url):
    with urlopen(Request(url,headers={'User-Agent':'UniPop newsletter media/1.0'}),timeout=30) as r: return r.read(30_000_000)
def pick(*xs): return next((x for x in xs if x),None)
def obj(x): return x if isinstance(x,dict) else {}
def pic(x):
    if not x: return ""
    if isinstance(x,str): return x if x.startswith('https://') else ''
    x=obj(x); return pic(pick(x.get('src'),x.get('url'),x.get('source_url'),obj(x.get('image')).get('src'),obj(obj(x.get('media')).get('image')).get('src'),obj(x.get('media')).get('source')))
def rows(x):
    if isinstance(x,dict): x=x.get('data',[])
    return x if isinstance(x,list) else []
def normalize(p):
    a=obj(p.get('acf')); q=obj(pick(p.get('post'),p.get('data'),p)); at=rows(pick(q.get('attachments'),a.get('attachments'))); t=obj(at[0]) if at else {}; sub=rows(t.get('subattachments')); images=rows(q.get('images')); em=rows(obj(q.get('_embedded')).get('wp:featuredmedia'))
    image=next((v for v in map(pic,[q.get(k) for k in ('full_picture','picture','image','image_url','thumbnail','media_url')]+[obj(q.get('media')).get('image'),a.get('full_picture'),a.get('picture'),a.get('image'),t,sub[0] if sub else None,images[0] if images else None,em[0] if em else None]) if v),'')
    message=pick(q.get('message'),q.get('text'),q.get('caption'),q.get('description'),a.get('message'),a.get('text'),q.get('content'),q.get('title'),'') or ''; message=obj(message).get('rendered','') if isinstance(message,dict) else str(message); message=unescape(re.sub('<[^>]+>','',message)); date=pick(q.get('created_time'),q.get('date'),q.get('published_at'),a.get('created_time'),'') or ''
    try: stamp=datetime.fromisoformat(date.replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError,AttributeError): stamp=float('-inf')
    return dict(id=str(pick(q.get('id'),q.get('post_id'),q.get('permalink_url'),message,image)),message=message,image=image,date=date,stamp=stamp)
def extract(raw):
    candidates=[]
    def walk(x):
        if isinstance(x,list):
            c=[normalize(p) for p in x if isinstance(p,dict)]; c=[p for p in c if p['message'] or p['image']];
            if c: candidates.append(c)
            for p in x: walk(p)
        elif isinstance(x,dict):
            for p in x.values(): walk(p)
    walk(raw)
    if not candidates and isinstance(raw,dict): candidates=[[normalize(raw)]]
    if not candidates: raise ValueError('Flux vide')
    c=max(candidates,key=lambda c:sum(3*bool(p['message'])+2*bool(p['image'])+2*bool(p['date']) for p in c)); unique={}
    for p in sorted(c,key=lambda p:p['stamp'],reverse=True):
        if p['message'] or p['image']: unique.setdefault(p['id'],p)
    return list(unique.values())[:MAX_POSTS]
FONT='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'; BOLD='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
def render(p):
    im=Image.new('RGB',(W,H),'white'); d=ImageDraw.Draw(im); d.rectangle((0,0,399,H),fill='#091b48')
    if p['image']:
        try:
            src=Image.open(BytesIO(get(p['image']))).convert('RGB'); src=ImageOps.contain(src,(400,H)); im.paste(src,((400-src.width)//2,(H-src.height)//2))
        except Exception as e: print('Image unavailable:',e); d.text((100,220),'UniPop',font=ImageFont.truetype(BOLD,44),fill='white')
    else: d.text((100,220),'UniPop',font=ImageFont.truetype(BOLD,44),fill='white')
    font=ImageFont.truetype(FONT,17); bold=ImageFont.truetype(BOLD,18)
    d.text((430,30),str(p['date'])[:10] or 'ACTUALITÉS',font=bold,fill='#287c80')
    msg=re.split(r'🇱🇺|🇬🇧|🇺🇸',p['message'],maxsplit=1)[0].replace('🇫🇷','').strip() or p['message']; msg=msg or 'Découvrez les actualités de l’UniPop.'
    lines=[]
    for para in msg.splitlines():
        line=''
        for word in para.split():
            for part in ([word] if d.textlength(word,font=font)<370 else [word[i:i+30] for i in range(0,len(word),30)]):
                trial=(line+' '+part).strip()
                if line and d.textlength(trial,font=font)>370: lines.append(line); line=part
                else: line=trial
        lines.append(line)
    if len(lines)>13: lines=lines[:13]; lines[-1]=lines[-1][:max(0,len(lines[-1])-3)]+'…'
    for i,line in enumerate(lines): d.text((430,70+i*26),line,font=font,fill='#091b48')
    d.rounded_rectangle((430,438,790,480),radius=8,fill='#091b48'); d.text((447,449),'Les actus de l’UniPop  •  unipop.lu',font=ImageFont.truetype(BOLD,16),fill='white')
    return im
def main():
    raw=json.loads(Path(sys.argv[1]).read_text() if len(sys.argv)>1 else get(API)); raw=json.loads(raw) if isinstance(raw,str) else raw
    posts=extract(raw)
    if not posts: raise ValueError('No posts: preserving existing media')
    frames=[render(p) for p in posts]
    with tempfile.TemporaryDirectory() as td:
        t=Path(td); gif=[im.resize((672,402),Image.Resampling.LANCZOS).quantize(colors=128) for im in frames]; gif[0].save(t/'news.gif',save_all=True,append_images=gif[1:],duration=SECONDS*1000,loop=0,optimize=True,disposal=2)
        for i,im in enumerate(frames): im.save(t/f'{i:02}.png')
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-framerate',f'1/{SECONDS}','-i',str(t/'%02d.png'),'-vf','fps=25','-t',str(len(frames)*SECONDS),'-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(t/'news.mp4')],check=True)
        for name in ('news.gif','news.mp4'): shutil.copyfile(t/name,ROOT/name)
    print(f'{len(posts)} posts, {len(posts)*SECONDS} seconds')
if __name__=='__main__': main()
