"""產生 App 圖示（外資雷達）：python3 tool/make_icon.py（在 app/ 目錄執行）"""
import math, os
from PIL import Image, ImageDraw

BG1, BG2 = (8, 24, 64), (16, 64, 150)   # 深藍漸層
TEAL = (64, 224, 208)
RED = (255, 77, 79)                      # 台股紅漲
S = 4096                                 # 先畫大圖再縮小，邊緣平滑


def art(size, bg=True, scale=1.0):
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    if bg:
        g = Image.new('RGBA', (1, S))
        for y in range(S):
            t = y / S
            g.putpixel((0, y), tuple(int(BG1[i] * (1 - t) + BG2[i] * t) for i in range(3)) + (255,))
        im.paste(g.resize((S, S)))
    d = ImageDraw.Draw(im, 'RGBA')
    c, k = S / 2, S / 1024 * scale
    # 雷達掃描扇形
    R = 400 * k
    d.pieslice([c - R, c - R, c + R, c + R], -100, -35, fill=TEAL + (70,))
    # 同心圓與十字線
    for r in (400, 280, 160):
        rr = r * k
        d.ellipse([c - rr, c - rr, c + rr, c + rr], outline=TEAL + (200,), width=int(22 * k))
    w = int(12 * k)
    d.line([c - R, c, c + R, c], fill=TEAL + (110,), width=w)
    d.line([c, c - R, c, c + R], fill=TEAL + (110,), width=w)
    # 上漲折線＋箭頭
    pts = [(-330, 190), (-130, 40), (10, 130), (250, -170)]
    pts = [(c + x * k, c + y * k) for x, y in pts]
    d.line(pts, fill=RED + (255,), width=int(70 * k), joint='curve')
    for x, y in pts[:-1]:
        r = 35 * k
        d.ellipse([x - r, y - r, x + r, y + r], fill=RED + (255,))
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    a = math.atan2(y1 - y0, x1 - x0)
    L, W = 190 * k, 120 * k
    tip = (x1 + math.cos(a) * L * 0.55, y1 + math.sin(a) * L * 0.55)
    back = (tip[0] - math.cos(a) * L, tip[1] - math.sin(a) * L)
    n = (-math.sin(a) * W, math.cos(a) * W)
    d.polygon([tip, (back[0] + n[0], back[1] + n[1]), (back[0] - n[0], back[1] - n[1])], fill=RED + (255,))
    return im.resize((size, size), Image.LANCZOS)


def save(im, path, alpha=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    (im if alpha else im.convert('RGB')).save(path, optimize=True)


res = 'android/app/src/main/res'
full = art(1024)
for name, px in {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192}.items():
    save(full.resize((px, px), Image.LANCZOS), f'{res}/mipmap-{name}/ic_launcher.png')
    # Android 8+ 自適應圖示前景（內容縮進安全區）
    save(art(px * 108 // 48, bg=False, scale=0.62), f'{res}/mipmap-{name}/ic_launcher_foreground.png')
ios = 'ios/Runner/Assets.xcassets/AppIcon.appiconset'
for f in os.listdir(ios):
    if f.endswith('.png'):
        base, mul = f[len('Icon-App-'):-4].split('@')
        px = round(float(base.split('x')[0]) * int(mul[0]))
        save(full.resize((px, px), Image.LANCZOS), f'{ios}/{f}', alpha=False)  # iOS 圖示不可有透明
save(full, 'tool/icon_preview.png')
