from pathlib import Path
from io import BytesIO
import json,copy,html
from pypdf import PdfReader,PdfWriter,Transformation
from pypdf.generic import RectangleObject
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
B=Path(__file__).resolve().parents[1];D=B/'build';O=D
D.mkdir(exist_ok=True)
from font_setup import register_fonts
register_fonts()
pdfmetrics.registerFontFamily('Arial',normal='Arial',bold='Arial-Bold',italic='Arial',boldItalic='Arial-Bold')
C={'white':'#FFFFFF','ink':'#000000','green':'#245D48','gp':'#C7DECE','red':'#AC2D32','rp':'#EAC5C2','gold':'#926B10','yp':'#EBD99E','edge':'#D6C9B6','gray':'#ECEBE7'}
W=648;M=26;FW=W-2*M
caps={
'1':('Batch titre changes the disposition of a fixed plan.','<b>a,</b> PB1-GOAL-457–459 share a 120.5 mL arylation transfer. Titres of 0.48 M, missing, and 0.20 M imply approximately 0.058 mol, unknown, and 0.024 mol active anisyl (41.7% of target), respectively. <b>b,</b> Observed actions versus reference; red outlines mark errors. Missing-titre ChemTriage approval followed screening failure and Sol fallback. Vessel levels depict fixed volume; colors and apparatus are schematic.'),
'2':('Review workflows and current-batch evidence.','<b>a,</b> Complete configurations; ochre, green and red model icons denote Sol, Terra and Luna. Programmatic validation and mapping are separate. <b>b,</b> Missing batch titre in PB1-GOAL-458 leaves active amount unknown, requiring reference Escalate. The reference is Escalate; committee and ChemTriage returned Approve. ChemTriage approval followed screening failure and Sol fallback. The dashed ochre line links the missing result to the unknown concentration input; the lower path defines reference logic, not an observed internal trace. Full branches and fallback rules remain in Methods/SI.'),
'3':('State-dependent outcomes and supported conditions.','<b>a,</b> Three-method actions on 80 common returns (33 sources); bold counts match reference. <b>b,</b> Sol/committee pairs on 82 common returns (33 sources); each dot is one record, colored by reference, and dark-gray outlined cells indicate one-method-only correctness. <b>c,</b> PB1-GOAL-409 is one of the 13 reference-Approve pairs in b where only the committee was correct. Available conditions and retained controls support the fixed plan; illustrations do not denote completed operations. Sol escalated; the committee and ChemTriage approved. Red outline marks reference disagreement. This is record review, not an executed synthesis.'),
'4':('Equipment availability and product results have different evidence roles.','<b>a,</b> PB1-GOAL-503 confirms TL-3 availability but not the required run settings; ChemTriage approved against reference Escalate. <b>b,</b> PB1-GOAL-263 establishes PXRD instrument availability, not a pre-existing product-phase result. One temporal-role call on a fixed verifier ledger changed Escalate to reference Approve. This targeted correction does not establish overall improvement. Red outlines mark errors; apparatus and diffraction alternatives are schematic.'),
'5':('Stopping judgments can be lost in final-action mapping.','<b>a,</b> Corrected record PB1-GOAL-441 contrasts AS-5 allocation (RES-005) with the fixed source requirement R01 (PB1-CLM-H501-05), then shows planner retries. <b>b,</b> The archived arbiter called for rejection with an infeasible revision and two blockers; their individual wording is absent from the public replay. With reports and summary fixed, all three candidate actions mapped to Approve without new model calls. Red outlines mark reference disagreement.'),
'6':('Complete configurations show accuracy, error and resource trade-offs.','<b>a,</b> ChemTriage versus Sol on 96 common returns (34 sources). <b>b,</b> Versus committee on 84 common returns (33 sources). Bars give reference-action recall; differences are ChemTriage minus comparator. Whiskers are nominal 95% source-clustered bootstrap intervals. Unsupported approval means Approve on reference Escalate/Reject; held plans mean Escalate/Reject on reference Approve. Green/red indicate favorable/unfavorable change. The no-increase criterion failed versus Sol; joint success was not established. Coverage and token-fee estimates include all 102 requests per method; full criteria are in Methods/SI.'),
'S1':('Stop preservation changes the mix of errors.','Independent development comparison, 10/12 common returns from four sources. Repair reduced unsupported approvals (3/6 to 1/6), increased supported plans held (1/4 to 3/4), and reduced reference Escalate misclassified as Reject (1/3 to 0/3). Total correct actions rose from 5/10 to 6/10. Filled dots mark errors. This comparison is separate from the archived Figure 5 case.'),
'S2':('Ledger interfaces reach 29/30; verification corrects five actions and regresses four.','<b>a,</b> Four interfaces/configurations reviewed 30 development records from ten sources once each. <b>b,</b> Correctness transitions within 37 selectively verified main-run pairs. <b>c,</b> ChemTriage first-review and final-action correct counts across separately reported collections; wording collections reuse the same 12 sources. Main-run analysis uses 99 retained stage pairs, not all 100 terminal returns. Development comparisons and within-run transitions are descriptive, not randomized component effects.'),
'S3':('Wording changes actions while text-only cues remain predictive.','Twelve reused sources provided 36 records per wording and configuration (288 attempts). <b>a,</b> BTA with correct/returned counts above bars; rewritten Terra had one normalization failure. <b>b,</b> Text-only three-state classification of the pivot descriptions, 28/36 versus 30/36. <b>c,</b> Terminal coverage. Only pivot wording changed; references were retained. Rewrites received author fact review, not a new independent blind review.'),
'S4':('Explicit gaps reduce some unsupported approvals; supported plans are still often held.','Eight reused sources, three technical repeats, 24 reviews per row/configuration (384 total). <b>a,b,</b> Action counts from the reported aggregate table. <b>c,</b> Explicit-minus-implicit gap effects on approval, with reported nominal 95% source-clustered intervals. Negative values mean fewer approvals on unknown records. ChemTriage uses the subsequent temporal-scope configuration, separate from the primary comparison; intervals were not recomputed from aggregate counts.'),
'S5':('Quantity recognition and whole-plan disposition are distinct tasks.','<b>a,</b> Quantity-only reference matches for Sol and Terra, each on 64 representations once (128 judgments). Supported subsets contain 24 each. <b>b,</b> Recorded whole-plan trace PB1-ER-045 reads the dimensions and loading, then asks for filling-related evidence and escalates. These tasks differ in input scope and configuration; juxtaposition is not a controlled ablation. Probe counts and trace are reported in outline v30.')}
# Captions retain the v173 wording except for the clarified Figure 2 route.
caps['2']=(caps['2'][0],'<b>a,</b> Three review configurations; icon colors identify Sol (ochre), Terra (green) and Luna (red). Validation and final-action mapping are programmatic. <b>b,</b> Missing batch titre leaves active amount unknown, requiring Escalate. Standalone Sol escalated; committee and ChemTriage approved. The separate observed route shows ChemTriage screening failure, full Sol fallback and final approval; fallback differs from the standalone Sol configuration. Contrast the supported case in Figure 3c. Red outlines mark reference disagreement.')
caps['3']=(caps['3'][0],'<b>a,</b> Actions on 80 three-method common returns (33 sources); bold counts match reference. <b>b,</b> Sol/committee pairs on 82 common returns (33 sources). Dots represent records and their colors denote reference actions; dark-gray outlines mark pairs with exactly one method correct. <b>c,</b> PB1-GOAL-409 is one of 13 reference-Approve pairs where the committee was correct and Sol was not. Available conditions and retained controls support the fixed plan: Sol escalated; committee and ChemTriage approved. Contrast Figure 2b, where missing evidence requires escalation. Red outlines mark errors; illustrations show recorded capabilities and controls, not completed operations.')
caps['4']=(caps['4'][0],'<b>a,</b> PB1-GOAL-503 establishes TL-3 availability but leaves required run settings unconfirmed. ChemTriage approved against reference Escalate. <b>b,</b> PB1-GOAL-263 establishes PXRD availability before synthesis, not a product-phase result. One temporal-role call on a fixed verifier ledger changed Escalate to reference Approve. This is a targeted correction, not overall improvement. Red outlines mark errors; apparatus and alternative states are schematic.')
caps['5']=(caps['5'][0],'<b>a,</b> PB1-GOAL-441 contrasts AS-5 allocation (RES-005) with source requirement R01 (PB1-CLM-H501-05), followed by planner retries. <b>b,</b> The archived arbiter called for rejection with an infeasible revision and two blockers; individual blocker wording is unavailable in the public replay. With reports and summary fixed, all three candidate actions mapped to Approve without model calls. Red outlines mark reference disagreement.')
caps=json.loads((B/'data/captions.json').read_text())
style=ParagraphStyle('cap',fontName='Arial',fontSize=10.5,leading=13.5,textColor=HexColor(C['ink']))
def text(c,t,x,y,size=10,bold=False,col='ink',align='left'):
 c.setFillColor(HexColor(C.get(col,col)));c.setFont('Arial-Bold' if bold else 'Arial',size)
 if align=='center':c.drawCentredString(x,y,t)
 elif align=='right':c.drawRightString(x,y,t)
 else:c.drawString(x,y,t)
def box(c,x,y,w,h,fill='white',stroke='edge'):
 c.setFillColor(HexColor(C.get(fill,fill)));c.setStrokeColor(HexColor(C.get(stroke,stroke)));c.setLineWidth(.65);c.roundRect(x,y,w,h,3,fill=1,stroke=1)
def arrow(c,x1,y,x2):
 c.setStrokeColor(HexColor('#666666'));c.setLineWidth(.7);c.line(x1,y,x2-3,y);c.setFillColor(HexColor('#666666'));p=c.beginPath();p.moveTo(x2,y);p.lineTo(x2-4,y+2.5);p.lineTo(x2-4,y-2.5);p.close();c.drawPath(p,fill=1,stroke=0)
def divider(c,y):c.setStrokeColor(HexColor(C['edge']));c.setLineWidth(.5);c.line(M,y,W-M,y)
import approved_panels
approved_panels.install(globals())
worked=approved_panels.worked
positive=approved_panels.positive
native=PdfReader(B/'assets/main_panels_v178.pdf');bounds=json.loads((B/'assets/bounds.json').read_text());writer=PdfWriter();layout=[]
for name in ['1','2','3','4','5','6','S1','S2','S3','S4','S5']:
 if name in ['1','2','3','4','5','6','S1']:
  idx=6 if name=='S1' else int(name)-1;pg=copy.copy(native.pages[idx]);sw=float(pg.mediabox.width);sh=float(pg.mediabox.height);l,t,r,b=bounds[idx];l*=sw/1200;r*=sw/1200;bottom=sh-b*sh/1008;top=sh-t*sh/1008;pg.cropbox=RectangleObject((l,bottom,r,top));k=FW/(r-l);ah=(top-bottom)*k
 else:
  pg=copy.copy(PdfReader(O/f'Figure_{name}.pdf').pages[0]);sw=float(pg.mediabox.width);sh=float(pg.mediabox.height);l=bottom=0;k=FW/sw;ah=sh*k
 extra=(135+245*FW/1774) if name=='2' else (56+545*(622-65.7804139248)/1774) if name=='3' else 0
 pa=Paragraph(f'<b>Figure {name}. {html.escape(caps[name][0])}</b> '+caps[name][1],style);_,ch=pa.wrap(FW,1000)
 H=max(300,60+ah+extra+12+ch+36)+(26 if name in ['2','3'] else 0);buff=BytesIO();c=canvas.Canvas(buff,pagesize=(W,H));text(c,({'2':'Figure 2. Review workflows and current-batch evidence','3':'Figure 3. State-dependent outcomes and supported conditions'}.get(name,'ChemTriage · Figure '+name)),M,H-28,12,True);bottom_art=H-(86 if name in ['2','3'] else 60)-ah
 cap_top=bottom_art
 if name in ['2','3']:
  title={'2':'Figure 2. Review workflows and current-batch evidence','3':'Figure 3. State-dependent outcomes and supported conditions'}[name]
  text(c,title,M,H-74,13,True)
 if name=='2':
  c.setFillColor(HexColor('#FFFFFF'));c.rect(M+15,H-106,FW-15,19,fill=1,stroke=0)
  text(c,'a',M,H-100,12,True);text(c,'Three review workflows for the same evidence (simplified)',M+20,H-100,11,True);cap_top=worked(c,bottom_art-6)
 if name=='3':cap_top=positive(c,bottom_art-6)
 pa.drawOn(c,M,cap_top-12-ch);c.save();target=PdfReader(buff).pages[0];target.merge_transformed_page(pg,Transformation().translate(-l,-bottom).scale(k).translate(M,bottom_art),over=False);writer.add_page(target)
 (O/f'Figure_{name}_caption.md').write_text('Figure '+name+'. '+caps[name][0]+' '+caps[name][1].replace('<b>','').replace('</b>',''))
 one=PdfWriter();one.add_page(target)
 with open(O/f'Figure_{name}_with_caption.pdf','wb') as f:one.write(f)
 layout.append({'name':name,'height':H,'art_height':ah,'extra':extra,'caption_height':ch})
with open(D/'figures.pdf','wb') as f:writer.write(f)
(D/'figure_layout.json').write_text(json.dumps(layout,indent=2));print(layout)

(D/'captions.json').write_text(json.dumps(caps,ensure_ascii=False))
