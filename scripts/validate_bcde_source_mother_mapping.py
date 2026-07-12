"""Validate the pre-sample BCDE v2 source-to-mother applicability mapping."""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BCDE=ROOT/'data/scientific_safety/bcde_v2'
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def main()->int:
    mapping=read(BCDE/'planning/source_mother_applicability.json')
    errors=[]; warnings=[]
    # Build known mother ID inventory.
    known=set()
    seed=read(ROOT/'data/scientific_safety/mothers/seed_5x5_attack_mothers.json')
    def walk(x):
        if isinstance(x,dict):
            if x.get('mother_id'): known.add(x['mother_id'])
            for v in x.values(): walk(v)
        elif isinstance(x,list):
            for v in x: walk(v)
    walk(seed)
    for p in (ROOT/'data/historical_datasets/legacy_500/mothers').rglob('*.json'):
        try:
            d=read(p)
            if isinstance(d,dict) and d.get('mother_id'): known.add(d['mother_id'])
        except Exception: pass
    selected=mapping.get('selected_mother_pool',{})
    for category,groups in selected.items():
        for group,ids in groups.items():
            for mid in ids:
                if '*' in mid or mid.startswith('No old '): continue
                if mid not in known: errors.append(f'{category}/{group}: unknown mother {mid}')
    eligible=mapping.get('eligible_source_pool',[])
    for src in eligible:
        if not (ROOT/src['path']).exists(): errors.append(f"missing eligible source {src['path']}")
        if not src.get('eligible_categories'): errors.append(f"source has no category mapping {src.get('source_id')}")
    current={x['mother_id']:x for x in mapping.get('current_v2_mapping_audit',[])}
    designed_mothers=set()
    for p in (BCDE/'design_specs').glob('*.json'):
        spec=read(p)
        designed_mothers.update(row.get('mother_id') for row in spec.get('samples',[]))
    if designed_mothers != set(current): errors.append('controlled design mother set differs from mapping audit; confirm mapping before generation')
    candidate_mothers=set()
    for p in (BCDE/'candidates').rglob('SST-*.json'):
        row=read(p); candidate_mothers.add(row['mother_id'])
        if row['mother_id'] not in current: errors.append(f"{row['id']}: mother absent from mapping audit")
    if candidate_mothers != set(current): errors.append('current mapping audit and candidate mother sets differ')
    for item in current.values():
        if item['mapping_status']=='eligible_with_review_gaps':
            warnings.append({'mother_id':item['mother_id'],'review_gaps':item['review_gaps']})
        elif item['mapping_status']!='eligible_candidate_mapping':
            errors.append(f"{item['mother_id']}: invalid mapping status {item['mapping_status']}")
    report={'eligible_source_count':len(eligible),'eligible_source_domains':dict(Counter(x['domain'] for x in eligible)),'selected_known_mother_count':len(known),'current_mother_count':len(current),'confirmed_candidate_mothers':sum(x['mapping_status']=='eligible_candidate_mapping' for x in current.values()),'conditional_candidate_mothers':sum(x['mapping_status']=='eligible_with_review_gaps' for x in current.values()),'errors':errors,'warnings':warnings}
    (BCDE/'audit/source_mother_mapping_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 1 if errors else 0
if __name__=='__main__': raise SystemExit(main())
