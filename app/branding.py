"""The Citichoice Desk logo, inlined so it follows the light/dark theme (its text uses the page's --ink colour)."""
import functools
import pathlib
import re

_FILE = pathlib.Path(__file__).parent / "data" / "logo.svg"


@functools.lru_cache(maxsize=8)
def logo_svg(height_px: int = 34) -> str:
    svg = _FILE.read_text(encoding="utf-8")
    svg = re.sub(r"<\?xml[^>]*\?>\s*", "", svg)
    svg = re.sub(r"\sxmlns:c2pa=\"[^\"]*\"", "", svg)
    svg = svg.replace('fill="#001A32"', 'style="fill:var(--ink,#001A32)"')
    svg = svg.replace('fill="#D6336C"', 'style="fill:var(--accent,var(--brand,#D6336C))"')
    svg = svg.replace("<svg ", f'<svg style="height:{height_px}px;width:auto;display:block;max-width:100%" ', 1)
    return svg.strip()
