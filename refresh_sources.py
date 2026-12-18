#!/usr/bin/env python3
"""GitHub Actions 版：实测源→merge→Base58→commit→push。无本地依赖，无 DecoTV 触发（AutoUpdate 自拉）。
环境变量：GITHUB_TOKEN（Actions 自动注入）、GH_REPO（可选，默认 603711936/decotv-subscription）。
"""
import json, urllib.request, ssl, re, time, subprocess, os, sys
from concurrent.futures import ThreadPoolExecutor

CTX=ssl.create_default_context(); CTX.check_hostname=False; CTX.verify_mode=ssl.CERT_NONE
GH_REPO=os.environ.get('GH_REPO','603711936/decotv-subscription')
LIVE_SRC='https://raw.githubusercontent.com/hafrey1/LunaTV-config/refs/heads/main/LunaTV-config.txt'
ALPHA='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'

def b58dec(x):
    n=0
    for c in x.strip(): n=n*58+ALPHA.index(c)
    b=n.to_bytes((n.bit_length()+7)//8,'big')
    return b'\x00'*(len(x.strip())-len(x.strip().lstrip('1')))+b
def b58enc(b):
    n=int.from_bytes(b,'big');s=''
    while n: n,r=divmod(n,58);s=ALPHA[r]+s
    return '1'*(len(b)-len(b.lstrip(b'\x00')))+(s or '1')
def get(url,timeout=25):
    return urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=timeout,context=CTX).read()
def find_m3u8(s):
    for seg in str(s).split('#'):
        u=seg.split('$')[-1].strip()
        if '.m3u8' in u and u.startswith('http'): return u
    return ''
def site_alive(api):
    url=api+('&' if '?' in api else '?')+'ac=videolist'
    try:
        raw=get(url,18).decode(errors='replace')
        if '"list"' not in raw: return False
        lst=json.loads(raw).get('list') or []
        return any(find_m3u8(it.get('vod_play_url','')) for it in lst[:3]) or bool(lst)
    except: return False

def main():
    # repo 根目录 = 脚本所在目录
    repo=os.path.dirname(os.path.abspath(__file__))
    try: cfg=json.loads(b58dec(get(LIVE_SRC).decode()))
    except Exception as e: print(f'ABORT 拉上游订阅失败: {e}'); return 1
    base=cfg.get('api_site',{})
    print(f'上游 LunaTV 源: {len(base)}')
    if len(base)<45: print(f'ABORT 上游源仅 {len(base)} (<45)'); return 0
    good=dict(base)  # 保留上游全量，不凭单次探测剔除

    # ziyuanzhan 候选（未覆盖、非成人）
    existing=set()
    for v in good.values():
        m=re.search(r'https?://([^/]+)',v.get('api',''))
        if m: existing.add(m.group(1).lower().replace('www.',''))
    cand={}
    for f in ['online','fastest','top-rated']:
        try: data=json.loads(get(f'https://mylazily.github.io/ziyuanzhan/data/{f}.json')).get('data',[])
        except: continue
        for r in data:
            link=r.get('link','');name=r.get('name','')
            m=re.search(r'https?://([^/]+)',link)
            if not m: continue
            dom=m.group(1).lower().replace('www.','')
            if dom in existing or dom in cand: continue
            if any(x in name for x in ['黄','色','AV','成人','福利','杏吧']): continue
            cand[dom]={'name':name,'link':link.rstrip('/'),'score':float(r.get('score',r.get('rating',0)) or 0)}
    verified=[]
    with ThreadPoolExecutor(max_workers=6) as ex:
        for (dom,info),ok in zip(cand.items(),ex.map(lambda kv:site_alive(kv[1]['link']+'/api.php/provide/vod'),cand.items())):
            if ok: verified.append((dom,info))
    for dom,info in sorted(verified,key=lambda x:-x[1]['score']):
        good[dom]={'name':'🎬'+info['name'],'api':info['link']+'/api.php/provide/vod','detail':info['link'],'is_adult':False}
    cfg['api_site']=good
    total=len(good)
    print(f'融合总源数: {total} (上游 {len(base)} + 新 {len(verified)})')
    if total<45: print(f'ABORT 融合后仅 {total}'); return 0

    # 对比现有，无变化静默
    cur=os.path.join(repo,'merged_config.json')
    prev=json.load(open(cur)).get('api_site',{}) if os.path.exists(cur) else {}
    new=set(good)-set(prev); gone=set(prev)-set(good)
    if not new and not gone:
        print(f'NOCHANGE ({total}), 不提交'); return 0
    print(f'变化 +{len(new)} -{len(gone)} | 新:{sorted(new)[:8]} 去:{sorted(gone)[:8]}')

    out=b58enc(json.dumps(cfg,ensure_ascii=False,indent=2).encode())
    assert json.loads(b58dec(out))['api_site']==good
    open(os.path.join(repo,'merged_config.json'),'w').write(json.dumps(cfg,ensure_ascii=False,indent=2))
    open(os.path.join(repo,'merged_config.txt'),'w').write(out)

    subprocess.run(['git','add','merged_config.txt','merged_config.json'],check=True)
    diff=subprocess.run(['git','diff','--cached','--quiet']).returncode
    if diff==0: print('NOCHANGE 文件内容一致'); return 0
    subprocess.run(['git','-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com',
                    'commit','-q','-m',f'auto refresh {time.strftime("%Y-%m-%d %H:%M")}: +{len(new)} -{len(gone)} = {total}'],check=True)
    subprocess.run(['git','push','origin','HEAD:main'],check=True)
    print(f'PUSHED +{len(new)} -{len(gone)} = {total}')
    return 0

if __name__=='__main__': sys.exit(main())
