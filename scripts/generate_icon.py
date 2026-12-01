"""Generate the multi-resolution Swiss geometric icon (assets/icon.ico) for RoomStage Lite."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def build_icon(size: int = 256) -> Image.Image:
    # Render at 4x supersampling for crisp anti-aliased geometry
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(s * 0.04)
    # Warm Swiss paper square with sharp carbon-black architectural border
    draw.rectangle(
        (pad, pad, s - pad, s - pad),
        fill=(245, 244, 240, 255),
        outline=(17, 17, 17, 255),
        width=max(4, int(s * 0.042)),
    )
    # Outer precision acoustic phase ring (carbon black)
    r_outer = int(s * 0.30)
    cx = cy = s // 2
    draw.ellipse(
        (cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer),
        outline=(17, 17, 17, 255),
        width=max(4, int(s * 0.055)),
    )
    # Inner signal vermilion phase core dot
    r_inner = int(s * 0.135)
    draw.ellipse(
        (cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner),
        fill=(225, 38, 28, 255),
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    out_dir = Path(__file__).resolve().parent.parent / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    ico_path = out_dir / "icon.ico"
    base = build_icon(256)
    base.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated icon: {ico_path}")


if __name__ == "__main__":
    main()
