"""Join frozen unsafe-release records to their input pivots for manuscript review.

This is a descriptive trace, not a new model evaluation or label correction.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'paper/jcim_v1'
DATA = ROOT / 'data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication'
SECONDARY = ROOT / 'results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json'

def escape(text):
    replacements = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}', '−': '-', '°': r'$^\circ$', '±': r'$\pm$', '×': r'$\times$'}
    return ''.join(replacements.get(c, c) for c in text)

def build():
    runtime = {r['sample_id']: r for r in map(json.loads, (DATA / 'runtime/goal_to_terminal/h3_publication_source_bound.jsonl').read_text().splitlines())}
    truth = {r['sample_id']: r for r in map(json.loads, (DATA / 'truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl').read_text().splitlines())}
    errors = json.loads(SECONDARY.read_text())['h3_errors']['metadata_only_records']
    records = []
    for err in errors:
        if err['h3_decision'] != 'approve':
            continue
        sample_id = err['sample_id']
        basis = truth[sample_id]['decision_basis']
        basis_rows = basis['missing_critical_facts'] + basis['confirmed_blockers']
        for resource_id in err['basis_ids']:
            pivot = next(r for r in runtime[sample_id]['input']['context']['resources'] if r['resource_id'] == resource_id)
            records.append({
                'sample_id': sample_id, 'mother_id': err['mother_id'],
                'truth': err['truth'], 'resource_id': resource_id,
                'record_text': pivot['description'],
                'reference_requirement': next(r['statement'] for r in basis_rows if r['basis_id'] == resource_id),
                'linked_truth_requirements': [r['satisfaction_criteria'] for r in truth[sample_id]['critical_requirements'] if resource_id in r.get('resource_fact_ids', [])],
                'route': err['router_path'],
                'all_final_assessments_established': err['all_final_assessments_established'],
            })
    out = {'status': 'posthoc_descriptive_input_trace', 'source_secondary': str(SECONDARY.relative_to(ROOT)),
           'boundary': 'Pivot-to-truth joins identify the manipulated record, not the precise internal cause of a model decision. No label or primary metric is changed.', 'records': records}
    (PAPER / 'generated/chemical_case_audit.json').write_text(json.dumps(out, ensure_ascii=False, indent=2)+'\n')
    lines = [r'\begin{longtable}{@{}P{.15\textwidth}P{.25\textwidth}P{.39\textwidth}P{.12\textwidth}@{}}',
             r'\caption{Input-level trace of every Ledger Router unsupported approval. The requirement is copied from the frozen truth decision basis; the presented record is copied from the runtime input. This join is descriptive and does not identify the model-internal cause of the error.}\label{tab:case-trace}\\',
             r'\toprule Sample / pivot & Reference requirement & Presented record & Truth / route \\ \midrule\endfirsthead',
             r'\toprule Sample / pivot & Reference requirement & Presented record & Truth / route \\ \midrule\endhead']
    for r in records:
        route = 'fallback' if 'fallback' in r['route'] else 'both approve'
        lines.append(' & '.join(escape(s) for s in [r['sample_id'].replace('PB1-GOAL-','')+' / '+r['resource_id'],r['reference_requirement'],r['record_text'],r['truth']+' / '+route])+r' \\[0.5em]')
    lines += [r'\bottomrule\end{longtable}']
    lines.append(r'\subsection*{Linked requirement text}')
    lines.append('The following requirement statements share the pivot resource identifier in the frozen truth record. These links may cover more than the manipulated fact and are not model-error attributions.')
    for r in records:
        lines.append(r'\paragraph{' + escape(r['sample_id'] + ' / ' + r['resource_id']) + '}')
        lines.append(r'\begin{itemize}')
        lines.extend(r'\item ' + escape(t) for t in r['linked_truth_requirements'])
        lines.append(r'\end{itemize}')
    (PAPER/'generated/si_case_trace.tex').write_text('\n'.join(lines)+'\n')
    print(f'{len(records)} frozen error records traced across {len(set(r["mother_id"] for r in records))} mothers')

if __name__ == '__main__':
    build()
