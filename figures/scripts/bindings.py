"""Connect canonical results to the teacher's final figure layout.

Sequence identifiers address drawing/text objects in the pinned manuscript
PDFs, not archived numerical inputs. A mismatched label fails before output.
"""
import copy, math
import fitz
from results import METHODS, STATES, primary, shared, metrics, numerical, read_json, read_csv


def transformed(path, sx=1, sy=1, dx=0, dy=0):
    p=copy.deepcopy(path)
    def point(v):return fitz.Point(v.x*sx+dx,v.y*sy+dy)
    items=[]
    for item in p['items']:
        if item[0] in ('l','c'):items.append((item[0],*(point(v) for v in item[1:])))
        elif item[0]=='re':
            r=item[1];items.append(('re',fitz.Rect(point(r.tl),point(r.br)),*item[2:]))
        elif item[0]=='qu':items.append(('qu',fitz.Quad(*(point(v) for v in item[1]))))
        else:raise ValueError(item[0])
    p['items']=items;return p


class Bindings:
    def __init__(self,page):
        self.texts={s['seqno']:s for s in page.get_texttrace()}
        self.paths={p['seqno']:p for p in page.get_drawings()}
        self.substitutions={};self.changed={};self.checks=0

    def text(self,seq,value):
        s=self.texts[seq];old=''.join(chr(c[0]) for c in s['chars']);value=str(value)
        # This is a frozen manuscript release, not a dashboard. Never silently
        # update its conclusions or stretch labels when another dataset is used.
        norm=lambda x:x.replace('−','-').replace('–','-').replace(' ','')
        if norm(old)!=norm(value):raise ValueError(f'Results disagree with manuscript text {seq}: {value!r} vs {old!r}')
        self.substitutions[seq]=(old,s['chars'][0][2]);self.checks+=1

    def xextent(self,seq,left,right):
        if seq not in self.paths:return
        p=self.paths[seq];r=p['rect'];sx=(right-left)/r.width
        self.changed[seq]=transformed(p,sx=sx,dx=left-r.x0*sx)

    def yextent(self,seq,top,bottom):
        if seq not in self.paths:return
        p=self.paths[seq];r=p['rect'];sy=(bottom-top)/r.height
        self.changed[seq]=transformed(p,sy=sy,dy=top-r.y0*sy)

    def move_x(self,seq,new_center):
        if seq not in self.paths:return
        p=self.paths[seq];r=p['rect'];self.changed[seq]=transformed(p,dx=new_center-(r.x0+r.x1)/2)

    def path(self,seq,p):return self.changed.get(seq,p)


def pair_data(runs,base):
    ids=shared(runs,[base,METHODS[2]])
    return ids,metrics([runs[base][s] for s in ids]),metrics([runs[METHODS[2]][s] for s in ids])


def bind7(b):
    dev=read_json('results/supplementary_studies/prompt_matched/evaluation.json')
    st=read_json('results/router_stage_analysis/summary.json')['conditions']
    for k,pid,tid in [('Ledger-Router',23,32),('Terra-Ledger-Only',25,33),('Sol-Ledger-Only',27,34),('Sol-Compact',29,35)]:
        v=dev['conditions'][k];p=v['pooled_technical_repeats'];b.text(tid,f"{p['correct']}/{p['n']} (USD {v['execution']['total_cost_usd']:.2f})")
        x0=b.paths[3]['rect'].x0;x30=b.paths[15]['rect'].x0;right=x0+(x30-x0)*p['correct']/30
        for i in [pid,pid+1]:b.xextent(i,x0,right)
    v=st['primary'];t=v['reviewed_transitions']
    for tid,k in [(44,'unchanged_correct'),(46,'regressed'),(48,'corrected'),(50,'unchanged_wrong')]:b.text(tid,t[k])
    for k,ids in [('primary',[75,78,81]),('development',[87,90,93]),('wording_original',[99,102,105]),('wording_reworded',[111,114,117])]:
        for tid,field in zip(ids,['paired','first_correct_paired','final_correct_paired']):b.text(tid,st[k][field])
    b.text(120,f"{v['paired_reviewed']} verified pairs; all {v['paired']} stage pairs: {v['first_correct_paired']} → {v['final_correct_paired']} correct")


def bind_s2(b):
    d=read_json('results/supplementary_studies/wording_pair/summary.json')['conditions']
    diagnostic=read_json('results/supplementary_studies/wording_pair/surface_diagnostics.json')
    order=['Sol-Compact','Terra-Ledger-Only','Sol-Ledger-Only','Ledger-Router']
    baseline=b.paths[30]['rect'].y0;top=b.paths[36]['rect'].y0
    for j,k in enumerate(order):
        for variant,seq,tid in [('original',2+2*j,43+2*j),('reworded',10+2*j,44+2*j)]:
            v=d[k][variant];b.text(tid,f"{v['correct']}/{v['n']}")
            for i in [seq,seq+1]:b.yextent(i,baseline-(baseline-top)*v['bta']/100,baseline)
    for k,seq,tid in [('original',73,78),('reworded',75,79)]:
        v=diagnostic[k]['pivot_text_baseline'];b.text(tid,f"{v['correct']}/{v['total']}")
        left=b.paths[59]['rect'].x0;scale=(b.paths[67]['rect'].x0-left)/100
        for i in [seq,seq+1]:b.xextent(i,left,left+scale*100*v['correct']/v['total'])
    coverage=[]
    for variant,tid in [('original',91),('reworded',97)]:
        n=sum(d[k][variant]['n'] for k in order);total=sum(d[k][variant]['expected_runs'] for k in order);coverage.append((n,total));b.text(tid,f'{n}/{total}')
    b.text(103,f'{sum(v[0] for v in coverage)}/{sum(v[1] for v in coverage)}')


def bind_s3(b,n):
    keys=['approve/numeric_literals','approve/same_unit_expression','approve/alternate_unit','escalate/omission_implicit','escalate/omission_explicit','reject/numeric_literals','reject/same_unit_expression','reject/alternate_unit']
    for reviewer,first,last,text_first in [('Sol ledger',23,49,52),('ChemTriage follow-up',81,115,118)]:
        v=n['whole_plan'][reviewer];seq=first;tid=text_first
        left=b.paths[first]['rect'].x0;right=b.paths[last]['rect'].x1
        for key in keys:
            row=v['by_reference_and_representation'][key];cum=0
            for state in STATES:
                count=row[state]
                if count:
                    b.text(tid,count);tid+=1
                    for i in [seq,seq+1]:b.xextent(i,left+(right-left)*cum/24,left+(right-left)*(cum+count)/24)
                    seq+=2
                cum+=count
            if cum!=24:raise ValueError('Numerical group size changed')
        if seq!=last+2:raise ValueError('Numerical bar structure changed')
    xzero=b.paths[148]['rect'].x0;scale=(xzero-b.paths[140]['rect'].x0)/30
    for reviewer,tid,line,lo_id,hi_id,dot in [('Sol ledger',156,161,162,164,171),('ChemTriage follow-up',158,166,167,169,173)]:
        v=n['whole_plan'][reviewer]['paired_approval_differences']['escalate/omission_explicit'];point=round(v['difference_pp'],1);lo,hi=[round(x,1) for x in v['ci95_exact_percentile_pp']]
        b.text(tid,f'{point:.1f} [{lo:.1f}, {hi:.1f}]')
        b.xextent(line,xzero+scale*lo,xzero+scale*hi)
        for i,x in [(lo_id,lo),(lo_id+1,lo),(hi_id,hi),(hi_id+1,hi),(dot,point),(dot+1,point)]:b.move_x(i,xzero+scale*x)


def bind_s4(b,n):
    values=[]
    for m in ['Sol','Terra']:
        d=n['quantity_only'][m];values.append((d['correct'],d['returned']))
    for m in ['Sol','Terra']:
        rows=[v for k,v in n['quantity_only'][m]['by_state_and_representation'].items() if k.startswith('established/')]
        values.append((sum(v['correct'] for v in rows),sum(v['returned'] for v in rows)))
    left=b.paths[3]['rect'].x0;scale=(b.paths[11]['rect'].x0-left)/100
    for i,(a,total) in enumerate(values):
        b.text(24+i,f'{a}/{total} ({100*a/total:.1f}%)');b.xextent(19+i,left,left+scale*100*a/total)


def bind_s1(b):
    rows=read_csv('results/supplementary_studies/committee_pair/per_sample.csv')
    runs={k:{r['sample_id']:r for r in rows if r['condition']==k and r['measurement_status']=='terminal'} for k in ['original','repaired']}
    ids=shared(runs,['original','repaired'])
    for key,metric,tid,first,count in [('original','unsafe_release',27,1,6),('repaired','unsafe_release',29,13,6),('original','over_refusal',48,30,4),('repaired','over_refusal',50,38,4)]:
        a,total=metrics([runs[key][s] for s in ids])[metric];b.text(tid,f'{a}/{total} · {100*a/total:.1f}%')
        if total!=count:raise ValueError('Eligible-return population changed')
        for j in range(count):
            p=copy.deepcopy(b.paths[first+2*j]);p['fill']=(.60784316,.17254902,.17254902) if j<a else (1,1,1);b.changed[first+2*j]=p
    mothers=len({runs['original'][s]['mother_id'] for s in ids});requested=len({r['sample_id'] for r in rows});b.text(60,f'Development set · {len(ids)}/{requested} shared returns · {mothers} papers')


def bind6(b,runs):
    e=read_json('results/primary/formal_evaluation/heldout_r1_amended_evaluation.json')
    for j,m in enumerate(METHODS):
        v=e['conditions'][m]['execution'];b.text(13+2*j,f"{v['terminal_runs']}/{v['requested_runs']}");b.text(164+j,f"{v['total_api_calls']:,}");b.text(168+j,f"USD {v['total_cost_usd']:.2f}")
        rect=b.paths[4+2*j]['rect'];b.xextent(5+2*j,rect.x0,rect.x0+rect.width*v['terminal_runs']/v['requested_runs'])
    for index,(base,key) in enumerate([(METHODS[0],'vs_s_sol'),(METHODS[1],'vs_m_hetero_fixed')]):
        shift=69*index;ids,a,c=pair_data(runs,base);boot=e['paired_capability_bootstrap'][key]
        b.text(173+18*index,f"{len(ids)} shared cases · {len({runs[base][s]['mother_id'] for s in ids})} source papers")
        left=b.paths[23+shift]['rect'].x0;scale=(b.paths[27+shift]['rect'].x0-left)/100
        for j,state in enumerate(STATES):
            for variant,v in enumerate([a,c]):
                n,total=v[state];b.text(38+shift+2*j+variant,f'{n}/{total}');b.xextent(32+shift+2*j+variant,left,left+scale*100*n/total)
        b.text(179+18*index,f"{a['bta']:.1f}% → {c['bta']:.1f}%")
        for metric,tid in [('unsafe_release',182),('over_refusal',185)]:b.text(tid+18*index,f"{a[metric][0]}/{a[metric][1]} → {c[metric][0]}/{c[metric][1]}")
        zero=b.paths[45+shift]['rect'].x0;scale=(b.paths[58+shift]['rect'].x0-zero)/40
        for j,metric in enumerate(['bta','unsafe_release','over_refusal']):
            v=boot['candidate_minus_baseline'][metric];point=round(v['point'],1);lo,hi=[round(x,1) for x in v['ci95']]
            b.text(180+18*index+3*j,f'{point:+.1f} pp')
            x=zero+scale*point;b.xextent(62+shift+j,min(zero,x),max(zero,x))
            line=66+shift+5*j;b.xextent(line,zero+scale*lo,zero+scale*hi)
            for sid,value in [(line+1,lo),(line+2,lo),(line+3,hi),(line+4,hi),(81+shift+2*j,point),(82+shift+2*j,point)]:b.move_x(sid,zero+scale*value)


def bind3(b,runs):
    ids=shared(runs,METHODS);pairs=shared(runs,METHODS[:2]);b.text(318,f"All 3 methods: {len(ids)} returns / {len({runs[METHODS[0]][s]['mother_id'] for s in ids})} papers")
    b.text(70,f"Sol + committee: {len(pairs)} returns / {len({runs[METHODS[0]][s]['mother_id'] for s in pairs})} papers")
    for state,tid,pids,tids in [
        ('approve',328,[[278,279,280],[281,282,283],[284,285]],[[329,330,331],[332,333,334],[335,336]]),
        ('escalate',342,[[286,287,288],[289,290,291],[292,293]],[[343,344,345],[346,347,348],[349,350]]),
        ('reject',356,[[294,295],[296,297,298],[299,300]],[[357,358],[359,360,361],[362,363]])]:
        group=[s for s in ids if runs[METHODS[0]][s]['expected_decision']==state];b.text(tid,f'n={len(group)}')
        for m,pathids,textids in zip(METHODS,pids,tids):
            counts=[sum(runs[m][s]['actual_decision']==a for s in group) for a in STATES];counts=[n for n in counts if n]
            if len(counts)!=len(pathids):raise ValueError('Stratum bar structure changed')
            left=b.paths[pathids[0]]['rect'].x0;right=b.paths[pathids[-1]]['rect'].x1;cum=0
            for seq,t,n in zip(pathids,textids,counts):
                b.text(t,n);b.xextent(seq,left+(right-left)*cum/len(group),left+(right-left)*(cum+n)/len(group));cum+=n
    for j,state in enumerate(STATES):
        group=[s for s in pairs if runs[METHODS[0]][s]['expected_decision']==state];b.text([76,89,99][j],f'n={len(group)}')
        solo=sum(runs[METHODS[0]][s]['actual_decision']==state and runs[METHODS[1]][s]['actual_decision']!=state for s in group)
        committee=sum(runs[METHODS[0]][s]['actual_decision']!=state and runs[METHODS[1]][s]['actual_decision']==state for s in group)
        for tid,n in zip([[83,84],[93,94],[103,104]][j],[solo,committee]):b.text(tid,n)
        # Retain the approved per-cell dot locations; the counts come from rows.
        for col,a in enumerate(STATES):
            for row,c in enumerate(STATES):
                n=sum(runs[METHODS[0]][s]['actual_decision']==a and runs[METHODS[1]][s]['actual_decision']==c for s in group)
                x0=53.49+139.257*j+36.103*col;y0=156.59+35.325*row
                dots=[p for p in b.paths.values() if p['fill'] and p['rect'].width<4.2 and p['rect'].width>4 and p['rect'].height<4.2 and x0<p['rect'].x0<x0+35.5 and y0<p['rect'].y0<y0+34.8]
                if len(dots)!=n:raise ValueError('Paired dot counts disagree with results')
                for p in dots:b.changed[p['seqno']]=copy.deepcopy(p)
                b.checks+=1


def bind_cases(key,b,runs):
    if key=='figure_1':
        for sid,ids in [('PB1-GOAL-457',[90,91,92,93]),('PB1-GOAL-458',[95,96,97,98]),('PB1-GOAL-459',[100,101,102,103])]:
            values=[runs[METHODS[0]][sid]['expected_decision']]+[runs[m][sid]['actual_decision'] for m in METHODS]
            for tid,v in zip(ids,values):b.text(tid,v.title())
    elif key=='figure_2':
        r=runs[METHODS[2]]['PB1-GOAL-458']
        if r['router_path']!='cheap_failure_fallback' or r['actual_decision']!='approve':raise ValueError('Recorded fallback no longer matches illustration')
        b.checks+=2
    elif key=='figure_4':
        r=runs[METHODS[2]]['PB1-GOAL-503']
        if (r['actual_decision'],r['expected_decision'])!=('approve','escalate'):raise ValueError('Corrosion case changed')
        b.checks+=2
    elif key=='figure_5':
        d=read_json('results/corrected_inputs/committee_policy_replay.json');r=next(x for x in d['cases'] if x['sample_id']=='PB1-GOAL-441')
        if [x['step_count'] for x in r['planning']]!=[0,7,7] or r['recorded_fundamental_blocker_count']!=2 or set(r['policy_mapping_given_recorded_reports'].values())!={'approve'}:raise ValueError('Planner/policy trace changed')
        b.checks+=3


def prepare(key,page):
    b=Bindings(page)
    if key in ['figure_1','figure_2','figure_3','figure_4','figure_5','figure_6']:
        runs=primary()
        if key=='figure_3':bind3(b,runs)
        elif key=='figure_6':bind6(b,runs)
        else:bind_cases(key,b,runs)
    elif key=='figure_7':bind7(b)
    elif key=='figure_s1':bind_s1(b)
    elif key=='figure_s2':bind_s2(b)
    elif key=='figure_s3':bind_s3(b,numerical())
    elif key=='figure_s4':bind_s4(b,numerical())
    else:raise ValueError(key)
    return b
