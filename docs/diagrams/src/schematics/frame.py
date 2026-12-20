"""Put a schematic PNG inside a drawing frame with a title block."""
from PIL import Image, ImageDraw, ImageFont

B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
NAVY = (31, 58, 95)


def frame(src, dst, title, sheet, total=3, width=3000):
    im = Image.open(src).convert("RGB")
    m = 70
    tb_h = 150
    W = max(width, im.width + 2 * m)
    H = im.height + 2 * m + tb_h + 30
    out = Image.new("RGB", (W, H), "white")
    out.paste(im, ((W - im.width) // 2, m))
    d = ImageDraw.Draw(out)
    d.rectangle((12, 12, W - 13, H - 13), outline=NAVY, width=6)
    d.rectangle((28, 28, W - 29, H - 29), outline=NAVY, width=2)
    # title block, bottom right
    x0, y0, x1, y1 = W - 1500, H - 29 - tb_h, W - 29, H - 29
    d.rectangle((x0, y0, x1, y1), outline=NAVY, width=3)
    d.line((x0, y0 + 60, x1, y0 + 60), fill=NAVY, width=2)
    for xx in (x0 + 900, x0 + 1200):
        d.line((xx, y0 + 60, xx, y1), fill=NAVY, width=2)
    fb, fr, fs = ImageFont.truetype(B, 40), ImageFont.truetype(R, 34), ImageFont.truetype(R, 24)
    d.text((x0 + 20, y0 + 10), "AI-POWERED DENTAL KIT", font=fb, fill=NAVY)
    d.text((x0 + 900, y0 + 16), "Obour High Institute", font=fs, fill=(90, 100, 115))
    d.text((x0 + 20, y0 + 64), "TITLE", font=fs, fill=(90, 100, 115))
    d.text((x0 + 20, y0 + 92), title, font=fr, fill=(20, 20, 20))
    d.text((x0 + 915, y0 + 64), "SHEET", font=fs, fill=(90, 100, 115))
    d.text((x0 + 915, y0 + 92), f"{sheet} / {total}", font=fr, fill=(20, 20, 20))
    d.text((x0 + 1215, y0 + 64), "REV", font=fs, fill=(90, 100, 115))
    d.text((x0 + 1215, y0 + 92), "A", font=fr, fill=(20, 20, 20))
    out.save(dst)
    return out.size
