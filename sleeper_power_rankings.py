"""Current-season Sleeper power rankings. Run in Colab or Python 3."""
import math
import json
import re
import zipfile
from datetime import datetime
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote
import numpy as np
import pandas as pd
import requests
from scipy.optimize import linear_sum_assignment
from scipy.stats import norm, rankdata
from IPython.display import display, Markdown

WEIGHTS = {'Lineup':25,'Season scoring':20,'Recent form':15,'Record':10,
           'Depth':10,'Upcoming outlook':8,'All-play':7,'Consistency':5}
RECENT_WEEKS = 3
SESSION = requests.Session()
BASE = 'https://api.sleeper.app/v1'
HISTORY_PATH = Path('power_rankings_history.json')
RANKING_VERSION = '1'  # Bump when the underlying scoring model changes.

def api(path):
    r=SESSION.get(BASE+path,timeout=45); r.raise_for_status()
    data=r.json()
    if data is None: raise ValueError('No API data for '+path)
    return data

def ask_int(prompt, lo, hi, default=None):
    while True:
        raw=input(prompt).strip()
        try:
            v=int(raw) if raw else int(default)
            if lo<=v<=hi: return v
        except (ValueError,TypeError): pass
        print(f'Enter a whole number from {lo} to {hi}.')

def score(row):
    x=row.get('custom_points')
    if x is None: x=row.get('points')
    if x is None: raise ValueError('Missing team score')
    return float(x)

FLEX={'FLEX':{'RB','WR','TE'},'SUPER_FLEX':{'QB','RB','WR','TE'},
      'REC_FLEX':{'WR','TE'},'WRRB_FLEX':{'WR','RB'},'RB_WR_FLEX':{'RB','WR'},
      'IDP_FLEX':{'DL','LB','DB','DE','DT','CB','S','EDGE','ILB','OLB','NT','FS','SS'}}
ALIASES={'DE':'DL','DT':'DL','EDGE':'DL','NT':'DL','CB':'DB','S':'DB','FS':'DB','SS':'DB','ILB':'LB','OLB':'LB','DST':'DEF','D/ST':'DEF'}

def positions(pid, players):
    p=players.get(pid,{}) or {}
    pos=set(p.get('fantasy_positions') or ([p['position']] if p.get('position') else []))
    if not pos and len(pid)==3 and pid.isalpha() and pid.isupper(): pos={'DEF'}
    return pos|{ALIASES.get(x,x) for x in pos}

def eligible(slot, pos):
    slot=ALIASES.get(slot,slot)
    return bool(pos & FLEX.get(slot,{slot}))

def name(pid, players):
    p=players.get(pid,{}) or {}
    return p.get('full_name') or ' '.join(filter(None,[p.get('first_name'),p.get('last_name')])) or pid

def unavailable(pid, players):
    p=players.get(pid,{}) or {}
    return str(p.get('injury_status') or '').upper() in {'IR','OUT','PUP','SUSPENDED','RESERVE','NFI','DOUBTFUL'} or p.get('active') is False

def optimal(ids, slots, estimates, players, exclude=None):
    ids=sorted(set(ids)-set(exclude or []))
    m=len(slots)
    if not m: raise ValueError('No supported starting positions')
    # Dummy zero-value empty slots prevent invalid assignments. Real negative estimates may be benched.
    a=np.full((m,len(ids)+m),-1e6,float); a[:,len(ids):]=0
    for j,p in enumerate(ids):
        pos=positions(p,players)
        for i,s in enumerate(slots):
            if eligible(s,pos): a[i,j]=estimates.get(p,0.)
    rr,cc=linear_sum_assignment(a,maximize=True)
    lineup=[(slots[i],ids[j],float(a[i,j])) for i,j in zip(rr,cc) if j<len(ids) and a[i,j]>=0]
    return float(sum(v for _,_,v in lineup)),lineup

def estimate_players(weekly, completed):
    # League-scored fantasy points; one observation per player/week. Missing isn't a zero.
    result={}
    for p,ws in weekly.items():
        vals=np.array(list(ws.values()),float)
        recent=[v for w,v in ws.items() if w>completed-RECENT_WEEKS]
        baseline=float(vals.mean()); form=float(np.mean(recent)) if recent else baseline
        # Small samples are shrunk toward zero; recent roster changes need time to register.
        result[p]=max(0.,(.55*baseline+.45*form)*len(vals)/(len(vals)+1.5))
    return result

def percentiles(values):
    a=np.asarray(values,float)
    if len(a)<2: return np.full(len(a),50.)
    return 100*(rankdata(a,method='average')-1)/(len(a)-1)

def analyze(league, rosters, users, weeks, future, players, completed, uid, current_metadata=True):
    rosters=sorted(rosters,key=lambda r:r['roster_id']); ids=[r['roster_id'] for r in rosters]; n=len(ids)
    if n<2: raise ValueError('Fewer than two rosters')
    idx={r:i for i,r in enumerate(ids)}; hist=np.empty((completed,n)); opp=np.zeros_like(hist)
    wins=np.zeros(n); losses=np.zeros(n); ties=np.zeros(n); h2hw=np.zeros((completed,n)); ap=np.zeros_like(hist)
    weekly=defaultdict(dict); conflicts=0; used_player_weeks=0
    median=bool(int((league.get('settings') or {}).get('league_average_match') or 0))
    names=[]
    for r in rosters:
        u=users.get(str(r.get('owner_id')),{}); names.append((u.get('metadata') or {}).get('team_name') or u.get('display_name') or f"Roster {r['roster_id']}")
    for w,rows in enumerate(weeks,1):
        if len(rows)!=n or {r['roster_id'] for r in rows}!=set(ids): raise ValueError(f'Incomplete week {w}')
        groups=defaultdict(list); seen={}; bad=set()
        for row in rows:
            i=idx[row['roster_id']]; hist[w-1,i]=score(row); groups[row.get('matchup_id')].append(i)
            pp=row.get('players_points') or {}
            if not isinstance(pp,dict): pp={}
            pp=dict(pp)
            for p,v in zip(row.get('starters') or [],row.get('starters_points') or []):
                if p and p!='0' and v is not None: pp.setdefault(str(p),v)
            for p,v in pp.items():
                p=str(p)
                if p=='0' or v is None: continue
                try: v=float(v)
                except (ValueError,TypeError): continue
                if not np.isfinite(v): continue
                if p in seen and abs(seen[p]-v)>0.01: bad.add(p)
                seen[p]=v
        if None in groups or any(len(g)!=2 for g in groups.values()): raise ValueError(f'Week {w}: nonstandard H2H pairings')
        if not np.isfinite(hist[w-1]).all() or np.all(hist[w-1]==0): raise ValueError(f'Week {w}: invalid/all-zero scores')
        for p,v in seen.items():
            if p not in bad: weekly[p][w]=v
        conflicts+=len(bad); used_player_weeks+=len(seen)-len(bad)
        for a,b in groups.values():
            opp[w-1,a]=hist[w-1,b]; opp[w-1,b]=hist[w-1,a]
        s=hist[w-1]; o=opp[w-1]
        wins+=s>o; losses+=s<o; ties+=s==o; h2hw[w-1]=(s>o)+.5*(s==o)
        if median:
            md=np.median(s); wins+=s>md; losses+=s<md; ties+=s==md
        ap[w-1]=((s[:,None]>s[None,:]).sum(axis=1)+.5*((s[:,None]==s[None,:]).sum(axis=1)-1))/(n-1)
    est=estimate_players(weekly,completed)
    slots=[s for s in league.get('roster_positions',[]) if s not in {'BN','IR','TAXI','RESERVE'}]
    if not slots: raise ValueError('Missing starting lineup slots')
    all_ids={str(p) for r in rosters for p in (r.get('players') or []) if p and p!='0'}
    roster_data=[]; line=[]; dep=[]; coverage=[]
    for r in rosters:
        ps={str(p) for p in (r.get('players') or []) if p and p!='0'}
        blocked=set(map(str,(r.get('reserve') or [])+(r.get('taxi') or [])))
        active=ps-blocked
        known=[p for p in active if p in est and positions(p,players)]
        coverage.append(len(known)/max(1,len(active)))
        injured={p for p in active if current_metadata and unavailable(p,players)}
        avail=active-injured
        val,lu=optimal(avail,slots,est,players)
        # Depth = average strength retained if one of the three strongest starters cannot play.
        stars=sorted(lu,key=lambda x:x[2],reverse=True)[:3]
        replacement=[optimal(avail,slots,est,players,[p])[0] for _,p,_ in stars]
        depth=float(np.mean(replacement)) if replacement else 0.
        line.append(val); dep.append(depth)
        roster_data.append({'lineup':lu,'injured':sorted(injured),'reserve':sorted(blocked),'active':len(active),'known':len(known),'filled':len(lu)})
    avg=hist.mean(axis=0); recent=hist[-min(RECENT_WEEKS,completed):].mean(axis=0); winpct=(wins+.5*ties)/(wins+losses+ties)
    allplay=ap.mean(axis=0); floor=np.quantile(hist,.25,axis=0)
    # Expected H2H success against remaining fantasy opponents; score distributions, not NFL player projections.
    form=.6*avg+.4*recent; roster_ok=used_player_weeks>0 and min(coverage)>=.5 and all(x>0 for x in line) and all(r['filled']>=max(1,math.ceil(.65*len(slots))) for r in roster_data)
    if roster_ok:
        line_arr=np.array(line); spread=np.std(line_arr)
        if spread>0: form=.75*form+.25*(avg.mean()+(line_arr-line_arr.mean())*max(np.std(avg),1)/spread)
    sd=np.maximum(8,np.sqrt(.7*np.var(hist,axis=0,ddof=1)+.3*np.mean(np.var(hist,axis=0,ddof=1))))
    schedule=[[] for _ in ids]; probs=[[] for _ in ids]; missing_future=[]
    for w,rows in future:
        g=defaultdict(list)
        for row in rows:
            if row.get('roster_id') in idx: g[row.get('matchup_id')].append(idx[row['roster_id']])
        if None in g or len(rows)!=n or {r['roster_id'] for r in rows}!=set(ids) or any(len(x)!=2 for x in g.values()): missing_future.append(w); continue
        for a,b in g.values():
            p=float(norm.cdf((form[a]-form[b])/math.sqrt(sd[a]**2+sd[b]**2)))
            for i,j,q in [(a,b,p),(b,a,1-p)]: schedule[i].append((w,names[j],q)); probs[i].append(q)
    outlook=np.array([np.mean(p) if p else np.nan for p in probs]); upcoming_ok=not missing_future and np.isfinite(outlook).all()
    raw={'Lineup':line,'Season scoring':avg,'Recent form':recent,'Record':winpct,'Depth':dep,'Upcoming outlook':outlook,'All-play':allplay,'Consistency':floor}
    weights={k:float(v) for k,v in WEIGHTS.items() if v>0}
    if not roster_ok:
        weights.pop('Lineup',None); weights.pop('Depth',None)
    if not upcoming_ok: weights.pop('Upcoming outlook',None)
    total=sum(weights.values()); weights={k:100*v/total for k,v in weights.items()}
    metric={k:percentiles(raw[k]) for k in weights}; power=sum(metric[k]*v/100 for k,v in weights.items())
    # Standings rank uses record/PF/PA, and puts division winners first when configured.
    order=sorted(range(n),key=lambda i:(-winpct[i],-avg[i],-opp[:,i].sum(),ids[i]))
    if int((league.get('settings') or {}).get('divisions') or 0)>0:
        ds=[(r.get('settings') or {}).get('division') for r in rosters]; leaders=[]; seen=set()
        if all(d is not None for d in ds):
            for i in order:
                if ds[i] not in seen: leaders.append(i); seen.add(ds[i])
            order=leaders+[i for i in order if i not in leaders]
    standing={i:j+1 for j,i in enumerate(order)}
    rankings=sorted(range(n),key=lambda i:(-power[i],-avg[i],ids[i])); rows=[]; details=[]
    for rank,i in enumerate(rankings,1):
        record=f'{int(wins[i])}–{int(losses[i])}'+(f'–{int(ties[i])}' if ties[i] else '')
        rec={'Power rank':rank,'Team':names[i],'Standing':standing[i],'Record':record,'Power score':round(power[i],1),'PF':round(hist[:,i].sum(),2),'PPG':round(avg[i],1),'Last 3 PPG':round(recent[i],1),'All-play %':round(100*allplay[i],1),'Scoring floor':round(floor[i],1),'Lineup est.':round(line[i],1) if roster_ok else None,'Depth est.':round(dep[i],1) if roster_ok else None,'Next H2H win %':round(100*outlook[i],1) if upcoming_ok else None}
        owners={str(rosters[i].get('owner_id'))}|set(map(str,rosters[i].get('co_owners') or [])); rec['Your team']='Yes' if str(uid) in owners else ''
        rec['Roster ID']=ids[i]
        rows.append(rec)
        strengths=sorted(weights,key=lambda k:(metric[k][i]-50)*weights[k],reverse=True); best=strengths[0]; worst=strengths[-1]
        def place(k): return int(rankdata(-np.asarray(raw[k]),method='min')[i])
        diff=recent[i]-avg[i]; gap=standing[i]-rank
        why=f"{names[i]} ranks #{rank} of {n} (power score {power[i]:.1f}/100), versus #{standing[i]} in the modeled standings. "
        why+=f"The strongest weighted relative factor is {best.lower()} (#{place(best)}); the weakest is {worst.lower()} (#{place(worst)}). "
        why+=f"They are {record}, averaging {avg[i]:.1f} points (#{int(rankdata(-avg,method='min')[i])}); recent scoring is {recent[i]:.1f} ({diff:+.1f} vs season average). Their all-play win rate is {allplay[i]:.1%}, with {h2hw[:,i].sum()-ap[:,i].sum():+.1f} actual H2H wins versus all-play expected wins. "
        if roster_ok:
            stars=sorted(roster_data[i]['lineup'],key=lambda x:-x[2])[:3]
            why+=f"Estimated legal lineup: {line[i]:.1f} points (#{place('Lineup') if 'Lineup' in weights else int(rankdata(-np.array(line),method='min')[i])}); leading modeled players: "+', '.join(f'{name(p,players)} ({v:.1f})' for _,p,v in stars)+f". Backup-adjusted lineup: {dep[i]:.1f}. "
            if roster_data[i]['injured']: why+='Unavailable per current player metadata: '+', '.join(name(p,players) for p in roster_data[i]['injured'])+'. '
        else: why+='Roster estimates excluded for this league because coverage or lineup eligibility was inadequate. '
        if upcoming_ok: why+='Remaining regular-season H2H outlook: '+', '.join(f'W{w} vs {nm} ({q:.0%})' for w,nm,q in schedule[i])+'. '
        else: why+='No complete remaining regular-season schedule available; upcoming outlook excluded. '
        if gap>=2: why+='The underlying metrics support a higher rank than the standings alone.'
        elif gap<=-2: why+='The underlying metrics are less favorable than the standings alone.'
        details.append({'Team':names[i],'Roster ID':ids[i],'Power rank':rank,'Explanation':why,'Best factor':best,'Best factor rank':place(best),'Worst factor':worst,'Worst factor rank':place(worst),'Leading players':', '.join(name(p,players) for _,p,_ in stars[:2]) if roster_ok else '', 'Unavailable count':len(roster_data[i]['injured']) if roster_ok else 0,**{f'{k} percentile':round(metric[k][i],1) for k in weights}})
    notes=[f'Player history observations: {used_player_weeks}; minimum current active roster coverage: {min(coverage):.0%}; conflicting player-week observations discarded: {conflicts}.',f'Effective weights: '+', '.join(f'{k} {v:.1f}%' for k,v in weights.items())]
    if not roster_ok: notes.append('WARNING: roster strength/depth unavailable; other weights redistributed.')
    if not upcoming_ok: notes.append('Upcoming outlook omitted (regular season ended or schedule incomplete).')
    if not current_metadata: notes.append('Current injury flags not applied for a historical season; roster snapshot may not match the selected week.')
    return pd.DataFrame(rows),pd.DataFrame(details),notes

def ranking_config():
    return {'version': RANKING_VERSION, 'weights': dict(WEIGHTS), 'recent_weeks': RECENT_WEEKS}


def load_history(path=HISTORY_PATH):
    if not path.exists():
        return {}
    try:
        obj=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(obj,dict) or obj.get('schema')!=1 or not isinstance(obj.get('snapshots'),dict):
            raise ValueError('Unrecognized history format')
        return obj['snapshots']
    except (OSError,ValueError,TypeError) as e:
        raise ValueError(f'Cannot read {path}: {e}. Keep a backup and rename or repair the file before rerunning.') from e


def save_history(history,path=HISTORY_PATH):
    # Atomic replacement: an interrupted write should not destroy earlier snapshots.
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'schema':1,'snapshots':history},indent=2),encoding='utf-8')
    tmp.replace(path)


def history_key(season,lid,week):
    return f'{season}:{lid}:{week}'


def rank_map(df):
    return {str(rid):int(rank) for rid,rank in zip(df['Roster ID'],df['Power rank'])}


def historical_rosters(rosters,previous_rows):
    # Matchup player lists are a historical roster proxy, not a full IR/taxi snapshot.
    by_id={r['roster_id']:r for r in previous_rows}
    result=[]
    for r in rosters:
        old=by_id.get(r['roster_id'],{})
        ids=old.get('players')
        if not isinstance(ids,list) or not ids:
            raise ValueError(f"Week's player list unavailable for roster {r['roster_id']}")
        result.append({**r,'players':ids,'reserve':[],'taxi':[]})
    return result


def add_movement(df,why,previous,source,completed):
    df=df.copy(); why=why.copy()
    prev=pd.array([previous.get(str(rid)) for rid in df['Roster ID']],dtype='Int64')
    movement=prev-df['Power rank'].astype('Int64').array
    labels=['N/A' if pd.isna(v) else (f'▲{v}' if v>0 else f'▼{-v}' if v<0 else '—') for v in movement]
    df.insert(1,'Move',labels)
    df['Previous rank']=prev
    df['Rank change']=movement
    df['Movement source']=source
    by_id={str(rid):(pr,mv,label) for rid,pr,mv,label in zip(df['Roster ID'],prev,movement,labels)}
    why['Previous rank']=pd.array([by_id[str(rid)][0] for rid in why['Roster ID']],dtype='Int64')
    why['Rank change']=pd.array([by_id[str(rid)][1] for rid in why['Roster ID']],dtype='Int64')
    why['Move']=[by_id[str(rid)][2] for rid in why['Roster ID']]
    why['Movement source']=source
    for i,row in why.iterrows():
        v=row['Rank change']
        if pd.isna(v): sentence=f'No comparable Week {completed-1} power rank available.'
        elif v==0: sentence=f'Unchanged from Week {completed-1} (#{row["Previous rank"]}).'
        else: sentence=f'{"Up" if v>0 else "Down"} {abs(v)} spot{"s" if abs(v)!=1 else ""} from Week {completed-1} (#{row["Previous rank"]}).'
        if source=='Reconstructed': sentence+=' Prior rank is an estimate reconstructed from historical matchup data.'
        why.at[i,'Explanation']+=' '+sentence
    valid=df.dropna(subset=['Rank change'])
    def movers(sign):
        subset=valid[valid['Rank change']*sign>0]
        if subset.empty: return 'None'
        extreme=(subset['Rank change']*sign).max()
        return ', '.join(f"{r['Team']} ({r['Move']})" for _,r in subset[subset['Rank change']*sign==extreme].iterrows())
    notes=[] if valid.empty else [f'Biggest riser: {movers(1)} | Biggest faller: {movers(-1)}']
    return df,why,notes


def compare_previous(league,rosters,users,weeks,future,players,completed,uid,season,history,df,why):
    lid=str(league['league_id']); source='Unavailable'; previous={}
    snapshot=history.get(history_key(season,lid,completed-1))
    if isinstance(snapshot,dict) and snapshot.get('config')==ranking_config():
        ranks=snapshot.get('ranks')
        if isinstance(ranks,dict) and set(ranks)==set(rank_map(df)) and all(type(v) is int for v in ranks.values()) and sorted(ranks.values())==list(range(1,len(ranks)+1)):
            previous=ranks; source='Saved snapshot'
    notes=[]
    if source=='Saved snapshot':
        notes.append(f'Movement vs W{completed-1}: saved ranking snapshot (as previously calculated; not an official ranking).')
    elif completed>=3:
        try:
            old_rosters=historical_rosters(rosters,weeks[-2])
            prior_df,_,_=analyze(league,old_rosters,users,weeks[:-1],[(completed,weeks[-1])]+future,players,completed-1,uid,False)
            previous=rank_map(prior_df); source='Reconstructed'
            notes.append(f'Movement vs W{completed-1}: reconstructed estimate using scores through W{completed-1} and that week’s matchup player lists. Historical injury, IR/taxi status and prior settings are not available; current player position metadata is used. Week {completed} scores are excluded from the prior ranking.')
        except Exception as e:
            notes.append(f'Movement unavailable: could not reconstruct W{completed-1} ({type(e).__name__}: {e}).')
    else:
        notes.append('Movement unavailable: model requires at least two completed weeks for a ranking.')
    df,why,extras=add_movement(df,why,previous,source,completed)
    return df,why,notes+extras


# ====================== Shareable PNG graphics ======================

def graphic_font(size, bold=False):
    """Find scalable DejaVu fonts, including Matplotlib's pip-bundled copy."""
    from PIL import ImageFont
    filename='DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    candidates=[Path('/usr/share/fonts/truetype/dejavu')/filename,
                Path('/usr/share/fonts/dejavu-sans-fonts')/filename]
    try:
        import matplotlib
        candidates.append(Path(matplotlib.get_data_path())/'fonts'/'ttf'/filename)
    except ImportError:
        pass
    candidates.append(filename)
    for path in candidates:
        try: return ImageFont.truetype(str(path),size)
        except OSError: pass
    raise RuntimeError('DejaVu Sans fonts unavailable. Run the dependency installation cell (including matplotlib), then retry.')


def graphic_text(s):
    # Common emoji rendered as readable text if the standard font lacks them.
    emoji={'🥹':'[Holding back tears]','🏈':'[Football]','🚢':'[Ship]','📞':'[Phone]','🙌':'[Raised hands]'}
    s=''.join(emoji.get(c,c if not (ord(c)>0xFFFF or c in '\ufe0f\u200d') else '') for c in str(s))
    return s.strip() or '[Emoji team]'


def wrap_pixels(draw, text, font, width):
    lines=[]; line=''
    for word in graphic_text(text).split():
        if draw.textlength(word,font=font)>width:
            if line: lines.append(line); line=''
            chunk=''
            for ch in word:
                if chunk and draw.textlength(chunk+ch,font=font)>width:
                    lines.append(chunk); chunk=''
                chunk+=ch
            line=chunk
        else:
            candidate=(line+' '+word).strip()
            if line and draw.textlength(candidate,font=font)>width:
                lines.append(line); line=word
            else: line=candidate
    if line: lines.append(line)
    return lines



def concise_analysis(row, detail, n):
    """Two evidence-based sentences; full explanation remains in text/CSV."""
    labels={'Lineup':'estimated starting lineup','Season scoring':'season scoring',
            'Recent form':'recent scoring','Record':'win-loss record','Depth':'roster depth',
            'Upcoming outlook':'remaining matchup outlook','All-play':'all-play performance',
            'Consistency':'scoring floor'}
    a=labels.get(detail['Best factor'],str(detail['Best factor']).lower())
    b=labels.get(detail['Worst factor'],str(detail['Worst factor']).lower())
    br=int(detail['Best factor rank']); wr=int(detail['Worst factor rank'])
    if br==1 and wr==1:
        lead=f'League-leading {a} supports this rank; even the smallest weighted contributor, {b}, ranks first.'
    elif wr<=max(2,n//3):
        lead=f'{a.capitalize()} (#{br}) drives the rating; even the weakest relative factor, {b}, ranks #{wr}.'
    elif br>n/2:
        lead=f'The strongest weighted factor is {a} (#{br}), while {b} (#{wr}) further limits the score.'
    else:
        lead=f'{a.capitalize()} (#{br}) supports this rank, while {b} (#{wr}) is the biggest relative limitation.'
    delta=float(row['Last 3 PPG'])-float(row['PPG'])
    trend=('Recent scoring is steady against the season average.' if abs(delta)<.15 else
           f'Recent scoring is {abs(delta):.1f} PPG {"above" if delta>0 else "below"} season pace.')
    return lead+' '+trend


def render_graphic(league_name, season, completed, df, why, notes, path, median=False):
    """Option 2: full-width light leaderboard, then three-column analysis.
    Pixel-measured text, dynamic row heights, no clipping or truncation.
    """
    from PIL import Image, ImageDraw
    from functools import lru_cache
    W=2400; margin=48; gutter=22; inner=W-2*margin
    bg='#f4f6f8'; panel='#ffffff'; alt='#e9edf2'; ink='#152538'; muted='#526477'; accent='#087d68'; line='#c9d4df'; red='#b43b45'
    @lru_cache(None)
    def font(s,b=False): return graphic_font(s,b)
    dummy=ImageDraw.Draw(Image.new('RGB',(1,1)))
    def wrap(s,z,w,b=False): return wrap_pixels(dummy,str(s),font(z,b),w)
    def number(v,dec=1,suffix=''): return '—' if pd.isna(v) else f'{float(v):.{dec}f}{suffix}'
    def move_color(s): return accent if s.startswith('▲') else red if s.startswith('▼') else muted
    df=df.sort_values('Power rank').reset_index(drop=True)
    details={str(r['Roster ID']):r for _,r in why.iterrows()}
    metrics=[('REC','Record'),('STAND','Standing'),('PF','PF'),('PPG','PPG'),('LAST 3','Last 3 PPG'),('LINEUP','Lineup est.'),('DEPTH','Depth est.'),('FLOOR','Scoring floor'),('ALL-PLAY','All-play %'),('H2H WIN','Next H2H win %')]
    cols=[('RK',70),('MOVE',105),('TEAM',420),('POWER',110)]+[(lab,125 if key in ('PF','All-play %','Next H2H win %') else 100) for lab,key in metrics]
    scale=inner/sum(w for _,w in cols); widths=[w*scale for _,w in cols]
    positions=[margin+sum(widths[:i]) for i in range(len(cols))]
    # Premeasure every title, name, row and paragraph. Draw only after canvas size is known.
    title=wrap(league_name,48,inner,True)
    top=76+len(title)*58+56
    table_y=top; y=table_y+54; table_plan=[]
    for _,r in df.iterrows():
        name_lines=wrap(r['Team'],27,widths[2]-24,True)
        row_h=max(58,20+len(name_lines)*33)
        table_plan.append((r,name_lines,y,row_h)); y+=row_h
    analysis_y=y+20; y=analysis_y+55
    cw=(inner-2*gutter)/3; story_plan=[]
    for j in range(0,len(df),3):
        group=[]
        for i,(_,r) in enumerate(df.iloc[j:j+3].iterrows()):
            d=details[str(r['Roster ID'])]; x=margin+i*(cw+gutter)
            name_lines=wrap(r['Team'],26,cw-82,True)
            desc=wrap(concise_analysis(r,d,len(df)),24,cw-12)
            name_h=max(38,len(name_lines)*32+6); h=12+name_h+len(desc)*31+15
            group.append((r,x,name_lines,desc,name_h,h))
        rh=max(g[-1] for g in group)
        for g in group: story_plan.append((y,*g))
        y+=rh
    src=str(df['Movement source'].iloc[0]) if len(df) else 'Unavailable'
    src_text={'Saved snapshot':f'Movement vs W{completed-1}: saved ranking snapshot.',
              'Reconstructed':f'Movement vs W{completed-1}: reconstructed estimate; past injury and reserve/taxi status may differ.',
              'Unavailable':'Movement: N/A where a comparable prior rank is unavailable.'}.get(src,src)
    footer=['Power score / 100 = weighted league-relative percentiles. Lineup, depth and remaining H2H win outlook are estimates.',
            src_text+' Current roster/player metadata can differ from the selected week. Standings are modeled.']
    if any('roster strength/depth unavailable' in s for s in notes): footer.append('Roster estimates excluded; remaining weights redistributed.')
    if any('Upcoming outlook omitted' in s for s in notes): footer.append('Upcoming outlook omitted; remaining weights redistributed.')
    footer_lines=[l for s in footer for l in wrap(s,20,inner)]
    footer_y=y+10; H=math.ceil(footer_y+16+len(footer_lines)*29+15)
    img=Image.new('RGB',(W,H),bg); draw=ImageDraw.Draw(img)
    def text(x,y,s,z=24,b=False,c=ink,anchor='la'):
        draw.text((round(x),round(y)),str(s),font=font(z,b),fill=c,anchor=anchor)
    def fit(x,y,s,w,z=23,b=False,c=ink,anchor='ma'):
        while dummy.textlength(str(s),font=font(z,b))>w and z>12: z-=1
        if dummy.textlength(str(s),font=font(z,b))>w: raise ValueError(f'Table cell too wide: {s}')
        text(x,y,s,z,b,c,anchor)
    def rect(x,y,w,h,fill): draw.rounded_rectangle((round(x),round(y),round(x+w),round(y+h)),radius=7,fill=fill)
    def sep(x,y,w): draw.line((round(x),round(y),round(x+w),round(y)),fill=line,width=2)
    draw.rectangle((0,0,W,8),fill=accent)
    text(margin,35,'FANTASY FOOTBALL  /  POWER RANKINGS',24,True,accent)
    text(W-margin,35,f'WEEK {completed}  /  {season}',24,True,muted,'ra')
    yy=76
    for t in title: text(margin,yy,t,48,True); yy+=58
    text(margin+2,yy+8,f'Through Week {completed}  •  {len(df)} teams  •  '+('H2H + median' if median else 'H2H only'),24,False,muted)
    rect(margin,table_y,inner,48,alt)
    for i,((lab,_),x,w) in enumerate(zip(cols,positions,widths)):
        if i==2: text(x+12,table_y+12,lab,20,True,muted)
        else: fit(x+w/2,table_y+12,lab,w-8,20,True,muted)
    for i,(r,names,y,rh) in enumerate(table_plan):
        rect(margin,y,inner,rh-4,panel if i%2==0 else alt)
        vals=[str(int(r['Power rank'])),str(r['Move']),r['Team'],number(r['Power score'])]
        for lab,key in metrics:
            vals.append(str(r[key]) if key=='Record' else f"#{int(r[key])}" if key=='Standing' else number(r[key],2 if key=='PF' else 1,'%' if key in ('All-play %','Next H2H win %') else ''))
        for k,(v,x,w) in enumerate(zip(vals,positions,widths)):
            if k==2:
                ny=y+(rh-4-len(names)*33)/2
                for name_line in names: text(x+12,ny,name_line,27,True); ny+=33
            else:
                c=accent if k in (0,3) else move_color(v) if k==1 else ink
                if k==8 and not pd.isna(r['Last 3 PPG']) and not pd.isna(r['PPG']): c=accent if r['Last 3 PPG']>r['PPG'] else red if r['Last 3 PPG']<r['PPG'] else ink
                fit(x+w/2,y+(rh-4)/2-15,v,w-8,27 if k in (0,3) else 23,k in (0,3),c)
    text(margin,analysis_y,'TEAM ANALYSIS',30,True,accent)
    for y,r,x,names,desc,name_h,h in story_plan:
        sep(x,y,cw); text(x+6,y+12,f"#{int(r['Power rank']):02d}",27,True,accent)
        ny=y+12
        for t in names: text(x+76,ny,t,26,True); ny+=32
        yy=y+12+name_h
        for t in desc: text(x+6,yy,t,24); yy+=31
        assert yy<=y+h
    sep(margin,footer_y,inner); yy=footer_y+13
    for t in footer_lines: text(margin,yy,t,20,False,muted); yy+=29
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); img.save(path,optimize=True)
    return path


def main():
    graphic_font(25); graphic_font(25, True)
    print('Graphics fonts ready.')
    username=input('Sleeper username: ').strip()
    if not username: raise ValueError('Enter a Sleeper username')
    state=api('/state/nfl'); default_year=int(state.get('season') or 2026)
    season=ask_int(f'NFL season [{default_year}]: ',2017,2100,default_year)
    completed=ask_int('Last fully completed regular-season week: ',2,18)
    user=api('/user/'+quote(username,safe='')); uid=str(user['user_id'])
    leagues=api(f'/user/{uid}/leagues/nfl/{season}')
    print(f'Found {len(leagues)} leagues. Loading player metadata once...')
    try: players=api('/players/nfl')
    except Exception as e: print(f'Player metadata unavailable: {e}'); players={}
    history=load_history()
    if history: print(f'Loaded {len(history)} saved league/week snapshots from {HISTORY_PATH}.')
    else: print('No saved ranking history. Previous-week ranks will be reconstructed where possible.')
    report=[]; combined=[]; explanations=[]; errors=[]
    graphics_dir=Path(f"power_rankings_graphics_{season}_W{completed}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}")
    graphics=[]; graphic_errors=[]
    caveat='Current roster snapshot; historical league-scored player points are used as forward-looking proxies, not live expert projections. No NFL bye-week/opponent projection or injury-return forecasting. Current injury flags may change. Recent form uses up to 3 completed weeks. All-play measures H2H only. Scoring floor = 25th percentile of historical team points. Power scores are league-relative weighted percentiles, not playoff probabilities. Custom seeding and unusual lineup rules may differ. Future H2H odds are heuristic normal-score estimates, not calibrated betting odds. Use the latest fully completed week for current rankings.'
    for league in leagues:
        lid=str(league['league_id']); nm=league.get('name',lid)
        try:
            if league.get('status') in {'pre_draft','drafting'}: raise ValueError('Draft not complete')
            end=int((league.get('settings') or {}).get('playoff_week_start') or 15)-1
            if not 2<=completed<=end: raise ValueError(f'Baseline must be within regular season (ends W{end})')
            rosters=api(f'/league/{lid}/rosters'); users={str(u['user_id']):u for u in api(f'/league/{lid}/users')}
            weeks=[api(f'/league/{lid}/matchups/{w}') for w in range(1,completed+1)]
            future=[]
            for w in range(completed+1,end+1):
                try: future.append((w,api(f'/league/{lid}/matchups/{w}')))
                except Exception: future.append((w,[]))
            df,why,notes=analyze(league,rosters,users,weeks,future,players,completed,uid,season==default_year)
            df,why,movement_notes=compare_previous(league,rosters,users,weeks,future,players,completed,uid,season,history,df,why)
            notes+=movement_notes
            history[history_key(season,lid,completed)]={'config':ranking_config(),'ranks':rank_map(df)}
            visible=df.drop(columns=['Roster ID','Previous rank','Rank change','Movement source'])
            display(Markdown(f'## {nm} — through Week {completed}')); display(visible)
            for note in notes: print(note)
            for desc in why['Explanation']: print('\n'+desc)
            report.append(f'{nm} | Through W{completed}\n'+'\n'.join(notes)+'\n\n'+visible.to_string(index=False)+'\n\n'+'\n\n'.join(why['Explanation']))
            combined.append(df.assign(League=nm,League_ID=lid)); explanations.append(why.assign(League=nm,League_ID=lid))
            try:
                slug=re.sub(r'[^a-zA-Z0-9]+','_',nm).strip('_')[:70] or 'league'
                file=graphics_dir/f'{slug}_{lid}_W{completed}.png'
                render_graphic(nm,season,completed,df,why,notes,file,median=bool(int((league.get('settings') or {}).get('league_average_match') or 0)))
                graphics.append(file); print(f'Saved graphic: {file}')
            except Exception as e:
                msg=f'{nm}: {type(e).__name__}: {e}'; graphic_errors.append(msg); print('Graphic failed:',msg)
        except Exception as e:
            msg=f'{nm}: {type(e).__name__}: {e}'; errors.append(msg); print('Skipped:',msg)
    Path('all_leagues_power_rankings.txt').write_text(caveat+'\n\n'+'\n\n'.join(report)+'\n\nWarnings:\n'+'\n'.join(errors),encoding='utf-8')
    if combined:
        save_history(history)
        pd.concat(combined,ignore_index=True).to_csv('power_rankings.csv',index=False)
        pd.concat(explanations,ignore_index=True).to_csv('power_ranking_explanations.csv',index=False)
    print('\n'+caveat+'\nSaved all_leagues_power_rankings.txt and CSVs for successful leagues. Keep power_rankings_history.json to compare against saved ranks next week.')
    if graphics:
        archive=Path(f'power_rankings_graphics_{season}_W{completed}.zip')
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for p in graphics: z.write(p,p.name)
        print(f'\nSaved {len(graphics)} PNGs in {archive}. Download the ZIP from the Colab Files panel.')
        try:
            from IPython.display import FileLink
            display(FileLink(str(archive)))
            display(FileLink(str(HISTORY_PATH)))
        except Exception: pass
        try:
            from google.colab import files
            files.download(str(archive))
        except Exception: pass
    if graphic_errors: print('Graphic warnings:\n'+'\n'.join(graphic_errors))

if __name__=='__main__': main()
