"""
Build the custom SVG artwork for the GitHub profile README.

Usage:
    python scripts/build_assets.py path/to/avatar.png

Outputs:
    assets/portrait-dots.svg   standalone halftone portrait
    assets/hero.svg            hero banner (portrait + name + role)
    assets/dot-divider.svg     animated dotted divider
    build/preview.png          raster preview (for eyeballing only)
"""

import colorsys
import math
import os
import sys
from collections import deque

from PIL import Image, ImageDraw

# ---------------------------------------------------------------- config
GRID = 86          # number of dot columns
PAD = 2            # padding in dot units
ACCENT = (88, 166, 255)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------- masking
def background_mask(arr):
    """Flood fill from the border to find the flat blue / blown-out backdrop."""
    h, w, _ = arr.shape
    R, G, B = arr[..., 0], arr[..., 1], arr[..., 2]
    blueish = (B > R + 22) & (B > 85)
    whiteish = (arr.min(axis=2) > 190) & ((arr.max(axis=2) - arr.min(axis=2)) < 32)
    bg_like = blueish | whiteish

    seen = [[False] * w for _ in range(h)]
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if bg_like[y, x]:
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if bg_like[y, x]:
                q.append((y, x))

    while q:
        y, x = q.popleft()
        if seen[y][x] or not bg_like[y, x]:
            continue
        seen[y][x] = True
        if y > 0:
            q.append((y - 1, x))
        if y + 1 < h:
            q.append((y + 1, x))
        if x > 0:
            q.append((y, x - 1))
        if x + 1 < w:
            q.append((y, x + 1))

    return [[not seen[y][x] for x in range(w)] for y in range(h)]


def visible_color(rgb):
    """Lift dark tones so the portrait reads on a dark background."""
    r, g, b = (c / 255 for c in rgb)
    hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
    sat = min(1.0, sat * 1.05 + 0.06)
    val = 0.28 + 0.72 * val
    r, g, b = colorsys.hsv_to_rgb(hue, sat, val)
    mix = 0.14  # pull everything slightly toward the accent colour
    return (
        round((r * 255) * (1 - mix) + ACCENT[0] * mix),
        round((g * 255) * (1 - mix) + ACCENT[1] * mix),
        round((b * 255) * (1 - mix) + ACCENT[2] * mix),
    )


# ---------------------------------------------------------------- dots
def sample_dots(img):
    w, h = img.size
    px = img.load()
    mask = background_mask_from_image(img)

    cell = w / GRID
    rows = int(h / cell)
    spacing = 1.0  # dot units
    dots = []
    minx, miny, maxx, maxy = 10**9, 10**9, -1, -1

    for gy in range(rows):
        for gx in range(GRID):
            x0, x1 = int(gx * cell), int((gx + 1) * cell)
            y0, y1 = int(gy * cell), int((gy + 1) * cell)
            if x1 <= x0 or y1 <= y0:
                continue
            rs = gs = bs = n = 0
            total = (x1 - x0) * (y1 - y0)
            for y in range(y0, y1):
                for x in range(x0, x1):
                    if mask[y][x]:
                        r, g, b = px[x, y]
                        rs += r
                        gs += g
                        bs += b
                        n += 1
            if n == 0 or n / total < 0.5:
                continue
            rgb = (rs // n, gs // n, bs // n)
            val = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255
            radius = spacing * (0.15 + 0.35 * (val ** 0.75))
            color = visible_color(rgb)
            dots.append((gx, gy, radius, color))
            minx = min(minx, gx)
            maxx = max(maxx, gx)
            miny = min(miny, gy)
            maxy = max(maxy, gy)

    return dots, (minx, miny, maxx, maxy), rows


def background_mask_from_image(img):
    import numpy as np

    arr = np.array(img, dtype=int)
    return background_mask(arr)


# ---------------------------------------------------------------- svg bits
def hexc(c):
    return "#%02x%02x%02x" % c


def dots_svg(dots, bbox, rows, animate=True, title="dot portrait of Abhiman Theekshana"):
    minx, miny, maxx, maxy = bbox
    ox, oy = -minx + PAD, -miny + PAD
    width = (maxx - minx) + 2 * PAD + 1
    height = (maxy - miny) + 2 * PAD + 1

    by_row = {}
    for gx, gy, r, color in dots:
        by_row.setdefault(gy, []).append((gx + ox, gy + oy, r, color))

    body = []
    total = max(by_row) - min(by_row) + 1 or 1
    for gy in sorted(by_row):
        delay = (gy - min(by_row)) / total * 3.2
        body.append(
            '<g class="r" style="animation-delay:%.2fs">' % delay
            + "".join(
                '<circle cx="%g" cy="%g" r="%.2f" fill="%s"/>' % (x, y, r, hexc(c))
                for x, y, r, c in by_row[gy]
            )
            + "</g>"
        )

    css = (
        "<style>"
        "@keyframes pop{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}"
        ".r{animation:pop .5s cubic-bezier(.2,.8,.3,1) both}"
        "@media (prefers-reduced-motion:reduce){.r{opacity:1;animation:none}}"
        "</style>"
        if animate
        else ""
    )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %g %g" width="%g" height="%g" '
        'role="img" aria-label="%s">%s<g shape-rendering="geometricPrecision">%s</g></svg>'
        % (width, height, width * 6, height * 6, title, css, "".join(body))
    )
    return svg, width, height


def hero_svg(dots, bbox, rows):
    # draw dots scaled into a 300px tall box on the left of a 1000x340 banner
    minx, miny, maxx, maxy = bbox
    ox, oy = -minx, -miny
    dw = maxx - minx + 1
    dh = maxy - miny + 1
    scale = 292 / dh
    px_w = dw * scale

    by_row = {}
    for gx, gy, r, color in dots:
        by_row.setdefault(gy, []).append((gx + ox, gy + oy, r, color))

    body = []
    total = max(by_row) - min(by_row) + 1 or 1
    for gy in sorted(by_row):
        delay = (gy - min(by_row)) / total * 2.6
        body.append(
            '<g class="r" style="animation-delay:%.2fs">' % delay
            + "".join(
                '<circle cx="%g" cy="%g" r="%.2f" fill="%s"/>' % (x, y, r, hexc(c))
                for x, y, r, c in by_row[gy]
            )
            + "</g>"
        )

    tx = 46 + (320 - px_w) / 2
    ty = (340 - dh * scale) / 2

    chips = ["Flutter", "Python", "Next.js", "YOLO"]
    chip_svg = ""
    cx = 398
    for label in chips:
        w = 28 + len(label) * 8.0
        chip_svg += (
            '<rect x="%g" y="232" width="%g" height="30" rx="15" fill="#161b22" stroke="#30363d"/>'
            '<text x="%g" y="252" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
            'font-size="13" fill="#8b949e" text-anchor="middle">%s</text>'
            % (cx, w, cx + w / 2, label)
        )
        cx += w + 10

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 340" width="1000" height="340" role="img" aria-label="Abhiman Theekshana - Software Engineer">
<style>
  @keyframes pop{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:none}}}}
  @keyframes rise{{from{{opacity:0;transform:translateX(14px)}}to{{opacity:1;transform:none}}}}
  @keyframes glow{{0%,100%{{opacity:.55}}50%{{opacity:.95}}}}
  @keyframes blink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
  .r{{animation:pop .5s cubic-bezier(.2,.8,.3,1) both}}
  .t{{animation:rise .7s cubic-bezier(.2,.8,.3,1) both}}
  .pulse{{animation:glow 5s ease-in-out infinite}}
  .cursor{{animation:blink 1.1s steps(1) infinite}}
  @media (prefers-reduced-motion:reduce){{.r,.t{{opacity:1;animation:none}}}}
</style>
<defs>
  <radialGradient id="glow" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#1f6feb" stop-opacity=".45"/>
    <stop offset="55%" stop-color="#1f6feb" stop-opacity=".14"/>
    <stop offset="100%" stop-color="#1f6feb" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="name" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0%" stop-color="#e6edf3"/>
    <stop offset="45%" stop-color="#a5d6ff"/>
    <stop offset="100%" stop-color="#58a6ff"/>
  </linearGradient>
  <linearGradient id="line" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0%" stop-color="#58a6ff" stop-opacity=".7"/>
    <stop offset="100%" stop-color="#58a6ff" stop-opacity="0"/>
  </linearGradient>
  <pattern id="grid" width="18" height="18" patternUnits="userSpaceOnUse">
    <circle cx="1" cy="1" r="1" fill="#58a6ff" fill-opacity=".13"/>
  </pattern>
</defs>

<rect x="1.5" y="1.5" width="997" height="337" rx="22" fill="#0d1117" stroke="#21262d" stroke-width="1.5"/>
<rect x="1.5" y="1.5" width="997" height="337" rx="22" fill="url(#grid)" opacity=".9"/>
<circle cx="200" cy="170" r="168" fill="url(#glow)" class="pulse"/>
<circle cx="200" cy="170" r="126" fill="none" stroke="#1f6feb" stroke-opacity=".35" stroke-dasharray="3 7"/>
<circle cx="200" cy="170" r="150" fill="none" stroke="#1f6feb" stroke-opacity=".14"/>

<g transform="translate({tx:.2f},{ty:.2f}) scale({scale:.4f})">{''.join(body)}</g>

<g class="t" style="animation-delay:1.1s">
  <text x="398" y="104" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="15" fill="#58a6ff">
    <tspan fill="#8b949e">//</tspan> hello_world <tspan class="cursor">_</tspan>
  </text>
  <text x="396" y="163" font-family="'Segoe UI',Inter,-apple-system,BlinkMacSystemFont,sans-serif" font-size="46" font-weight="700" fill="url(#name)" letter-spacing="-.5">Abhiman Theekshana</text>
  <text x="398" y="203" font-family="'Segoe UI',Inter,-apple-system,BlinkMacSystemFont,sans-serif" font-size="18" fill="#9aa4b2" letter-spacing=".6">AI &#183; Computer Vision &#183; Full-stack Engineering</text>
  {chip_svg}
  <text x="398" y="300" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="13.5" fill="#6e7681">
    <tspan fill="#3fb950">&#9679;</tspan> Inivos &#160;/&#160; Sri Lanka &#160;/&#160; github.com/Abhiman-Theekshana
  </text>
  <line x1="398" y1="72" x2="520" y2="72" stroke="url(#line)" stroke-width="2"/>
</g>
</svg>'''


def social_svg(dots, bbox, rows):
    """1280x640 share card for the repository's 'Social preview' setting."""
    minx, miny, maxx, maxy = bbox
    dw = maxx - minx + 1
    dh = maxy - miny + 1
    scale = 540 / dh
    px_w = dw * scale
    ox, oy = -minx, -miny

    by_row = {}
    for gx, gy, r, color in dots:
        by_row.setdefault(gy, []).append((gx + ox, gy + oy, r, color))

    body = []
    total = max(by_row) - min(by_row) + 1 or 1
    for gy in sorted(by_row):
        delay = (gy - min(by_row)) / total * 2.4
        body.append(
            '<g class="r" style="animation-delay:%.2fs">' % delay
            + "".join(
                '<circle cx="%g" cy="%g" r="%.2f" fill="%s"/>' % (x, y, r, hexc(c))
                for x, y, r, c in by_row[gy]
            )
            + "</g>"
        )

    tx = 1280 - 95 - px_w
    ty = (640 - dh * scale) / 2

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 640" width="1280" height="640" role="img" aria-label="Abhiman Theekshana - Software Engineer">
<style>
  .r{{animation:pop .5s cubic-bezier(.2,.8,.3,1) both}}
  @keyframes pop{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:none}}}}
  @media (prefers-reduced-motion:reduce){{.r{{opacity:1;animation:none}}}}
</style>
<defs>
  <radialGradient id="glow" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#1f6feb" stop-opacity=".5"/>
    <stop offset="100%" stop-color="#1f6feb" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="name" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0%" stop-color="#e6edf3"/>
    <stop offset="45%" stop-color="#a5d6ff"/>
    <stop offset="100%" stop-color="#58a6ff"/>
  </linearGradient>
  <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">
    <circle cx="1" cy="1" r="1" fill="#58a6ff" fill-opacity=".12"/>
  </pattern>
</defs>

<rect width="1280" height="640" fill="#0d1117"/>
<rect width="1280" height="640" fill="url(#grid)"/>
<circle cx="{tx + px_w / 2:.0f}" cy="320" r="300" fill="url(#glow)"/>
<circle cx="{tx + px_w / 2:.0f}" cy="320" r="248" fill="none" stroke="#1f6feb" stroke-opacity=".28" stroke-dasharray="3 8"/>
<g transform="translate({tx:.2f},{ty:.2f}) scale({scale:.4f})">{''.join(body)}</g>

<rect x="96" y="196" width="5" height="84" rx="2.5" fill="#58a6ff"/>
<text x="126" y="222" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="19" fill="#8b949e">
  // hello_world
</text>
<text x="124" y="292" font-family="'Segoe UI',Inter,-apple-system,BlinkMacSystemFont,sans-serif" font-size="74" font-weight="700" fill="url(#name)" letter-spacing="-1">Abhiman</text>
<text x="124" y="372" font-family="'Segoe UI',Inter,-apple-system,BlinkMacSystemFont,sans-serif" font-size="74" font-weight="700" fill="url(#name)" letter-spacing="-1">Theekshana</text>
<text x="126" y="430" font-family="'Segoe UI',Inter,-apple-system,BlinkMacSystemFont,sans-serif" font-size="23" fill="#9aa4b2" letter-spacing=".5">AI &#183; Computer Vision &#183; Full-stack Engineering</text>
<text x="126" y="512" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="17" fill="#6e7681">
  <tspan fill="#3fb950">&#9679;</tspan> Inivos &#160;/&#160; Sri Lanka
</text>
<text x="126" y="548" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="17" fill="#58a6ff">github.com/Abhiman-Theekshana</text>
</svg>'''


def divider_svg():
    dots = []
    n = 96
    cx = 6
    for i in range(n):
        wave = math.sin(i / n * math.pi * 4) * 0.5 + 0.5
        r = 0.8 + 2.2 * wave
        dots.append(
            '<circle cx="%g" cy="6" r="%.2f" fill="#58a6ff" opacity="%.2f">'
            '<animate attributeName="r" values="%.2f;%.2f;%.2f" dur="2.4s" begin="%.2fs" repeatCount="indefinite"/>'
            "</circle>" % (cx, r, 0.25 + 0.55 * wave, r, r + 1.3, r, i * 0.05)
        )
        cx += 7.4
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %g 12" width="%g" height="12" role="presentation">%s</svg>'
        % (cx, cx, "".join(dots))
    )


def preview(dots, bbox, path):
    minx, miny, maxx, maxy = bbox
    s = 6
    w = (maxx - minx + 1) * s + 40
    h = (maxy - miny + 1) * s + 40
    im = Image.new("RGB", (w, h), (13, 17, 23))
    d = ImageDraw.Draw(im)
    for gx, gy, r, color in dots:
        x = (gx - minx) * s + 20 + s / 2
        y = (gy - miny) * s + 20 + s / 2
        rr = r * s
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=color)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path)


def main():
    if len(sys.argv) < 2:
        print("usage: python scripts/build_assets.py <avatar.png>")
        raise SystemExit(1)

    img = Image.open(sys.argv[1]).convert("RGB")
    side = min(img.size)
    img = img.crop(
        ((img.width - side) // 2, (img.height - side) // 2,
         (img.width + side) // 2, (img.height + side) // 2)
    )

    dots, bbox, rows = sample_dots(img)
    print("dots:", len(dots), "bbox:", bbox)

    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)

    portrait, w, h = dots_svg(dots, bbox, rows)
    with open(os.path.join(ROOT, "assets", "portrait-dots.svg"), "w", encoding="utf-8") as f:
        f.write(portrait)
    print("portrait-dots.svg", w, h, len(portrait), "bytes")

    hero = hero_svg(dots, bbox, rows)
    with open(os.path.join(ROOT, "assets", "hero.svg"), "w", encoding="utf-8") as f:
        f.write(hero)
    print("hero.svg", len(hero), "bytes")

    with open(os.path.join(ROOT, "assets", "dot-divider.svg"), "w", encoding="utf-8") as f:
        f.write(divider_svg())

    with open(os.path.join(ROOT, "build", "social-preview.svg"), "w", encoding="utf-8") as f:
        f.write(social_svg(dots, bbox, rows))
    print("build/social-preview.svg written")

    preview(dots, bbox, os.path.join(ROOT, "build", "preview.png"))


if __name__ == "__main__":
    main()
