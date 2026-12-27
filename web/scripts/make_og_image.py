"""Draw the social preview image web/public/og-image.png (1200 x 630).

Uses the app's dark-theme colour tokens (web/src/ui/tokens.css) and the Inter variable font that the app already
ships (web/node_modules/@fontsource-variable/inter). Needs Pillow, which is already in the repo's uv environment:

    uv run --no-sync python web/scripts/make_og_image.py

The output is committed; re-run only when the design changes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WEB = Path(__file__).resolve().parent.parent
FONT = WEB / "node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2"
OUT = WEB / "public/og-image.png"

W, H = 1200, 630
S = 2  # draw at 2x, then downscale for smooth edges

# dark theme tokens
BG = "#0f1418"
SURFACE = "#151c21"
BORDER = "#26313a"
TEXT = "#e6edf0"
MUTED = "#9aa8b1"
ACCENT = "#7fd1b9"
OK = "#5fd39a"
WARN = "#f2c94c"
BAD = "#ff8a80"


def font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size * S)
    f.set_variation_by_axes([weight])
    return f


def mix(hex_a: str, hex_b: str, t: float) -> tuple[int, int, int]:
    a = [int(hex_a[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i : i + 2], 16) for i in (1, 3, 5)]
    r, g, bl = (round(x + (y - x) * t) for x, y in zip(a, b, strict=True))
    return (r, g, bl)


def main() -> int:
    if not FONT.exists():
        print(f"font not found: {FONT} (run npm ci in web/)", file=sys.stderr)
        return 1
    img = Image.new("RGB", (W * S, H * S), BG)
    d = ImageDraw.Draw(img)

    def px(v: float) -> int:
        return round(v * S)

    left = 80
    # brand row
    d.ellipse([px(left), px(78), px(left + 18), px(96)], fill=ACCENT)
    d.text((px(left + 32), px(87)), "Voice Agent Audit", font=font(28, 600), fill=TEXT, anchor="lm")

    # headline + tagline
    d.text((px(left), px(196)), "Test your voice bot", font=font(52, 700), fill=TEXT, anchor="ls")
    d.text((px(left), px(262)), "before your customers do.", font=font(52, 700), fill=ACCENT, anchor="ls")
    tag = font(26, 400)
    d.text((px(left), px(334)), "AI callers phone your bot. Every broken rule is", font=tag, fill=MUTED, anchor="ls")
    d.text((px(left), px(372)), "pinned to the exact turn.", font=tag, fill=MUTED, anchor="ls")

    # verdict motif: Green / Yellow / Red chips on a card
    cx, cy, cw, ch = 820, 150, 300, 300
    d.rounded_rectangle(
        [px(cx), px(cy), px(cx + cw), px(cy + ch)], radius=px(16), fill=SURFACE, outline=BORDER, width=px(2)
    )
    d.text((px(cx + 28), px(cy + 46)), "Go-live verdict", font=font(22, 600), fill=MUTED, anchor="ls")
    chips = [("Green", "go live", OK), ("Yellow", "fix first", WARN), ("Red", "blocked", BAD)]
    for i, (name, note, colour) in enumerate(chips):
        top = cy + 76 + i * 70
        d.rounded_rectangle(
            [px(cx + 24), px(top), px(cx + cw - 24), px(top + 52)],
            radius=px(26),
            fill=mix(SURFACE, colour, 0.16),
            outline=mix(SURFACE, colour, 0.55),
            width=px(2),
        )
        d.ellipse([px(cx + 44), px(top + 18), px(cx + 60), px(top + 34)], fill=colour)
        d.text((px(cx + 76), px(top + 26)), name, font=font(24, 700), fill=colour, anchor="lm")
        d.text((px(cx + cw - 44), px(top + 26)), note, font=font(20, 500), fill=MUTED, anchor="rm")

    # footer
    d.line([px(left), px(500), px(W - 80), px(500)], fill=BORDER, width=px(2))
    foot = font(24, 500)
    d.text(
        (px(left), px(552)),
        "Free · runs in your browser · fictional data · open source",
        font=foot,
        fill=MUTED,
        anchor="ls",
    )
    d.text((px(W - 80), px(552)), "MIT", font=foot, fill=MUTED, anchor="rs")

    img = img.resize((W, H), Image.Resampling.LANCZOS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, optimize=True)
    print(f"wrote {OUT.relative_to(WEB.parent)} ({OUT.stat().st_size // 1024} kB, {W}x{H})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
