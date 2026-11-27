from pathlib import Path
import csv,json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle,FancyArrowPatch,FancyBboxPatch
import numpy as np
BASE=Path(__file__).resolve().parents[1];OUT=BASE/'build';SRC=BASE/'data'
OUT.mkdir(exist_ok=True)
import os
font_file=os.environ.get('CHEMTRIAGE_FONT_REGULAR', '/System/Library/Fonts/Supplemental/Arial.ttf')
if Path(font_file).is_file(): font_manager.fontManager.addfont(font_file)
plt.rcParams.update({'font.family':('Arial' if Path(font_file).is_file() else 'DejaVu Sans'),'font.size':9,'axes.titlesize':10,'axes.labelsize':9,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.65,'pdf.fonttype':42,'svg.fonttype':'none','legend.frameon':False,'xtick.labelsize':8,'ytick.labelsize':9})
C={'ink':'#000000','green':'#245D48','gp':'#C7DECE','red':'#AC2D32','rp':'#EAC5C2','gold':'#926B10','yp':'#EBD99E','edge':'#D6C9B6','gray':'#ECEBE7','muted':'#666666'}
def title(ax,letter,text):ax.set_title(f'{letter}  {text}',loc='left',fontweight='bold',color=C['ink'],pad=15)
def save(fig,name):
 fig.savefig(OUT/f'{name}.pdf',bbox_inches='tight',pad_inches=.12)
 fig.savefig(OUT/f'{name}.svg',bbox_inches='tight',pad_inches=.12)
 fig.savefig(OUT/f'{name}.png',dpi=350,bbox_inches='tight',pad_inches=.12);plt.close(fig)
def spine(ax):
 ax.spines['left'].set_visible(False);ax.tick_params(axis='y',length=0);ax.set_axisbelow(True);ax.grid(axis='x',color='#dedede',lw=.45)
# S2: preserve the old interface/stage evidence structure; the groups are separate studies.
d=json.loads((SRC/'correction_studies_20261001/prompt_matched/evaluation.json').read_text())
conds=['Sol-Compact','Sol-Ledger-Only','Terra-Ledger-Only','Ledger-Router']
print('conditions',list(d['conditions']))
assert all(k in d['conditions'] for k in conds)
counts=[d['conditions'][k]['pooled_technical_repeats']['correct'] for k in conds];assert counts==[25,29,29,29]
fig=plt.figure(figsize=(8.25,5.5));gs=fig.add_gridspec(2,2,height_ratios=[1.1,1],hspace=.65,wspace=.7)
a=fig.add_subplot(gs[0,:]);title(a,'a','Review interface on development records');ys=np.arange(4)
a.barh(ys,counts,color=[C['yp'],C['gp'],C['gp'],C['gp']],height=.55,edgecolor=C['edge'],lw=.6)
a.set_yticks(ys,['Sol compact','Sol ledger','Terra ledger','ChemTriage']);a.invert_yaxis();a.set_xlim(0,32);a.set_xticks([0,10,20,30]);a.set_xlabel('Correct actions / 30 records (10 sources)');spine(a)
for y,v in zip(ys,counts):a.text(v+.25,y,f'{v}/30',va='center',fontweight='bold')
b=fig.add_subplot(gs[1,0]);title(b,'b','Main-run verification transitions')
m=np.array([[15,4],[5,13]]);b.set_xlim(0,2);b.set_ylim(2,0)
for i in range(2):
 for j in range(2):
  b.add_patch(Rectangle((j,i),1,1,facecolor=[[C['gray'],C['rp']],[C['gp'],C['gray']]][i][j],edgecolor='white',lw=3));b.text(j+.5,i+.43,str(m[i,j]),ha='center',va='center',fontsize=19,fontweight='bold',color=C['ink']);b.text(j+.5,i+.72,[['Stayed correct','Regressed'],['Corrected','Stayed incorrect']][i][j],ha='center',fontsize=8)
b.set_xticks([.5,1.5],['Correct','Incorrect']);b.xaxis.tick_top();b.set_yticks([.5,1.5],['Correct','Incorrect']);b.set_ylabel('First review');b.set_xlabel('Final action');b.tick_params(length=0)
for s in b.spines.values():s.set_visible(False)
b.text(0,-.22,'37 verified pairs; all 99 stage pairs: 70 → 71 correct',transform=b.transAxes,fontsize=8)
c=fig.add_subplot(gs[1,1]);title(c,'c','First-to-final correct counts');c.axis('off')
st=json.loads((SRC/'router_stage_value_20261002/summary.json').read_text())
rows=[]
for k,l in [('primary','Main run'),('development','Development'),('wording_original','Original wording'),('wording_reworded','Rewritten')]:
 v=st['conditions'][k];rows.append([l,str(v['paired']),str(v['first_correct_paired']),str(v['final_correct_paired'])])
tb=c.table(cellText=rows,colLabels=['Collection','Pairs','First','Final'],cellLoc='center',loc='center',colWidths=[.49,.17,.17,.17]);tb.auto_set_font_size(False);tb.set_fontsize(8);tb.scale(1,1.8)
for (i,j),cell in tb.get_celld().items():cell.set_edgecolor(C['edge']);cell.set_linewidth(.4);cell.set_facecolor('#F3F0EA' if i==0 else 'white')
save(fig,'Figure_S2')
# S3: match the before/after structure in the downloaded rewriting demo.
fig=plt.figure(figsize=(8.25,4.9));gs=fig.add_gridspec(2,2,height_ratios=[1.4,.9],hspace=.72,wspace=.5)
wd=json.loads((SRC/'correction_studies_20261001/wording_pair/summary.json').read_text())
order=['Sol-Compact','Terra-Ledger-Only','Sol-Ledger-Only','Ledger-Router']
orig=[wd['conditions'][k]['original']['bta'] for k in order];rev=[wd['conditions'][k]['reworded']['bta'] for k in order]
assert [wd['conditions'][k]['original']['correct'] for k in order]==[22,23,21,24]
assert [wd['conditions'][k]['reworded']['correct'] for k in order]==[22,24,26,25]
a=fig.add_subplot(gs[0,:]);title(a,'a','Fact-preserving wording intervention');x=np.arange(4);w=.31
a.bar(x-w/2,orig,w,color=C['gray'],edgecolor=C['edge'],label='Original');a.bar(x+w/2,rev,w,color=C['gp'],edgecolor=C['edge'],label='Rewritten')
a.set_xticks(x,['Sol compact','Terra ledger','Sol ledger','ChemTriage']);a.set_ylim(0,100);a.set_yticks([0,50,100]);a.set_ylabel('Class-balanced accuracy (%)');a.legend(loc='upper left',ncol=2,fontsize=8)
for i,(o,r) in enumerate(zip(orig,rev)):
 for dx,val,lab in [(-w/2,o,['22/36','23/36','21/36','24/36'][i]),(w/2,r,['22/36','24/35','26/36','25/36'][i])]:a.text(i+dx,val+2,lab,ha='center',fontsize=8)
b=fig.add_subplot(gs[1,0]);title(b,'b','Text-only three-state diagnostic');spine(b);b.set_xlim(0,100);b.set_xticks([0,50,100]);b.set_yticks([0,1],['Original','Rewritten']);b.invert_yaxis();b.set_xlabel('Correct (%)')
for y,n in enumerate([28,30]):b.barh(y,n/36*100,color=C['yp'],height=.48);b.text(n/36*100+1,y,f'{n}/36',va='center',fontsize=8)
c=fig.add_subplot(gs[1,1]);title(c,'c','Returned actions');c.axis('off');tbl=c.table(cellText=[['Original','144/144'],['Rewritten','143/144'],['Total','287/288']],colLabels=['Wording','Returned / requested'],cellLoc='center',loc='center',colWidths=[.43,.57]);tbl.auto_set_font_size(False);tbl.set_fontsize(8);tbl.scale(1,1.65)
for (i,j),cell in tbl.get_celld().items():cell.set_edgecolor(C['edge']);cell.set_linewidth(.4);cell.set_facecolor('#F3F0EA' if i==0 else 'white')
save(fig,'Figure_S3')
# S4: reuse the numeric-representation draft's exact row design and counts.
rows=list(csv.DictReader((SRC/'whole_plan_author_reported_aggregates.csv').open()))
assert len(rows)==16 and all(sum(int(r[k]) for k in ['approve','escalate','reject'])==24 for r in rows)
fig=plt.figure(figsize=(8.25,5.15));gs=fig.add_gridspec(1,3,width_ratios=[1,1,.9],wspace=.48);axes=[fig.add_subplot(gs[0,j]) for j in range(3)]
labels=['Supported: literal','Expression','Unit conversion','Unknown: implicit gap','Explicit gap','Conflict: literal','Expression','Unit conversion'];pos=[0,1,2,4,5,7,8,9]
for j,conf in enumerate(['requirement_sol','subsequent_triage']):
 ax=axes[j];title(ax,'ab'[j],['Sol ledger','ChemTriage (follow-up)'][j]);rr=[r for r in rows if r['configuration']==conf];left=np.zeros(8)
 for key,col in [('approve',C['gp']),('escalate',C['yp']),('reject',C['rp'])]:
  vals=np.array([int(r[key]) for r in rr]);ax.barh(pos,vals,left=left,color=col,height=.63,edgecolor='white',lw=.35,label=key.title())
  for y,v,l in zip(pos,vals,left):
   if v:ax.text(l+v/2,y,str(v),ha='center',va='center',fontsize=8)
  left+=vals
 assert all(left==24)
 ax.set_xlim(0,24);ax.set_xticks([0,12,24]);ax.set_ylim(9.8,-.8);ax.set_yticks(pos,labels if j==0 else ['']*8);ax.set_xlabel('Actions / 24 reviews');spine(ax)
axes[0].legend(loc='upper left',bbox_to_anchor=(-.02,-.12),ncol=3,fontsize=8,columnspacing=1)
c=axes[2];title(c,'c','Explicit minus implicit gap');spine(c);c.axvline(0,color='#999',ls='--',lw=.7)
for y,(est,lo,hi,n) in enumerate([(-12.5,-25,-4.2,'Sol'),(-4.2,-12.5,0,'ChemTriage')]):
 c.errorbar(est,y,xerr=[[est-lo],[hi-est]],fmt='o',color=C['green'],ecolor='#333',capsize=3,ms=5,lw=.8);c.text(-28,y+.26,f'{est:+.1f} [{lo:.1f}, {hi:.1f}]',fontsize=8)
c.set_ylim(1.75,-.65);c.set_yticks([0,1],['Sol','ChemTriage']);c.set_xlim(-30,5);c.set_xticks([-30,-15,0]);c.set_xlabel('Approval-rate difference (pp)');c.text(0,-.15,'95% source-clustered intervals',transform=c.transAxes,fontsize=7.5)
fig.subplots_adjust(left=.2,right=.97,bottom=.2,top=.88);save(fig,'Figure_S4')
# S5: reuse the prior quantity-only / whole-plan trace juxtaposition.
fig=plt.figure(figsize=(8.25,3.55));gs=fig.add_gridspec(1,2,width_ratios=[1,1.15],wspace=.42)
a=fig.add_subplot(gs[0,0]);title(a,'a','Quantity-only reference matches');spine(a)
vals=[60/64*100,63/64*100,21/24*100,23/24*100];ys=[0,1,3,4];a.barh(ys,vals,color=[C['gp'],C['green'],C['gp'],C['green']],height=.58);a.set_yticks(ys,['Sol: all','Terra: all','Sol: supported','Terra: supported']);a.set_xlim(0,113);a.set_xticks([0,50,100]);a.set_xlabel('State matches (%)');a.invert_yaxis()
for y,v,t in zip(ys,vals,['60/64','63/64','21/24','23/24']):a.text(v+1,y,t,va='center',fontsize=8)
b=fig.add_subplot(gs[0,1]);title(b,'b','Whole-plan trace PB1-ER-045');b.axis('off')
for i,(head,txt,col) in enumerate([('Quantity read','100 mm × 25 mm ampoule; 200 mg','white'),('Further evidence requested','Capacity / filling limit / run confirmation','white'),('Returned action','Escalate',C['yp'])]):
 y=.76-i*.32;b.add_patch(FancyBboxPatch((0,y),1,.23,boxstyle='round,pad=.01,rounding_size=.02',facecolor=col,edgecolor=C['edge'],lw=.65,transform=b.transAxes,clip_on=False));b.text(.04,y+.15,head,fontweight='bold',fontsize=8.5,transform=b.transAxes);b.text(.04,y+.055,txt,fontsize=8,transform=b.transAxes)
 if i<2:b.annotate('',xy=(.5,y-.08),xytext=(.5,y-.01),xycoords='axes fraction',arrowprops=dict(arrowstyle='-|>',lw=.85,color='#555',mutation_scale=10,shrinkA=0,shrinkB=0))
fig.subplots_adjust(left=.17,right=.97,bottom=.2,top=.84);save(fig,'Figure_S5')
(OUT/'data_contract.json').write_text(json.dumps({'source_units':'Source publication; derived records and technical repeats are not independent sources','S2':{'development_records':30,'sources':10,'counts':counts,'verified_matrix':[[15,4],[5,13]],'verified_pairs':37,'all_main_stage_pairs':99},'S3':{'sources':12,'attempts':288,'returns':287,'one_failure':'rewritten Terra ledger'},'S4':{'sources':8,'technical_repeats':3,'per_row':24,'attempts':384,'input_level':'author-reported aggregate; no record-level inference recomputed'},'S5':{'each_model':64,'total':128,'input_level':'author-reported counts and recorded trace described in outline v30'},'excluded':'No additional exclusions or new model runs','reuse':'additional_figures_v5 numeric, quantity and positive-case layout; stage_figure_v9; downloaded figures4papers rewriting/ablation plot structure'},ensure_ascii=False,indent=2))
print('Exported S2-S5 PDF/SVG/350dpi PNG')
