import os
from PIL import Image, ImageDraw

SP = '/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/visual_quality_r423/'
pairs = [("title", "00_title", "title_over_media"), ("stat", "01_stat", "stat_over_media"), ("image (no overlay)", "02_image", "lower_third"),
         ("bullets", "07_bullets", "list_glass_panel"), ("map", "03_map", "map_full_bleed")]
for asp, bd in (("16x9", "before_169"), ("9x16", "before_916")):
    land = asp == "16x9"
    th = 360 if land else 600
    tw = round(th * (16 / 9 if land else 9 / 16))
    cols = len(pairs) if not land else 2
    if land:
        sheet = Image.new("RGB", (2 * tw + 36, len(pairs) * (th + 30) + 40), (24, 24, 28))
        d = ImageDraw.Draw(sheet)
        d.text((12, 8), "BEFORE (engine today, QA settings)", fill=(255, 255, 255))
        d.text((tw + 24, 8), "AFTER (mock-up with engine primitives)", fill=(255, 255, 255))
        for r, (lab, b, a) in enumerate(pairs):
            y = 30 + r * (th + 30)
            d.text((12, y), lab, fill=(200, 200, 210))
            sheet.paste(Image.open(f"{SP}{bd}/{b}.png").convert("RGB").resize((tw, th)), (12, y + 16))
            sheet.paste(Image.open(f"{SP}after/after_{a}_{asp}.png").convert("RGB").resize((tw, th)), (tw + 24, y + 16))
    else:
        sheet = Image.new("RGB", (len(pairs) * (tw + 12) + 12, 2 * (th + 30) + 40), (24, 24, 28))
        d = ImageDraw.Draw(sheet)
        for c, (lab, b, a) in enumerate(pairs):
            x = 12 + c * (tw + 12)
            d.text((x, 6), "BEFORE: " + lab, fill=(255, 255, 255))
            sheet.paste(Image.open(f"{SP}{bd}/{b}.png").convert("RGB").resize((tw, th)), (x, 22))
            d.text((x, th + 34), "AFTER", fill=(255, 255, 255))
            sheet.paste(Image.open(f"{SP}after/after_{a}_{asp}.png").convert("RGB").resize((tw, th)), (x, th + 50))
    sheet.save(f"{SP}before_after_{asp}.png")
    print("saved", asp, sheet.size)
