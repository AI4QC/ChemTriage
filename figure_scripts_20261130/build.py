#!/usr/bin/env python3
"""Reproduce the existing 7+4 manuscript figures, using canonical results.

Use --check for a read-only source/layout consistency check. Use --out DIR
only when PDF output is wanted. No figures or data are bundled with this code.
"""
import argparse,hashlib
from pathlib import Path
import fitz
from reference_files import REFERENCES
from results import REPO
from bindings import prepare
from pdf_layout import replay


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--check',action='store_true')
    g.add_argument('--out',type=Path)
    args=p.parse_args()
    if args.out:
        out=args.out.resolve()
        protected=[REPO/'figures',REPO/'results',Path(__file__).resolve().parent]
        if out==REPO or any(out==d or d in out.parents for d in protected):
            raise ValueError('Choose a separate output directory outside existing figures/results/scripts')
        out.mkdir(parents=True,exist_ok=True)
    checked=[]
    # Complete validation for all figures before writing any output.
    for key,v in REFERENCES.items():
        src=REPO/v['path'];raw=src.read_bytes()
        if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=v['sha']:
            raise ValueError(f'{key}: manuscript layout has changed; review bindings first')
        with fitz.open(src) as d:
            if len(d)!=1:raise ValueError(f'{key}: expected a single-page manuscript figure')
            b=prepare(key,d[0])
        checked.append((key,src,b))
    print(f'Checked {len(checked)} figure layouts and {sum(b.checks for _,_,b in checked)} result bindings.')
    if args.check:return
    for key,src,b in checked:
        if key in ['figure_1','figure_2','figure_4','figure_5']:
            # Fixed illustrated case/workflow compositions are retained as
            # manuscript assets. Their recorded outcomes are checked above.
            doc=fitz.open(src)
        else:
            region=fitz.Rect(0,0,456,318) if key=='figure_3' else None
            doc=replay(src,b.substitutions,b.path,redraw_region=region)
        doc.save(out/f'{key}.pdf',garbage=4,deflate=True);doc.close()
    print(f'Wrote the existing figure sequence to {out}')

if __name__=='__main__':main()
