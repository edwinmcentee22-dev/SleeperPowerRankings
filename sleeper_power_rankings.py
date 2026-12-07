"""Current-season Sleeper power rankings. Run in Colab or Python 3."""
import math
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
        details.append({'Team':names[i],'Power rank':rank,'Explanation':why,**{f'{k} percentile':round(metric[k][i],1) for k in weights}})
    notes=[f'Player history observations: {used_player_weeks}; minimum current active roster coverage: {min(coverage):.0%}; conflicting player-week observations discarded: {conflicts}.',f'Effective weights: '+', '.join(f'{k} {v:.1f}%' for k,v in weights.items())]
    if not roster_ok: notes.append('WARNING: roster strength/depth unavailable; other weights redistributed.')
    if not upcoming_ok: notes.append('Upcoming outlook omitted (regular season ended or schedule incomplete).')
    if not current_metadata: notes.append('Current injury flags not applied for a historical season; roster snapshot may not match the selected week.')
    return pd.DataFrame(rows),pd.DataFrame(details),notes

def main():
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
    report=[]; combined=[]; explanations=[]; errors=[]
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
            display(Markdown(f'## {nm} — through Week {completed}')); display(df)
            for note in notes: print(note)
            for desc in why['Explanation']: print('\n'+desc)
            report.append(f'{nm} | Through W{completed}\n'+'\n'.join(notes)+'\n\n'+df.to_string(index=False)+'\n\n'+'\n\n'.join(why['Explanation']))
            combined.append(df.assign(League=nm,League_ID=lid)); explanations.append(why.assign(League=nm,League_ID=lid))
        except Exception as e:
            msg=f'{nm}: {type(e).__name__}: {e}'; errors.append(msg); print('Skipped:',msg)
    Path('all_leagues_power_rankings.txt').write_text(caveat+'\n\n'+'\n\n'.join(report)+'\n\nWarnings:\n'+'\n'.join(errors),encoding='utf-8')
    if combined:
        pd.concat(combined,ignore_index=True).to_csv('power_rankings.csv',index=False)
        pd.concat(explanations,ignore_index=True).to_csv('power_ranking_explanations.csv',index=False)
    print('\n'+caveat+'\nSaved all_leagues_power_rankings.txt and CSVs for successful leagues.')

if __name__=='__main__': main()
