import json,os,sys
S='/tmp/claude-0/s/398183096880/scratchpad/';m=json.load(open(S+'md/market.json'));st=json.load(open(S+'md/stocks.json'))
mp=json.load(open(S+'live/snap/map.json'))['c'];sn=json.load(open(S+'live/snap/2026-12-24.json'))['c']
W=dict(foreign='frgn',inst='orgn',pension='fund',invtrust='ivtr',securities='scrt',indiv='prsn')
dd=lambda s:f'{s[:4]}-{s[4:6]}-{s[6:8]}'
def streak(v):
    if not v or not v[-1]:return 0
    s=1 if v[-1]>0 else -1;n=0
    for x in reversed(v):
        if x*s<=0:break
        n+=1
    return n*s
o={'date':'2026-12-24','market':{},'series':{},'lists':{}}
for k,q in(('KOSPI','KSP'),('KOSDAQ','KSQ')):
    L=m['시장투자자 '+q]['output'][::-1]
    o['market'][k]={'d':[dd(r['stck_bsop_date']) for r in L[-20:]],'w':{w:{'v':[int(r[f+'_ntby_tr_pbmn']) for r in L[-20:]],'run':streak([int(r[f+'_ntby_tr_pbmn']) for r in L])} for w,f in W.items()}}
try:Y=json.load(open(S+'md/year.json'))
except OSError:Y={}
for k,v in Y.items():
    v=[x for x in v if '20251224'<=x[0]<='20261224'];o['series'][k]={'d':[dd(x[0]) for x in v],'v':[x[1] for x in v]}
F=m['증시자금']['output'][::-1]
for k,f in(('deposit','cust_dpmn_amt'),('credit','crdt_loan_rmnd')):o['series'][k]={'d':[dd(r['bsop_date']) for r in F],'v':[int(r[f])/1e4 for r in F]}
R=[]
for c,v in st.items():
    v=v[::-1];g={w:[int(r[W[w]+'_ntby_tr_pbmn'] or 0) for r in v] for w in('foreign','pension','invtrust')}
    if v[-1]['stck_bsop_date']!='20261224' or c not in sn:continue
    R.append((c,sn[c][0],v,g))
for w in('foreign','pension','invtrust'):
    L=[]
    for c,nm,v,g in R:
        n=streak(g[w])
        if n<3:continue
        s=sum(g[w][-n:])
        if s<3000:continue
        L.append({'c':c,'n':nm,'px':int(v[-1]['stck_clpr']),'run':n,'amt':s,'chg':round((int(v[-1]['stck_clpr'])/int(v[-n-1]['stck_clpr'])-1)*100,1) if n<len(v) else None,'b':g[w][-20:]})
    L.sort(key=lambda x:(-x['run'],-x['amt']));o['lists'][w]=L[:30]
B=[]
for c,nm,v,g in R:
    a,b=sum(g['foreign'][-5:]),sum(g['pension'][-5:])
    if a>=1000 and b>=1000:B.append({'c':c,'n':nm,'px':int(v[-1]['stck_clpr']),'f':a,'p':b,'days':sum(x>0 and y>0 for x,y in zip(g['foreign'][-5:],g['pension'][-5:])),'chg':round((int(v[-1]['stck_clpr'])/int(v[-6]['stck_clpr'])-1)*100,1)})
B.sort(key=lambda x:-(x['f']+x['p']));o['lists']['both']=B[:30]
os.makedirs(S+'live/mood',exist_ok=True);json.dump(o,open(S+'live/mood/2026-12-24.json','w'),ensure_ascii=False,separators=(',',':'))
print({k:len(v) for k,v in o['lists'].items()},{k:(len(v['v']),v['v'][-1]) for k,v in o['series'].items()},os.path.getsize(S+'live/mood/2026-12-24.json'))
