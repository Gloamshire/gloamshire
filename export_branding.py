"""Rasterise the brand SVGs to PNG. Runs on GitHub Actions, not on the laptop."""

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BRANDING = ROOT / "branding"
ASSETS = ROOT / "dashboard" / "assets"

SOURCES = [
    BRANDING / "profile_photo.svg",
    BRANDING / "channel_banner.svg",
    BRANDING / "playlist_covers" / "slot_1.svg",
    BRANDING / "playlist_covers" / "slot_2.svg",
    BRANDING / "playlist_covers" / "slot_3.svg",
]


def svg_size(svg_text):
    """Read the pixel size from the root viewBox."""
    match = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg_text)
    if not match:
        raise ValueError("SVG has no 'viewBox=\"0 0 W H\"'")
    return int(match.group(1)), int(match.group(2))


def check_bio():
    bio = (BRANDING / "bio.txt").read_text(encoding="utf-8").strip()
    if len(bio) > 80:
        raise ValueError(f"Bio is {len(bio)} characters; the limit is 80")
    print(f"Bio OK: {len(bio)}/80 characters")


def export_all():
    from playwright.sync_api import sync_playwright

    ASSETS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for source in SOURCES:
            svg = source.read_text(encoding="utf-8")
            width, height = svg_size(svg)
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(
                "<style>html,body{margin:0;background:#0A0F14}svg{display:block}</style>" + svg
            )
            page.evaluate("document.fonts.ready")
            target = source.with_suffix(".png")
            page.screenshot(path=str(target))
            page.close()

            asset_name = target.name
            if source.parent.name == "playlist_covers":
                asset_name = f"playlist_{target.name}"
            shutil.copyfile(target, ASSETS / asset_name)
            print(f"Exported {target.relative_to(ROOT)} ({width}x{height})")
        browser.close()


if __name__ == "__main__":
    check_bio()
    export_all()
