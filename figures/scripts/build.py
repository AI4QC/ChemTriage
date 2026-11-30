"""Assemble all 11 figures; optionally regenerate the S2-S5 statistical panels."""
from pathlib import Path
import argparse, shutil, subprocess, sys
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--redraw-supplements',action='store_true')
    args=p.parse_args()
    out=ROOT/'build';out.mkdir(exist_ok=True)
    for name in ['S2','S3','S4','S5']:
        shutil.copyfile(ROOT/f'assets/Figure_{name}.pdf',out/f'Figure_{name}.pdf')
    if args.redraw_supplements:
        subprocess.run([sys.executable,str(ROOT/'scripts/plot_supplements.py')],check=True)
    subprocess.run([sys.executable,str(ROOT/'scripts/assemble.py')],check=True)
    print('Created',out/'figures.pdf')
if __name__=='__main__':main()
