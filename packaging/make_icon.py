"""Generate the macOS application icon from the bundled logo."""

from pathlib import Path
import subprocess

from PIL import Image, ImageChops, ImageDraw


ROOT = Path(__file__).resolve().parent
ICONSET = ROOT / "SpanRelay.iconset"


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=radius, fill=255
    )
    return mask


def build_master() -> Image.Image:
    size = 1024
    source = Image.open(ROOT / "logo-source.png").convert("RGBA")
    image = source.resize((size, size), Image.Resampling.LANCZOS)
    existing_alpha = image.getchannel("A")
    image.putalpha(ImageChops.multiply(existing_alpha, rounded_mask(size, 224)))
    return image


def main() -> None:
    if ICONSET.exists():
        for child in ICONSET.iterdir():
            child.unlink()
        ICONSET.rmdir()
    ICONSET.mkdir()
    master = build_master()
    sizes = (16, 32, 128, 256, 512)
    for size in sizes:
        master.resize((size, size), Image.Resampling.LANCZOS).save(
            ICONSET / f"icon_{size}x{size}.png"
        )
        double = size * 2
        master.resize((double, double), Image.Resampling.LANCZOS).save(
            ICONSET / f"icon_{size}x{size}@2x.png"
        )
    subprocess.run(
        [
            "iconutil",
            "-c",
            "icns",
            str(ICONSET),
            "-o",
            str(ROOT / "SpanRelay.icns"),
        ],
        check=True,
    )
    print(ROOT / "SpanRelay.icns")


if __name__ == "__main__":
    main()
