from pathlib import Path
from reportlab.lib.utils import ImageReader
IMAGE=Path(__file__).resolve().parents[1]/'assets/approved_case_illustration.png'
def install(ns):
 global text,divider,M,FW
 text,divider,M,FW=[ns[k] for k in ['text','divider','M','FW']]
def region(c,box,x,y,w):
 # Clip the approved original in the PDF; do not rewrite or retouch its pixels.
 x0,y0,x1,y1=box;scale=w/(x1-x0);h=(y1-y0)*scale
 c.saveState();p=c.beginPath();p.rect(x,y,w,h);c.clipPath(p,stroke=0,fill=0)
 c.drawImage(ImageReader(str(IMAGE)),x-x0*scale,y-(887-y1)*scale,width=1774*scale,height=887*scale,mask='auto');c.restoreState()
 return h
A=(0,44,1774,589);B=(0,642,1774,887)
def positive(c,top):
 from reportlab.lib.colors import HexColor
 left=65.7804139248; width=622-left; titlex=85.1113582095
 c.setStrokeColor(HexColor('#D6C9B6'));c.setLineWidth(.5);c.line(left,top,left+width,top)
 text(c,'c',left,top-18,11.3436169606,True)
 text(c,'Supported ligand lithiation | PB1-GOAL-409',titlex,top-18,10.3527803389,True)
 text(c,'Example from b: committee-only correct on reference Approve (13 pairs)',titlex,top-33,9.0)
 # Embed the approved illustration intact below its original heading.
 # Preserve every internal label, support strip, connector and final-action row.
 h=(A[3]-A[1])*width/(A[2]-A[0])
 region(c,A,left,top-43-h,width)
 return top-50-h

def worked(c,top):
 from reportlab.lib.colors import HexColor
 divider(c,top);text(c,'b',M,top-18,12,True);text(c,'Current-batch titre gap | PB1-GOAL-458',M+20,top-18,11,True)
 text(c,'Reference reasoning',M,top-36,9.5,True)
 text(c,'A fixed transfer volume needs the current-batch titre to establish active amount.',M+112,top-36,9.0)
 h=(B[3]-B[1])*FW/1774;bottom=top-45-h;region(c,B,M,bottom,FW)
 # Preserve the original case; correct only the Sol action tag in the document layer.
 s=FW/1774;c.setFillColor(HexColor('#EBD99E'));c.roundRect(M+736*s,bottom+(887-878)*s,129*s,37*s,9*s,fill=1,stroke=0)
 text(c,'Escalate',M+800.5*s,bottom+(887-868)*s,23*s,True,align='center')
 text(c,'Dashed ochre line: missing input in the reference calculation.',M,bottom-11,8.5)
 y=bottom-29
 text(c,'Observed ChemTriage route',M,y,9.5,True)
 text(c,'Same record; not the standalone Sol result above',M+153,y,8.5)
 by=y-38;bh=29
 specs=[(M,170,'Terra screening','Failed',False),(M+205,174,'Full Sol fallback','Review',False),(M+414,FW-414,'Final action','Approve',True)]
 for x,w,head,sub,err in specs:
  c.setFillColor(HexColor('#C7DECE' if err else '#FFFFFF'));c.setStrokeColor(HexColor('#AC2D32' if err else '#D6C9B6'));c.setLineWidth(1 if err else .65);c.roundRect(x,by,w,bh,3,fill=1,stroke=1)
  text(c,head,x+w/2,by+17,9.0,True,align='center');text(c,sub,x+w/2,by+5,9.0,err,align='center')
 # Dashed arrow specifically denotes the failed-screen fallback branch.
 yy=by+bh/2;c.setStrokeColor(HexColor('#555555'));c.setFillColor(HexColor('#555555'));c.setLineWidth(.85);c.setDash(3,2);c.line(M+170,yy,M+205-5,yy);c.setDash()
 for x1,x2,dashed in [(M+170,M+205,True),(M+379,M+414,False)]:
  if not dashed:c.line(x1,yy,x2-5,yy)
  q=c.beginPath();q.moveTo(x2,yy);q.lineTo(x2-5,yy+2.7);q.lineTo(x2-5,yy-2.7);q.close();c.drawPath(q,fill=1,stroke=0)
 return by-8
