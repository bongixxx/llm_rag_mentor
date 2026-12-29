"""Генерирует многоразмерную иконку installer/argument.ico (логотип «Аргумент»)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT_PATH = Path(__file__).resolve().parent / "argument.ico"


def render_icon(size: int = 512) -> Image.Image:
    # Рисуем в высоком разрешении (512px) с плавным сглаживанием
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Мягкий скруглённый квадрат фона
    pad = int(size * 0.04)
    radius = int(size * 0.22)
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=radius,
        fill="#FFFFFF",
        outline="#DAD6F8",
        width=max(2, int(size * 0.025)),
    )

    # Лёгкая лавандовая подложка внутри
    inner_pad = int(size * 0.11)
    draw.rounded_rectangle(
        (inner_pad, inner_pad, size - inner_pad, size - inner_pad),
        radius=int(size * 0.16),
        fill="#F4F2FF",
    )

    # Фирменная раскрытая книга #5845E9 (по мотивам SVG логотипа из Figma)
    def pt(x: float, y: float) -> tuple[float, float]:
        # Масштабируем из viewBox 40x40 в центральную область
        scale = size * 0.017
        ox = size * 0.16
        oy = size * 0.15
        return (ox + x * scale, oy + y * scale)

    left_page = [
        pt(4, 9.0),
        pt(11.5, 10.6),
        pt(19.0, 14.3),
        pt(19.0, 33.0),
        pt(11.5, 29.8),
        pt(4, 27.6),
    ]
    right_page = [
        pt(36, 9.0),
        pt(28.5, 10.6),
        pt(21.0, 14.3),
        pt(21.0, 33.0),
        pt(28.5, 29.8),
        pt(36, 27.6),
    ]
    draw.polygon(left_page, fill="#5845E9")
    draw.polygon(right_page, fill="#4232C7")
    return img


def main() -> int:
    base = render_icon(512)
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    base.save(OUT_PATH, format="ICO", sizes=sizes)
    print(f"Иконка создана: {OUT_PATH} ({OUT_PATH.stat().st_size} байт)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
