#!/usr/bin/env python3
"""Strict, dependency-free SVG and README reference validation."""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CARDS = ROOT / "profile" / "cards"
EXPECTED = {
    "header.svg", "about.svg", "engineering-impact.svg", "tech-stack.svg",
    "github-stats.svg", "languages.svg", "streak.svg", "contribution-tetris.svg",
    "contribution-activity.svg", "trophies.svg", "github-achievements.svg", "awards.svg",
    "project-fyp.svg", "project-vericargo.svg", "project-logiwise.svg",
    "project-tariff-copilot.svg", "other-projects.svg", "experience.svg", "leadership.svg",
    "contact-github.svg", "contact-linkedin.svg", "contact-portfolio.svg", "contact-email.svg",
    "footer.svg",
}

errors = []
actual = {p.name for p in CARDS.glob("*.svg")}
for name in sorted(EXPECTED - actual):
    errors.append(f"missing card: {name}")
for path in sorted(CARDS.glob("*.svg")):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        errors.append(f"{path.name}: invalid XML: {exc}")
        continue
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        errors.append(f"{path.name}: root is not SVG")
    text = path.read_text(encoding="utf-8")
    if "<script" in text.lower():
        errors.append(f"{path.name}: contains JavaScript")
    if "aria-labelledby" not in text or "<title" not in text:
        errors.append(f"{path.name}: missing accessible title")

readme = (ROOT / "README.md").read_text(encoding="utf-8")
for name in sorted(EXPECTED):
    if f"./profile/cards/{name}" not in readme:
        errors.append(f"README does not reference {name}")

if errors:
    print("\n".join(errors), file=sys.stderr)
    raise SystemExit(1)
print(f"Validated {len(actual)} SVG cards and all README references.")
