"""Export SVG figures to vector PDF (and PNG previews) with headless Chrome.

Usage (from the repository root):
  python3 figures/export_pdf.py paper/figures PREVIEW_DIR figures/*.svg
Needs Google Chrome; text stays vector.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def size(svg_text):
    w = float(re.search(r"width=['\"]([\d.]+)", svg_text).group(1))
    h = float(re.search(r"height=['\"]([\d.]+)", svg_text).group(1))
    return w, h


def export(svg_path, out_dir, png_dir):
    svg_text = svg_path.read_text()
    w, h = size(svg_text)
    html = (f"<!DOCTYPE html><html><head><style>@page {{ size: {w}px {h}px; margin: 0 }}"
            f"html,body {{ margin:0; padding:0 }} svg {{ display:block }}</style></head>"
            f"<body>{svg_text}</body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(html)
        common = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars"]
        pdf = out_dir / (svg_path.stem + ".pdf")
        subprocess.run(common + ["--no-pdf-header-footer", f"--print-to-pdf={pdf}", page.as_uri()],
                       check=True, capture_output=True)
        png = png_dir / (svg_path.stem + ".png")
        subprocess.run(common + ["--force-device-scale-factor=2", f"--window-size={int(w)},{int(h)}",
                                 f"--screenshot={png}", page.as_uri()], check=True, capture_output=True)
    print(f"{svg_path.name}: {w:g}x{h:g} -> {pdf.name}, {png.name}")


if __name__ == "__main__":
    out_dir, png_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)
    for arg in sys.argv[3:]:
        export(Path(arg), out_dir, png_dir)
