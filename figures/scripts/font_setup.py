from pathlib import Path
import os
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

def register_fonts():
    normal = os.environ.get("CHEMTRIAGE_FONT_REGULAR")
    bold = os.environ.get("CHEMTRIAGE_FONT_BOLD")
    pairs = [(normal, bold)] if normal and bold else []
    pairs += [("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"), ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    for regular, heavy in pairs:
        if Path(regular).is_file() and Path(heavy).is_file():
            pdfmetrics.registerFont(TTFont("Arial", regular))
            pdfmetrics.registerFont(TTFont("Arial-Bold", heavy))
            return
    raise RuntimeError("Set CHEMTRIAGE_FONT_REGULAR and CHEMTRIAGE_FONT_BOLD to available TTF fonts.")
