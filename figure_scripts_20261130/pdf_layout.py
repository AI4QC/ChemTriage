"""Replay editable PDF primitives while preserving the manuscript's coordinates.

The input PDF supplies layout, fonts and illustration objects. Callers supply
all substitutions and geometry transforms; the renderer never loads results.
"""
import math, os
from pathlib import Path
import fitz


def font_map(doc,page):
    fonts=[]
    for ref,ext,kind,base,name,*_ in page.get_fonts(full=True):
        info=doc.extract_font(ref)
        if not info[3]:continue
        try:
            fontbase=base.split('+')[-1]
            buffer=info[3]
            if fontbase.startswith('Arial') and kind != 'Type0':
                filename='Arial Bold.ttf' if 'Bold' in fontbase else 'Arial.ttf'
                ap=Path('/System/Library/Fonts/Supplemental')/filename
                if ap.is_file():buffer=ap.read_bytes()
                else:
                    lp=Path(os.environ.get('CHEMTRIAGE_FONT_DIR','/usr/share/fonts/truetype/liberation2'))/('LiberationSans-Bold.ttf' if 'Bold' in fontbase else 'LiberationSans-Regular.ttf')
                    buffer=lp.read_bytes()
            if fontbase.startswith('LiberationSans'):
                filename=fontbase+('.ttf' if '-' in fontbase else '-Regular.ttf')
                roots=[Path(os.environ.get('CHEMTRIAGE_FONT_DIR','/usr/share/fonts/truetype/liberation2')),Path('/usr/share/fonts/truetype/liberation')]
                match=next((p/filename for p in roots if (p/filename).is_file()),None)
                if match is None:raise FileNotFoundError('Set CHEMTRIAGE_FONT_DIR to the Liberation Sans font directory')
                buffer=match.read_bytes()
            fonts.append((fontbase,fitz.Font(fontbuffer=buffer),buffer))
        except FileNotFoundError:raise
        except Exception:continue
    return fonts


def replay(src, substitutions=None, path_transform=None, redraw_region=None):
    substitutions=substitutions or {}
    doc=fitz.open(src);page=doc[0];out=fitz.open();dst=out.new_page(width=page.rect.width,height=page.rect.height)
    native_images=bool(page.get_images())
    if native_images:
        # Preserve original image XObjects and their clipping / transparency.
        out.close();out=fitz.open();out.insert_pdf(doc);dst=out[0]
        dst.add_redact_annot(redraw_region or dst.rect,fill=False)
        dst.apply_redactions(images=0,graphics=2,text=0)
    fonts=font_map(doc,page);registered={};events=[]
    for p in page.get_drawings():events.append((p['seqno'],'path',p))
    for s in page.get_texttrace():
        if s['type']!=3:events.append((s['seqno'],'text',s))
    images=page.get_image_info(xrefs=True)
    image_logs=[(i,box) for i,(kind,box) in enumerate(page.get_bboxlog()) if kind=='fill-image']
    used=set()
    for seq,bbox in image_logs:
        choices=[(sum(abs(a-b) for a,b in zip(im['bbox'],bbox)),i,im) for i,im in enumerate(images) if i not in used]
        if not choices:continue
        _,i,im=min(choices);used.add(i);events.append((seq,'image',im))
    for seq,kind,obj in sorted(events,key=lambda e:e[0]):
        if redraw_region is not None:
            rect=obj['rect'] if kind=='path' else fitz.Rect(obj['bbox'])
            if rect.y0>=redraw_region.y1:continue
        if kind=='path':
            p=path_transform(seq,obj) if path_transform else obj
            if native_images and p['fill']==(1.0,1.0,1.0) and p['rect'].contains(page.rect):
                continue
            shape=dst.new_shape()
            for item in p['items']:
                tag=item[0]
                if tag=='l':shape.draw_line(item[1],item[2])
                elif tag=='c':shape.draw_bezier(*item[1:])
                elif tag=='re':shape.draw_rect(item[1])
                elif tag=='qu':shape.draw_quad(item[1])
                else:raise ValueError(f'Unsupported vector primitive {tag}')
            shape.finish(width=p['width'] or 0,color=p['color'],fill=p['fill'],
                         lineCap=max(p['lineCap'] or (0,)),lineJoin=p['lineJoin'] or 0,dashes=p['dashes'] or None,
                         closePath=p['closePath'],even_odd=p['even_odd'],
                         fill_opacity=p['fill_opacity'] if p['fill_opacity'] is not None else 1,stroke_opacity=p['stroke_opacity'] if p['stroke_opacity'] is not None else 1)
            shape.commit()
        elif kind=='image':
            if native_images:continue
            ref=obj['xref']
            if not ref:raise ValueError('Inline image without retained object')
            pix=fitz.Pixmap(doc,ref)
            item=next((i for i in page.get_images(full=True) if i[0]==ref),None)
            if item and item[1]:pix=fitz.Pixmap(pix,fitz.Pixmap(doc,item[1]))
            dst.insert_image(fitz.Rect(obj['bbox']),pixmap=pix,keep_proportion=False)
        else:
            s=obj; chars=s['chars'];name=s['font'].split('+')[-1]
            choices=[f for f in fonts if f[0]==name] or fonts
            if not choices:raise ValueError(f'No embedded font for {name}')
            f=max(choices,key=lambda v:sum(v[1].has_glyph(c[0])==c[1] for c in chars))
            key=id(f[1])
            if key not in registered:
                fontname='Font'+str(len(registered));dst.insert_font(fontname=fontname,fontbuffer=f[2]);registered[key]=fontname
            fontname=registered[key];angle=int(round(math.degrees(math.atan2(-s['dir'][1],s['dir'][0]))))%360
            if angle not in [0,90,180,270]:raise ValueError(f'Unexpected text rotation {angle}')
            replacement=substitutions.get(seq)
            if replacement is not None and replacement[0] != ''.join(chr(c[0]) for c in chars):
                text,origin=replacement;dst.insert_text(origin,text,fontsize=s['size'],fontname=fontname,color=s['color'],rotate=angle,fill_opacity=s['opacity'])
            else:
                for cp,glyph,origin,bbox in chars:
                    if cp<0:raise ValueError('Unmapped source glyph')
                    dst.insert_text(origin,chr(cp),fontsize=s['size'],fontname=fontname,color=s['color'],rotate=angle,fill_opacity=s['opacity'])
    if redraw_region is not None:
        retained=fitz.Rect(0,redraw_region.y1,page.rect.width,page.rect.height)
        dst.show_pdf_page(retained,doc,0,clip=retained)
    doc.close();return out
