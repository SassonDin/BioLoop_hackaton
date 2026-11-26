"""Generate AI_Factory_Pitch_Deck.pptx matching the 18-slide hackathon storyboard."""
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

W, H = Inches(13.333), Inches(7.5)

CANVAS = RGBColor(0xF8, 0xF7, 0xF4)
SLATE = RGBColor(0x0F, 0x17, 0x2A)
FG_DARK = RGBColor(0x0F, 0x17, 0x2A)
FG_LIGHT = RGBColor(0xF8, 0xF7, 0xF4)
MUTED = RGBColor(0x64, 0x74, 0x8B)
HEAT = RGBColor(0xEA, 0x58, 0x0C)
AMBER = RGBColor(0xF5, 0x9E, 0x0B)
COOL = RGBColor(0x0D, 0x94, 0x88)
REAL = RGBColor(0x05, 0x96, 0x69)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CARD_DARK = RGBColor(0x1E, 0x29, 0x3B)

FONT = "Arial"
MONO = "Courier New"

prs = Presentation()
prs.slide_width = W
prs.slide_height = H
BLANK = prs.slide_layouts[6]


def new_slide(dark: bool, act: str, num: int, note: str):
    sl = prs.slides.add_slide(BLANK)
    bg = sl.background.fill
    bg.solid()
    bg.fore_color.rgb = SLATE if dark else CANVAS

    # Top progress bar
    bar_bg = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), W, Inches(0.06))
    bar_bg.fill.solid()
    bar_bg.fill.fore_color.rgb = CARD_DARK if dark else RGBColor(0xE2, 0xE8, 0xF0)
    bar_bg.line.fill.background()

    bar_fg = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), W * (num / 18), Inches(0.06))
    bar_fg.fill.solid()
    bar_fg.fill.fore_color.rgb = HEAT
    bar_fg.line.fill.background()

    # Act & slide counter
    tb = sl.shapes.add_textbox(Inches(0.5), Inches(0.2), Inches(6), Inches(0.35))
    p = tb.text_frame.paragraphs[0]
    p.text = act
    p.font.name, p.font.size, p.font.color.rgb = MONO, Pt(11), MUTED

    tb2 = sl.shapes.add_textbox(Inches(11.3), Inches(0.2), Inches(1.5), Inches(0.35))
    p2 = tb2.text_frame.paragraphs[0]
    p2.alignment = PP_ALIGN.RIGHT
    p2.text = f"{num} / 18"
    p2.font.name, p2.font.size, p2.font.color.rgb = MONO, Pt(11), MUTED

    # Speaker notes
    sl.notes_slide.notes_text_frame.text = note
    return sl


def add_text(sl, text: str, x, y, w, h, size=44, bold=True, color=FG_DARK, font=FONT, align=PP_ALIGN.CENTER):
    tb = sl.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = align
    p.text = text
    p.font.name = font
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.color.rgb = color
    return tb


def add_card(sl, x, y, w, h, border_color, fill_color=WHITE, dashed=False):
    sh = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill_color
    sh.line.color.rgb = border_color
    sh.line.width = Pt(2.5)
    return sh


# 1. Title Slide (Dark)
s = new_slide(True, "Act 1 · Opening", 1, "שם הפרויקט + הקרס. חיוך, קשר עין.")
add_text(s, "40.7128° N · 74.0060° W", Inches(1), Inches(1.5), Inches(11.3), Inches(0.5), 14, False, MUTED, MONO)
add_text(s, "AI Factory Heat Siting", Inches(1), Inches(2.2), Inches(11.3), Inches(1.4), 60, True, FG_LIGHT)
add_text(s, "Turn AI heat into local value.", Inches(1), Inches(3.9), Inches(11.3), Inches(1.0), 32, False, AMBER)

# 2. The Boom
s = new_slide(False, "Act 1 · Opening", 2, "מפעלי AI צומחים בכל רחבי ארה״ב.")
add_text(s, "AI Factories are booming across the US.", Inches(1.2), Inches(2.5), Inches(10.9), Inches(2.2), 52, True, FG_DARK)

# 3. The Waste (60°C)
s = new_slide(False, "Act 1 · Opening", 3, "60°C = טמפרטורת אספקה בבסיס המודל.")
add_text(s, "60°C", Inches(1), Inches(1.6), Inches(11.3), Inches(2.6), 140, True, HEAT, MONO)
add_text(s, "Massive thermal energy dumped into the sky.", Inches(1), Inches(4.6), Inches(11.3), Inches(1.0), 30, False, FG_DARK)

# 4. The Blind Spot
s = new_slide(False, "Act 1 · Opening", 4, "ארבעת הדברים שהיום לא נכנסים להחלטה.")
add_text(s, "Siting ignores the real constraints.", Inches(1), Inches(1.4), Inches(11.3), Inches(1.0), 44, True, FG_DARK)
chips = [("🔥 Heat", HEAT), ("💧 Water", COOL), ("⚡ Grid Queues", SLATE), ("🏭 Local Industry", REAL)]
for i, (lbl, col) in enumerate(chips):
    x = Inches(1.1 + i * 2.85)
    add_card(s, x, Inches(3.4), Inches(2.6), Inches(1.2), col)
    add_text(s, lbl, x, Inches(3.4), Inches(2.6), Inches(1.2), 22, True, FG_DARK)

# 5. The Concept (Catan)
s = new_slide(False, "Act 2 · Solution", 5, "מפה אינטואיטיבית בהשראת Civilization / Catan.")
add_text(s, "What if siting an AI Factory felt like playing Catan?", Inches(1.2), Inches(2.3), Inches(10.9), Inches(2.4), 48, True, FG_DARK)

# 6. 7 Side Streams
s = new_slide(False, "Act 2 · Solution", 6, "עבור מהר על שבעת הזרמים; ביוגז = הדמו.")
add_text(s, "7 side streams for waste heat.", Inches(1), Inches(1.0), Inches(11.3), Inches(0.9), 42, True, FG_DARK)
streams = [
    ("🌿 Spirulina", REAL), ("⛏️ Solution Mining", SLATE), ("🔋 Biogas", HEAT),
    ("🏙️ District Heating", HEAT), ("🌊 Desalination", COOL), ("🌾 Biomass Drying", SLATE),
    ("🍅 Greenhouses", REAL),
]
for i, (lbl, col) in enumerate(streams):
    row, col_i = divmod(i, 4)
    w_box = Inches(2.7)
    x = Inches(0.9 + col_i * 2.95 + (1.45 if row == 1 else 0))
    y = Inches(2.4 + row * 1.9)
    sh = s.shapes.add_shape(MSO_SHAPE.HEXAGON, x, y, w_box, Inches(1.55))
    sh.fill.solid()
    sh.fill.fore_color.rgb = WHITE
    sh.line.color.rgb = col
    sh.line.width = Pt(3)
    add_text(s, lbl, x, y, w_box, Inches(1.55), 18, True, FG_DARK)

# 7. The Thermal Loop
s = new_slide(False, "Act 2 · Solution", 7, "אספקה 60°C, חזרה 40°C, נצילות 80%.")
add_text(s, "The thermal loop.", Inches(1), Inches(1.0), Inches(11.3), Inches(0.9), 42, True, FG_DARK)
add_card(s, Inches(1.0), Inches(2.6), Inches(2.6), Inches(2.2), SLATE, SLATE)
add_text(s, "🏭\nAI Factory", Inches(1.0), Inches(2.6), Inches(2.6), Inches(2.2), 24, True, FG_LIGHT)
add_card(s, Inches(9.7), Inches(2.6), Inches(2.6), Inches(2.2), COOL, WHITE)
add_text(s, "🔋\nSide Stream", Inches(9.7), Inches(2.6), Inches(2.6), Inches(2.2), 24, True, FG_DARK)
add_text(s, "60°C Supply  ─────────▶", Inches(3.8), Inches(2.5), Inches(5.7), Inches(0.7), 26, True, HEAT, MONO)
add_text(s, "η 80% Efficiency", Inches(3.8), Inches(3.35), Inches(5.7), Inches(0.6), 18, True, MUTED, MONO)
add_text(s, "◀─────────  40°C Return", Inches(3.8), Inches(4.1), Inches(5.7), Inches(0.7), 26, True, COOL, MONO)

# 8. Instant Economics
s = new_slide(False, "Act 2 · Solution", 8, "מודלים תרמו-כלכליים מודולריים.")
add_text(s, "Instant economics.", Inches(1), Inches(1.1), Inches(11.3), Inches(0.9), 44, True, FG_DARK)
metrics = [("🏗️ CAPEX", "USD", HEAT), ("⚙️ OPEX", "USD / yr", COOL), ("⏱️ Payback", "years", REAL), ("🔥 MWth", "thermal MW", SLATE)]
for i, (lbl, unit, col) in enumerate(metrics):
    x = Inches(1.0 + i * 2.9)
    add_card(s, x, Inches(2.7), Inches(2.65), Inches(2.5), col)
    add_text(s, lbl, x, Inches(3.0), Inches(2.65), Inches(1.1), 26, True, col, MONO)
    add_text(s, unit, x, Inches(4.1), Inches(2.65), Inches(0.6), 14, False, MUTED, MONO)

# 9. Demo Launch (Dark)
s = new_slide(True, "Act 3 · Live Demo", 9, "עבור לדפדפן להצגת הדמו החי של MapLibre.")
add_text(s, "Let’s play a round — spotlight on Biogas.", Inches(1.2), Inches(2.1), Inches(10.9), Inches(1.6), 48, True, FG_LIGHT)
add_card(s, Inches(4.5), Inches(4.2), Inches(4.3), Inches(1.0), HEAT, HEAT)
add_text(s, "▶  Launch Live Demo", Inches(4.5), Inches(4.2), Inches(4.3), Inches(1.0), 24, True, WHITE)

# 10. Backup Snapshot
s = new_slide(False, "Act 3 · Live Demo (Backup)", 10, "גיבוי למקרה שהדמו החי נפל.")
add_text(s, "Real EPA pins — even offline.", Inches(1), Inches(1.0), Inches(11.3), Inches(0.9), 42, True, FG_DARK)
add_card(s, Inches(1.5), Inches(2.2), Inches(10.3), Inches(3.6), MUTED, WHITE)
add_text(s, "[ Drop EPA Map Screenshot Here ]", Inches(1.5), Inches(2.2), Inches(10.3), Inches(3.6), 22, False, MUTED, MONO)
add_text(s, "● CAFOs    ● Food Waste    ● RNG Upgraders", Inches(1), Inches(6.1), Inches(11.3), Inches(0.6), 18, True, FG_DARK, MONO)

# 11. Zero Hallucinations
s = new_slide(False, "Act 4 · Tech & Data", 11, "הפרדה מוחלטת בין נתון אמיתי להנחה.")
add_text(s, "Zero hallucinations.", Inches(1), Inches(1.0), Inches(11.3), Inches(0.9), 44, True, FG_DARK)
add_card(s, Inches(1.0), Inches(2.4), Inches(5.4), Inches(3.4), REAL, WHITE)
add_text(s, "✔ REAL DATA\n\nReal Public Data (EPA / PostGIS)", Inches(1.2), Inches(2.6), Inches(5.0), Inches(3.0), 26, True, REAL)
add_card(s, Inches(6.9), Inches(2.4), Inches(5.4), Inches(3.4), MUTED, CANVAS)
add_text(s, "◌ ASSUMPTION\n\nTransparent Assumptions", Inches(7.1), Inches(2.6), Inches(5.0), Inches(3.0), 26, True, MUTED)

# 12. 50-State Data Pipeline
s = new_slide(False, "Act 4 · Tech & Data", 12, "קואורדינטות GPS אמיתיות בכל 50 המדינות.")
add_text(s, "50 states. One data pipeline.", Inches(1), Inches(1.1), Inches(11.3), Inches(0.9), 44, True, FG_DARK)
pipe = [("🛰️ EPA AgSTAR + Excess Food", REAL), ("🔄 ETL", HEAT), ("🗄️ PostGIS", COOL)]
for i, (lbl, col) in enumerate(pipe):
    x = Inches(0.9 + i * 4.1)
    add_card(s, x, Inches(2.9), Inches(3.4), Inches(1.8), col)
    add_text(s, lbl, x, Inches(2.9), Inches(3.4), Inches(1.8), 20, True, FG_DARK, MONO)
    if i < 2:
        add_text(s, "→", x + Inches(3.4), Inches(2.9), Inches(0.7), Inches(1.8), 32, True, MUTED, MONO)

# 13. Built for Real Engineers
s = new_slide(False, "Act 4 · Tech & Data", 13, "משאבות חום, יתירות קירור, TES עונתי.")
add_text(s, "Built for real engineers.", Inches(1), Inches(1.4), Inches(11.3), Inches(1.0), 44, True, FG_DARK)
eng = [("🌀 DLC vs. Air", COOL), ("🛡️ Full Redundancy", SLATE), ("🧊 Thermal Storage", HEAT), ("⚡ Grid Queues", REAL)]
for i, (lbl, col) in enumerate(eng):
    x = Inches(0.9 + i * 2.95)
    add_card(s, x, Inches(3.4), Inches(2.7), Inches(1.2), col)
    add_text(s, lbl, x, Inches(3.4), Inches(2.7), Inches(1.2), 20, True, FG_DARK)

# 14. Stack Architecture
s = new_slide(False, "Act 4 · Tech & Data", 14, "פייתון מאחור, PostgreSQL/PostGIS לגיאו-מידע.")
add_text(s, "A modern, open stack.", Inches(1), Inches(1.1), Inches(11.3), Inches(0.9), 44, True, FG_DARK)
stack = [("⚛️ React", COOL), ("🗺️ MapLibre", REAL), ("⚡ FastAPI", HEAT), ("🐘 PostGIS", SLATE)]
for i, (lbl, col) in enumerate(stack):
    x = Inches(1.0 + i * 2.9)
    add_card(s, x, Inches(2.8), Inches(2.65), Inches(2.0), col)
    add_text(s, lbl, x, Inches(2.8), Inches(2.65), Inches(2.0), 24, True, FG_DARK, MONO)

# 15. Business Model
s = new_slide(False, "Act 5 · Business & Close", 15, "מי מחזיק את הנכס, מי לוקח את הסיכון.")
add_text(s, "Two business models.", Inches(1), Inches(1.0), Inches(11.3), Inches(0.9), 44, True, FG_DARK)
add_card(s, Inches(1.0), Inches(2.4), Inches(5.4), Inches(3.4), HEAT)
add_text(s, "🔥 MODEL A\n\nHeat-as-a-Service", Inches(1.2), Inches(2.6), Inches(5.0), Inches(3.0), 28, True, HEAT)
add_card(s, Inches(6.9), Inches(2.4), Inches(5.4), Inches(3.4), COOL)
add_text(s, "🤝 MODEL B\n\nJoint Venture", Inches(7.1), Inches(2.6), Inches(5.0), Inches(3.0), 28, True, COOL)

# 16. Policy Tailwinds
s = new_slide(False, "Act 5 · Business & Close", 16, "קרדיטים פדרליים ומדיניות מדינתית.")
add_text(s, "Policy tailwinds.", Inches(1), Inches(1.4), Inches(11.3), Inches(1.0), 44, True, FG_DARK)
pol = [("🇺🇸 IRA 45Z", REAL), ("♻️ RINs", COOL), ("🌴 LCFS", HEAT), ("💧 CO₂ & WUE", SLATE)]
for i, (lbl, col) in enumerate(pol):
    x = Inches(0.9 + i * 2.95)
    add_card(s, x, Inches(3.4), Inches(2.7), Inches(1.2), col)
    add_text(s, lbl, x, Inches(3.4), Inches(2.7), Inches(1.2), 20, True, FG_DARK)

# 17. Global Vision
s = new_slide(False, "Act 5 · Business & Close", 17, "הרחבה גלובלית — אותה שיטה, מדינות נוספות.")
add_text(s, "US today. Global AI infrastructure tomorrow.", Inches(1.2), Inches(2.4), Inches(10.9), Inches(2.2), 48, True, FG_DARK)

# 18. Closing Slide (Dark)
s = new_slide(True, "Act 5 · Business & Close", 18, "משפט הסיום + תודה.")
add_text(s, "Heat isn’t waste. It’s a local asset.", Inches(1), Inches(2.2), Inches(11.3), Inches(1.6), 50, True, FG_LIGHT)
add_text(s, "team@example.com  ·  [ QR ]", Inches(1), Inches(4.5), Inches(11.3), Inches(0.8), 20, False, AMBER, MONO)

out = "/Users/gilkariv/Documents/הקאתון וחוות שרתים/AI_Factory_Pitch_Deck.pptx"
prs.save(out)
print(f"Saved {out} ({len(prs.slides)} slides)")
