#!/usr/bin/env python3
"""Generate the complete animated GitHub profile card set.

The renderer is intentionally deterministic. Public REST data is refreshed when
network access is available; contribution data uses GitHub GraphQL only when a
GITHUB_TOKEN is present. Failed refreshes never overwrite a valid cache.
"""

from __future__ import annotations

import base64
import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except ImportError:  # The GitHub workflow installs Pillow; stdlib fallback keeps local rendering possible.
    Image = None

try:
    from fontTools.ttLib import TTFont
except ImportError:  # Font validation remains optional in constrained local environments.
    TTFont = None

ROOT = Path(__file__).resolve().parent
CARDS = ROOT / "cards"
ASSETS = ROOT / "assets"
FONTS = ROOT / "fonts"
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
ICONS = json.loads((ROOT / "icons.json").read_text(encoding="utf-8"))["icons"]
STATIC = os.getenv("STATIC", "0") == "1"
NOW = dt.datetime.now(dt.timezone.utc)

BG = "#0F1012"
BORDER = "#26292E"
TEXT = "#F3EEE6"
MUTED = "#A29C94"
ORANGE = "#FF8A3D"
YELLOW = "#FFD45C"
SAGE = "#8FD694"
PINK = "#FF9EB1"


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def request_json(url: str, token: str | None = None, method: str = "GET", data: bytes | None = None) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "sky12ler-profile-renderer/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers, method=method, data=data)
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def load_cache() -> dict[str, Any]:
    cache = ASSETS / "github-data.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"stats": dict(CONFIG["github_fallback"]), "languages": {}, "contributions": [], "achievements": []}


def refresh_github() -> dict[str, Any]:
    """Fetch only public data; keep prior valid data on any failure."""
    cached = load_cache()
    username = CONFIG["profile"]["username"]
    token = os.getenv("GITHUB_TOKEN")
    try:
        user = request_json(f"https://api.github.com/users/{username}", token)
        repos: list[dict[str, Any]] = []
        page = 1
        while True:
            batch = request_json(
                f"https://api.github.com/users/{username}/repos?per_page=100&page={page}&type=owner&sort=updated",
                token,
            )
            repos.extend(r for r in batch if not r.get("fork"))
            if len(batch) < 100:
                break
            page += 1
        language_bytes: dict[str, int] = {}
        for repo in repos:
            try:
                langs = request_json(repo["languages_url"], token)
            except Exception:
                continue
            for language, count in langs.items():
                language_bytes[language] = language_bytes.get(language, 0) + int(count)
        stats = dict(cached.get("stats", {}))
        stats.update({
            "public_repositories": int(user.get("public_repos", len(repos))),
            "followers": int(user.get("followers", 0)),
            "following": int(user.get("following", 0)),
            "stars": sum(int(r.get("stargazers_count", 0)) for r in repos),
            "account_created": user.get("created_at"),
            "last_updated": NOW.date().isoformat(),
        })
        if token:
            for key, query in {
                "commits": f"author:{username}",
                "pull_requests": f"author:{username} type:pr",
                "issues": f"author:{username} type:issue",
            }.items():
                endpoint = "commits" if key == "commits" else "issues"
                result = request_json(f"https://api.github.com/search/{endpoint}?q={urllib.parse.quote(query)}&per_page=1", token)
                stats[key] = int(result.get("total_count", 0))
            query = {
                "query": "query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){contributionsCollection(from:$from,to:$to){contributionCalendar{totalContributions weeks{contributionDays{date contributionCount contributionLevel}}}}}}",
                "variables": {
                    "login": username,
                    "from": f"{NOW.year}-01-01T00:00:00Z",
                    "to": NOW.strftime("%Y-%m-%dT23:59:59Z"),
                },
            }
            graph = request_json("https://api.github.com/graphql", token, "POST", json.dumps(query).encode("utf-8"))
            calendar = graph["data"]["user"]["contributionsCollection"]["contributionCalendar"]
            days = [d for week in calendar["weeks"] for d in week["contributionDays"]]
            stats["yearly_contributions"] = int(calendar["totalContributions"])
            current, longest, run = 0, 0, 0
            for day in days:
                run = run + 1 if day["contributionCount"] > 0 else 0
                longest = max(longest, run)
            for day in reversed(days):
                if day["contributionCount"] > 0:
                    current += 1
                elif day["date"] != NOW.date().isoformat():
                    break
            stats["current_streak"], stats["longest_streak"] = current, longest
            cached["contributions"] = days
        cached.update({"stats": stats, "languages": language_bytes, "repositories": [
            {"name": r["name"], "url": r["html_url"], "stars": r.get("stargazers_count", 0), "language": r.get("language")}
            for r in repos
        ]})
        try:
            req = urllib.request.Request(
                f"https://github.com/{username}?tab=achievements",
                headers={"User-Agent": "Mozilla/5.0 sky12ler-profile-renderer/1.0"},
            )
            with urllib.request.urlopen(req, timeout=25) as response:
                achievement_html = response.read().decode("utf-8", errors="ignore").lower()
            known = {
                "pull-shark": "Pull Shark", "quickdraw": "Quickdraw", "yolo": "YOLO",
                "pair-extraordinaire": "Pair Extraordinaire", "starstruck": "Starstruck",
                "galaxy-brain": "Galaxy Brain", "arctic-code-vault-contributor": "Arctic Code Vault Contributor",
            }
            cached["achievements"] = [label for slug, label in known.items() if f"/achievements/{slug}" in achievement_html]
        except Exception:
            # Keep the last verified set; never infer achievements from activity metrics.
            pass
        ASSETS.mkdir(parents=True, exist_ok=True)
        (ASSETS / "github-data.json").write_text(json.dumps(cached, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"warning: GitHub refresh unavailable ({exc}); preserving cache", file=sys.stderr)
    return cached


def refresh_avatar() -> Path | None:
    target = ASSETS / "avatar.jpg"
    try:
        req = urllib.request.Request(CONFIG["profile"]["avatar_url"], headers={"User-Agent": "sky12ler-profile-renderer/1.0"})
        with urllib.request.urlopen(req, timeout=25) as response:
            payload = response.read()
        if len(payload) > 1000:
            ASSETS.mkdir(parents=True, exist_ok=True)
            if Image is not None:
                with Image.open(BytesIO(payload)) as image:
                    image = image.convert("RGB")
                    image.thumbnail((640, 640), Image.Resampling.LANCZOS)
                    image.save(target, "JPEG", quality=88, optimize=True, progressive=True)
            else:
                target.write_bytes(payload)
    except Exception as exc:
        print(f"warning: avatar refresh unavailable ({exc})", file=sys.stderr)
    return target if target.exists() else None


def font_css() -> str:
    specs = [
        ("Bricolage", "bricolage-grotesque-500.woff2", 500),
        ("Bricolage", "bricolage-grotesque-700.woff2", 700),
        ("Bricolage", "bricolage-grotesque-800.woff2", 800),
        ("Fragment", "fragment-mono-regular.woff2", 400),
    ]
    rules = []
    for family, filename, weight in specs:
        path = FONTS / filename
        if path.exists():
            if TTFont is not None:
                # Opening through fontTools catches corrupt downloads before embedding.
                with TTFont(path, lazy=True) as font:
                    if "cmap" not in font:
                        raise ValueError(f"font has no cmap table: {filename}")
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};src:url(data:font/woff2;base64,{data}) format('woff2')}}")
    return "".join(rules)


def svg_open(width: int, height: int, title: str, extra_defs: str = "") -> str:
    motion = "animation:none!important" if STATIC else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{esc(title)}</title><desc id="desc">{esc(title)}. Generated from profile/config.json.</desc>
<defs>
  <linearGradient id="accent" x1="0" x2="1"><stop stop-color="{ORANGE}"/><stop offset=".5" stop-color="{YELLOW}"/><stop offset="1" stop-color="{SAGE}"/></linearGradient>
  <radialGradient id="sphere" cx="32%" cy="24%"><stop stop-color="#fff"/><stop offset=".62" stop-color="#E9E2D7"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>
  <linearGradient id="metal"><stop stop-color="#6F5830"/><stop offset=".28" stop-color="#FFECA0"/><stop offset=".55" stop-color="#B98027"/><stop offset=".8" stop-color="#FFF2B0"/><stop offset="1" stop-color="#6F5830"/></linearGradient>
  <filter id="shadow" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="10" stdDeviation="13" flood-opacity=".35"/></filter>
{extra_defs}
</defs>
<style>{font_css()}
  .card{{fill:{BG};stroke:{BORDER};stroke-width:2}} .t{{font-family:'Bricolage','Segoe UI',sans-serif;fill:{TEXT}}}
  .m{{font-family:'Bricolage','Segoe UI',sans-serif;fill:{MUTED}}} .mono{{font-family:'Fragment','Cascadia Mono',monospace}}
  .shine{{animation:shine 5.5s ease-in-out infinite}} .float{{animation:float 5s ease-in-out infinite}} .pulse{{animation:pulse 2s ease-in-out infinite}}
  @keyframes shine{{0%,58%{{transform:translateX(-260px)}}90%,100%{{transform:translateX(1450px)}}}}
  @keyframes float{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-7px)}}}}
  @keyframes pulse{{0%,100%{{opacity:.55}}50%{{opacity:1}}}}
  @media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
  .shine,.float,.pulse{{{motion}}}
</style><rect class="card" x="1" y="1" width="{width-2}" height="{height-2}" rx="18"/>'''


def svg_close() -> str:
    return "</svg>"


def heading(kicker: str, title: str, subtitle: str = "", y: int = 64) -> str:
    out = f'<text class="t mono" x="52" y="{y}" font-size="15" fill="{ORANGE}" letter-spacing="2">{esc(kicker)}</text>'
    out += f'<text class="t" x="52" y="{y+52}" font-size="38" font-weight="800">{esc(title)}</text>'
    if subtitle:
        out += f'<text class="m" x="52" y="{y+82}" font-size="17">{esc(subtitle)}</text>'
    return out


def lines(text: str, x: int, y: int, width_chars: int, size: int = 18, line_height: int = 28, cls: str = "m") -> str:
    words, rows, row = text.split(), [], ""
    for word in words:
        candidate = f"{row} {word}".strip()
        if len(candidate) > width_chars and row:
            rows.append(row); row = word
        else:
            row = candidate
    if row:
        rows.append(row)
    return "".join(f'<text class="{cls}" x="{x}" y="{y+i*line_height}" font-size="{size}">{esc(value)}</text>' for i, value in enumerate(rows))


def pill(x: int, y: int, text: str, color: str = BORDER) -> str:
    width = max(72, len(text) * 8 + 28)
    return f'<g><rect x="{x}" y="{y}" width="{width}" height="30" rx="15" fill="{color}"/><text class="t mono" x="{x+14}" y="{y+20}" font-size="12">{esc(text)}</text></g>'


def write_card(name: str, body: str) -> None:
    CARDS.mkdir(parents=True, exist_ok=True)
    if STATIC:
        body = re.sub(r"<animate(?:Transform|Motion)?\b[^>]*/>", "", body)
    path = CARDS / name
    path.write_text(body, encoding="utf-8", newline="\n")


def render_header(data: dict[str, Any], avatar: Path | None) -> str:
    p, stats = CONFIG["profile"], data["stats"]
    avatar_uri = ""
    if avatar:
        mime = "image/png" if avatar.suffix.lower() == ".png" else "image/jpeg"
        avatar_uri = f"data:{mime};base64,{base64.b64encode(avatar.read_bytes()).decode('ascii')}"
    defs = '<clipPath id="avatarClip"><circle cx="282" cy="282" r="158"/></clipPath>'
    out = svg_open(1280, 590, "Hii Zi Wei animated engineering profile", defs)
    out += '<circle cx="282" cy="282" r="191" fill="none" stroke="url(#accent)" stroke-width="7" stroke-dasharray="38 12"><animateTransform attributeName="transform" type="rotate" from="0 282 282" to="360 282 282" dur="18s" repeatCount="indefinite"/></circle>'
    out += '<circle cx="282" cy="282" r="174" fill="none" stroke="#3B3E44" stroke-dasharray="2 13" stroke-width="3"/>'
    if avatar_uri:
        out += f'<image href="{avatar_uri}" x="124" y="124" width="316" height="316" preserveAspectRatio="xMidYMid slice" clip-path="url(#avatarClip)"/>'
        tile = 15.8
        for row in range(20):
            for col in range(20):
                i, x, y = row*20+col, 124+col*tile, 124+row*tile
                delay = (i % 37) * .012
                dx, dy = ((i*47)%230)-115, ((i*73)%230)-115
                out += f'<rect x="{x:.1f}" y="{y:.1f}" width="{tile+.3:.1f}" height="{tile+.3:.1f}" fill="none" stroke="{ORANGE}" stroke-opacity=".22" clip-path="url(#avatarClip)"><animate attributeName="x" values="{x+dx:.1f};{x:.1f};{x:.1f};{x+dx:.1f}" keyTimes="0;.18;.75;1" dur="14s" begin="{delay:.2f}s" repeatCount="indefinite"/><animate attributeName="y" values="{y+dy:.1f};{y:.1f};{y:.1f};{y+dy:.1f}" keyTimes="0;.18;.75;1" dur="14s" begin="{delay:.2f}s" repeatCount="indefinite"/></rect>'
    else:
        out += '<circle cx="282" cy="282" r="158" fill="#1C1E22"/><text class="t" x="282" y="304" font-size="70" font-weight="800" text-anchor="middle">HZ</text>'
    orbit_names = ["Python","Amazon Web Services","Google Cloud","Google Gemini","NVIDIA CUDA","React","Next.js","GitHub"]
    for i, name in enumerate(orbit_names):
        a = math.tau*i/len(orbit_names); x, y = 282+205*math.cos(a), 282+205*math.sin(a)
        meta = ICONS[name]
        out += f'<g class="float" style="animation-delay:-{i*.45}s"><circle cx="{x:.1f}" cy="{y:.1f}" r="24" fill="#F3EEE6" stroke="{meta["color"]}" stroke-width="3"/><text x="{x:.1f}" y="{y+5:.1f}" font-family="Arial" font-size="10" font-weight="700" fill="{meta["color"]}" text-anchor="middle">{esc(meta["glyph"])}</text></g>'
    out += f'<circle class="pulse" cx="402" cy="401" r="13" fill="{SAGE}" stroke="{BG}" stroke-width="7"/>'
    out += f'<text class="t mono" x="530" y="82" font-size="16" fill="{ORANGE}">~/github $ whoami</text>'
    out += f'<text class="t" x="530" y="162" font-size="70" font-weight="800">{esc(p["name"])}</text>'
    roles = p["roles"]
    for i, role in enumerate(roles):
        opacity = "1" if i == 0 else "0"
        out += f'<text class="t mono" x="532" y="213" font-size="23" fill="{ORANGE}" opacity="{opacity}">{esc(role)}<animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;.08;.20;.25;1" begin="{i*3.5}s" dur="14s" repeatCount="indefinite"/></text>'
    out += f'<rect class="pulse" x="1046" y="191" width="13" height="25" fill="{ORANGE}"/>'
    info = [p["headline"], p["location"], p["university"], f'{p["degree"]} · 2023–2026', f'CGPA: {p["cgpa"]}', p["availability"]]
    for i, value in enumerate(info):
        out += f'<text class="{ "t" if i==0 else "m"}" x="532" y="{260+i*35}" font-size="{18 if i else 19}" font-weight="{700 if i==0 else 500}">{esc(value)}</text>'
    metrics = [("Followers", stats.get("followers")), ("Stars", stats.get("stars")), ("Repos", stats.get("public_repositories")), ("2026 contributions", stats.get("yearly_contributions"))]
    for i, (label, value) in enumerate(metrics):
        x = 530 + i*176
        shown = "—" if value is None else str(value)
        out += f'<g><rect x="{x}" y="484" width="158" height="72" rx="14" fill="#17191C" stroke="{BORDER}"/><text class="t" x="{x+18}" y="517" font-size="25" font-weight="800">{shown}</text><text class="m mono" x="{x+18}" y="540" font-size="10">{esc(label)}</text></g>'
    out += '<rect class="shine" x="-250" y="0" width="130" height="590" fill="#fff" opacity=".035" transform="skewX(-15)"/>'
    return out + svg_close()


def render_about(avatar: Path | None) -> str:
    out = svg_open(1280, 1010, "About Skyler chat") + heading("ABOUT / CONVERSATION", "A builder who measures the outcome", "online · usually replies in a commit")
    y = 175
    for i, (question, answer) in enumerate(CONFIG["about"]):
        out += f'<g class="float" style="animation-delay:-{i*.7}s"><rect x="52" y="{y}" width="515" height="62" rx="20" fill="#1C1E22"/><text class="t" x="76" y="{y+38}" font-size="17">{esc(question)}</text></g>'
        y += 78
        height = 94 if len(answer) > 105 else 72
        out += f'<g><rect x="610" y="{y}" width="618" height="{height}" rx="20" fill="{ORANGE}"/><circle cx="650" cy="{y-13}" r="5" fill="{ORANGE}" opacity=".25"><animate attributeName="opacity" values=".2;1;.2" dur="1.2s" repeatCount="indefinite"/></circle>'
        out += lines(answer, 638, y+31, 72, 16, 23, "t") + '</g>'
        y += height + 24
    return out + svg_close()


def render_impact() -> str:
    out = svg_open(1280, 600, "Engineering impact dashboard") + heading("ENGINEERING IMPACT", "Not just code. Measurable outcomes.", "Controlled tests, prototypes and research benchmarks are labelled by scope.")
    for i, metric in enumerate(CONFIG["impact"]):
        col, row = i % 3, i // 3; x, y = 52+col*400, 186+row*180
        color = [ORANGE, PINK, SAGE, YELLOW, ORANGE, SAGE][i]
        out += f'<g class="float" style="animation-delay:-{i*.55}s"><rect x="{x}" y="{y}" width="376" height="150" rx="16" fill="#17191C" stroke="{BORDER}"/><rect x="{x}" y="{y}" width="7" height="150" rx="4" fill="{color}"/><text class="t" x="{x+28}" y="{y+52}" font-size="36" font-weight="800" fill="{color}">{esc(metric["value"])}</text><text class="t" x="{x+28}" y="{y+84}" font-size="17" font-weight="700">{esc(metric["label"])}</text><text class="m mono" x="{x+28}" y="{y+116}" font-size="11">{esc(metric["context"])}</text><rect x="{x+28}" y="{y+131}" width="315" height="5" rx="3" fill="#272A2F"/><rect x="{x+28}" y="{y+131}" width="{170+i*22}" height="5" rx="3" fill="{color}"/></g>'
    return out + svg_close()


def render_tech() -> str:
    out = svg_open(1280, 830, "Animated three ring technology stack") + heading("TECHNOLOGY ORBIT", "Engineering across AI, cloud and software", "Selected project evidence · node size does not imply equal expertise")
    centers = [(400,410,290,100,22),(650,420,330,128,20),(890,410,285,102,22)]
    colors = [ORANGE,SAGE,PINK]
    for ring, techs in enumerate(CONFIG["technologies"]):
        cx, cy, rx, ry, radius = centers[ring]
        out += f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" stroke="{colors[ring]}" stroke-opacity=".35" stroke-width="2" stroke-dasharray="8 11"/>'
        for i, name in enumerate(techs):
            a = math.tau*i/12 + ring*.38; x, y = cx+rx*math.cos(a), cy+ry*math.sin(a)
            scale = .72 + .3*((math.sin(a)+1)/2); meta = ICONS[name]
            out += f'<g transform="translate({x:.1f} {y:.1f}) scale({scale:.2f})"><circle r="{radius}" fill="url(#sphere)" stroke="{meta["color"]}" stroke-width="3" filter="url(#shadow)"/><ellipse cx="{-radius*.25}" cy="{-radius*.32}" rx="{radius*.34}" ry="{radius*.18}" fill="#fff" opacity=".72"/><text y="4" font-family="Arial" font-size="{9 if len(meta["glyph"])>2 else 11}" font-weight="700" fill="{meta["color"]}" text-anchor="middle">{esc(meta["glyph"])}</text><animateTransform attributeName="transform" additive="sum" type="rotate" from="0" to="{360 if ring%2==0 else -360}" dur="{24+ring*5}s" repeatCount="indefinite"/></g>'
    y = 675
    for i, line in enumerate(CONFIG["expertise"]):
        out += f'<text class="m mono" x="640" y="{y+i*29}" font-size="13" text-anchor="middle">{esc(line)}</text>'
    return out + svg_close()


def metric_value(stats: dict[str, Any], key: str) -> str:
    value = stats.get(key)
    return "Unavailable" if value is None else f"{value:,}" if isinstance(value, int) else str(value)


def compact_metric(stats: dict[str, Any], key: str) -> str:
    return "—" if stats.get(key) is None else metric_value(stats, key)


def render_stats(data: dict[str, Any]) -> str:
    stats = data["stats"]
    out = svg_open(630, 520, "GitHub statistics") + heading("GITHUB / PUBLIC", "Engineering activity", "Public GitHub scope · refreshed " + (stats.get("last_updated") or "when API access is available"), 48)
    keys = [("commits","Commits"),("pull_requests","Pull Requests"),("issues","Issues"),("stars","Stars"),("public_repositories","Repositories"),("followers","Followers")]
    vals = [stats.get(k) or 0 for k,_ in keys]; high = max(vals) if any(vals) else 1
    for i, (key,label) in enumerate(keys):
        x=58+i*87; h=38+110*math.log1p(vals[i])/math.log1p(high) if vals[i] else 22; y=395-h
        out += f'<polygon points="{x},{y} {x+30},{y-15} {x+58},{y} {x+28},{y+15}" fill="{[ORANGE,YELLOW,SAGE,PINK,ORANGE,SAGE][i]}"/><polygon points="{x+28},{y+15} {x+58},{y} {x+58},415 {x+28},430" fill="#6E5B4D"/><polygon points="{x},{y} {x+28},{y+15} {x+28},430 {x},415" fill="#3A3430"/><text class="t" x="{x+29}" y="{y-24}" text-anchor="middle" font-size="14" font-weight="800">{compact_metric(stats,key)}</text><text class="m mono" x="{x+29}" y="458" text-anchor="middle" font-size="9">{label}</text>'
    out += '<circle cx="518" cy="218" r="48" fill="url(#metal)" stroke="#FFECA0" stroke-width="3"/><text class="t" x="518" y="230" text-anchor="middle" font-size="34" font-weight="800">B+</text><text class="m mono" x="518" y="284" text-anchor="middle" font-size="9">CUSTOM PROFILE SCORE</text>'
    return out + svg_close()


def render_languages(data: dict[str, Any]) -> str:
    langs = data.get("languages", {}); total = sum(langs.values()); top = sorted(langs.items(), key=lambda x:x[1], reverse=True)[:7]
    colors = [ORANGE,YELLOW,SAGE,PINK,"#6EA8FE","#C084FC","#E5E7EB"]
    out = svg_open(630, 520, "Most used repository languages") + heading("LANGUAGES / BYTES", "Repository language mix", "Public, non-fork repositories · not an expertise score", 48)
    if not total:
        out += '<circle cx="225" cy="315" r="112" fill="none" stroke="#26292E" stroke-width="45"/><text class="m" x="225" y="310" text-anchor="middle" font-size="16">Data unavailable</text><text class="m mono" x="225" y="334" text-anchor="middle" font-size="10">Refresh with API access</text>'
    else:
        radius, circumference, offset = 95, 2*math.pi*95, 0.0
        for i, (name, count) in enumerate(top):
            share=count/total; dash=share*circumference
            out += f'<circle cx="225" cy="315" r="{radius}" fill="none" stroke="{colors[i]}" stroke-width="42" stroke-dasharray="{dash:.2f} {circumference-dash:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 225 315)"/>'
            offset += dash
        out += f'<text class="t" x="225" y="310" text-anchor="middle" font-size="22" font-weight="800">{esc(top[0][0])}</text><text class="m mono" x="225" y="335" text-anchor="middle" font-size="10">LEADING SHARE</text>'
    for i, (name,count) in enumerate(top if total else []):
        y=210+i*38; pct=100*count/total
        out += f'<circle cx="420" cy="{y-5}" r="6" fill="{colors[i]}"/><text class="t" x="438" y="{y}" font-size="14">{esc(name)}</text><text class="m mono" x="580" y="{y}" text-anchor="end" font-size="12">{pct:.1f}%</text>'
    return out + svg_close()


def render_streak(data: dict[str, Any]) -> str:
    s=data["stats"]; out=svg_open(1280,360,"GitHub contribution streak")+heading("CONTRIBUTION STREAK", "Consistency, with the calendar scope made explicit", "Current calendar year · a streak is consecutive days with one or more contributions")
    for i,(key,label,color) in enumerate([("yearly_contributions","Total contributions",ORANGE),("current_streak","Current streak",YELLOW),("longest_streak","Longest streak",SAGE)]):
        x=110+i*390; out+=f'<circle cx="{x+95}" cy="245" r="74" fill="#17191C" stroke="{color}" stroke-width="8" stroke-dasharray="350 115" transform="rotate(-90 {x+95} 245)"/><text class="t" x="{x+95}" y="244" font-size="32" font-weight="800" text-anchor="middle">{compact_metric(s,key)}</text><text class="m mono" x="{x+95}" y="272" font-size="11" text-anchor="middle">{label}</text>'
    return out+svg_close()


def render_tetris(data: dict[str, Any]) -> str:
    contrib=data.get("contributions",[]); out=svg_open(1280,500,"Contribution Tetris calendar")+heading("CONTRIBUTION TETRIS", "A year of work, assembled block by block", "Actual public contribution calendar · refreshed by GitHub Actions")
    out += f'<line x1="86" y1="158" x2="1190" y2="158" stroke="{YELLOW}" stroke-width="6"/><rect x="95" y="141" width="70" height="34" rx="6" fill="{YELLOW}"><animate attributeName="x" values="95;1080;95" dur="16s" repeatCount="indefinite"/></rect><line x1="130" y1="175" x2="130" y2="215" stroke="{YELLOW}" stroke-width="2"/>'
    mapping={"NONE":"#1C1E22","FIRST_QUARTILE":"#2E4429","SECOND_QUARTILE":"#4C7A38","THIRD_QUARTILE":SAGE,"FOURTH_QUARTILE":ORANGE}
    if contrib:
        for i,day in enumerate(contrib[-371:]):
            week,weekday=i//7,i%7; x,y=92+week*20,232+weekday*28; color=mapping.get(day.get("contributionLevel"),"#1C1E22")
            out+=f'<rect x="{x}" y="{y}" width="15" height="15" rx="3" fill="{color}"><animate attributeName="y" values="150;{y};{y}" keyTimes="0;.25;1" dur="16s" begin="{(i%53)*.018:.2f}s" repeatCount="indefinite"/></rect>'
    else:
        for week in range(53):
            for day in range(7): out+=f'<rect x="{92+week*20}" y="{232+day*28}" width="15" height="15" rx="3" fill="#1C1E22" stroke="#26292E"/>'
        out+='<text class="m mono" x="640" y="447" text-anchor="middle" font-size="12">Contribution data unavailable locally — GITHUB_TOKEN enables the live calendar</text>'
    return out+svg_close()


def render_activity(data: dict[str, Any]) -> str:
    contrib=data.get("contributions",[])[-60:]; vals=[d.get("contributionCount",0) for d in contrib]
    out=svg_open(1280,420,"Last 60 days contribution activity")+heading("ACTIVITY RIBBON / 60 DAYS","Contribution momentum in relief","Actual public calendar · linear zero-based scale")
    if vals:
        peak=max(vals) or 1; points=[]
        for i,v in enumerate(vals): points.append(f"{70+i*19},{350-v/peak*150:.1f}")
        out+=f'<polyline points="{" ".join(points)}" fill="none" stroke="url(#accent)" stroke-width="12" stroke-linejoin="round"/><text class="t" x="1160" y="195" font-size="25" font-weight="800">Peak {max(vals)}</text><text class="m mono" x="1160" y="223" font-size="11">Avg {sum(vals)/len(vals):.1f} · Total {sum(vals)}</text>'
    else: out+='<text class="m mono" x="640" y="275" text-anchor="middle" font-size="13">60-day activity unavailable until an authenticated refresh</text>'
    return out+svg_close()


def render_trophies(data: dict[str, Any]) -> str:
    stats=data["stats"]; metrics=[("commits","Commits"),("stars","Stars"),("pull_requests","Pull Requests"),("public_repositories","Repos"),("followers","Followers"),("issues","Issues"),("account_created","Years on GitHub")]
    out=svg_open(1280,520,"Decorative GitHub metric trophy cabinet")+heading("METRIC CABINET","Decorative trophies for public GitHub activity","Custom thresholds · not official GitHub achievements")
    for i,(key,label) in enumerate(metrics):
        x=72+i*172; value=compact_metric(stats,key)
        if key=="account_created" and stats.get(key): value=str(max(0,NOW.year-int(stats[key][:4])))
        out+=f'<g class="float" style="animation-delay:-{i*.4}s"><ellipse cx="{x+62}" cy="438" rx="62" ry="15" fill="#090A0B"/><rect x="{x+20}" y="391" width="84" height="45" rx="8" fill="#22252A"/><path d="M{x+25} 235 h74 v52 c0 55-74 55-74 0z" fill="url(#metal)" stroke="#FFECA0"/><path d="M{x+25} 250 C{x-10} 244 {x-2} 318 {x+35} 314 M{x+99} 250 C{x+135} 244 {x+127} 318 {x+89} 314" fill="none" stroke="#C59133" stroke-width="10"/><rect x="{x+55}" y="332" width="15" height="60" fill="#C59133"/><text class="t" x="{x+62}" y="285" text-anchor="middle" font-size="20" font-weight="800">{esc(value)}</text><text class="m mono" x="{x+62}" y="420" text-anchor="middle" font-size="9">{esc(label)}</text></g>'
    return out+svg_close()


def render_achievements(data: dict[str, Any]) -> str:
    achievements=data.get("achievements",[]); out=svg_open(1280,330,"Official GitHub achievements")+heading("OFFICIAL GITHUB ACHIEVEMENTS","Verified badges only","Public achievements page · unavailable states are never replaced with guesses")
    if achievements:
        for i,name in enumerate(achievements):
            x=90+i*180; out+=f'<polygon points="{x+60},170 {x+110},199 {x+110},257 {x+60},286 {x+10},257 {x+10},199" fill="#1C1E22" stroke="{ORANGE}" stroke-width="3"/><text class="t" x="{x+60}" y="235" text-anchor="middle" font-size="13" font-weight="700">{esc(name)}</text>'
    else: out+='<rect x="52" y="172" width="1176" height="105" rx="16" fill="#17191C" stroke="#26292E"/><text class="t" x="640" y="218" text-anchor="middle" font-size="18" font-weight="700">Achievement data unavailable</text><text class="m mono" x="640" y="248" text-anchor="middle" font-size="11">No official badge is shown without verification.</text>'
    return out+svg_close()


def render_awards() -> str:
    cards=[("MOST PRACTICAL AWARD","Chin Hin AI Hackathon 2026",ORANGE),("TOP 5","Jabil IT ECP Bootcamp 2026",PINK),("ACADEMIC EXCELLENCE","CGPA 3.96 · 100% Top Achiever Scholarship",SAGE),("LEADERSHIP & INNOVATION","UTAR Computer Society · Chairman",YELLOW)]
    out=svg_open(1280,560,"Awards hackathons and academic achievements")+heading("AWARDS / ACADEMICS","Proof points beyond the commit graph","Awards, rankings, credentials and participation are labelled distinctly")
    for i,(title,sub,color) in enumerate(cards):
        x=52+i*300; out+=f'<g class="float" style="animation-delay:-{i*.6}s"><rect x="{x}" y="175" width="276" height="205" rx="18" fill="{color}"/><text x="{x+22}" y="225" font-family="Bricolage,Arial" font-size="14" font-weight="800" fill="#151515">{esc(title)}</text>'+lines(sub,x+22,265,21,18,25,"mono")+'</g>'
    strip="Best Pitching · I-HAX 24-Hour Hackathon   |   CodeNection Top 25 (22nd)   |   Hack Attack 11th   |   AWS Academy Cloud Foundations   |   AI Aware + AI Appreciate   |   ASEAN Data Science Explorers 2024   |   AWS Regional LLM League"
    out+=f'<rect x="52" y="416" width="1176" height="92" rx="16" fill="#17191C" stroke="#26292E"/>'+lines(strip,77,451,145,13,22,"m")
    return out+svg_close()


def render_project(project: dict[str, Any]) -> str:
    accent=project["accent"]; out=svg_open(630,560,project["title"]+" project")
    out+=f'<rect x="1" y="1" width="628" height="11" rx="6" fill="{accent}"/><text class="m mono" x="42" y="65" font-size="12" fill="{accent}">{esc(project["category"].upper())}</text><text class="t" x="42" y="120" font-size="36" font-weight="800">{esc(project["title"])}</text><text class="t" x="42" y="166" font-size="21" font-weight="800" fill="{accent}">{esc(project["metric"])}</text>'
    out+=lines(project["description"],42,214,63,16,24,"m")
    y=328
    for detail in project["details"]: out+=f'<circle cx="49" cy="{y-5}" r="4" fill="{accent}"/><text class="t" x="64" y="{y}" font-size="14">{esc(detail)}</text>'; y+=32
    out+=f'<rect x="42" y="438" width="546" height="60" rx="14" fill="#17191C" stroke="#26292E"/>'+lines(project["tags"],62,465,70,12,20,"m")
    label="PUBLIC REPOSITORY" if project["public"] else "PORTFOLIO · SOURCE NOT PUBLICLY VERIFIED"
    out+=f'<text class="m mono" x="42" y="532" font-size="10">{esc(label)}  ↗</text><rect class="shine" x="-220" y="0" width="110" height="560" fill="#fff" opacity=".035" transform="skewX(-15)"/>'
    return out+svg_close()


def render_other_projects() -> str:
    groups=[("AI + LLM ENGINEERING",[("EduBridge Career OS","RAG · Agentic AI · readiness scoring"),("AWS Regional LLM League","LLaMA 3.2 3B · SageMaker · 62% → 84%"),("AI Key Account Manager","6,794 transactions · 48 dealers · 696 engagements"),("Procurement Planning Agent","35 products · 7 warehouses · 10 API operations")]),("DATA + MACHINE LEARNING",[("NYPD Crime Pattern Analysis","9.93M records · 38 hotspot clusters"),("IT Salary Category Prediction","24 strategies · up to 84.53% accuracy")]),("SOFTWARE + CLOUD",[("Giftos E-commerce","Project-reported: 60% faster loads · 40% lower EC2 cost"),("Promotion DBMS","Oracle SQL · PL/SQL · triggers · RBAC"),("Automated Leave System","Apps Script · AppSheet · Calendar API")])]
    out=svg_open(1280,690,"Other engineering projects")+heading("SELECTED ENGINEERING WORK","Breadth without diluting the flagship projects","Verified public links are maintained in config.json and README")
    y=170
    for gi,(group,items) in enumerate(groups):
        out+=f'<text class="t mono" x="52" y="{y}" font-size="13" fill="{[ORANGE,SAGE,YELLOW][gi]}">{group}</text>'; y+=22
        cols=4 if gi==0 else len(items)
        width=(1176-(cols-1)*16)//cols
        for i,(name,detail) in enumerate(items):
            x=52+i*(width+16); out+=f'<rect x="{x}" y="{y}" width="{width}" height="105" rx="14" fill="#17191C" stroke="#26292E"/><text class="t" x="{x+18}" y="{y+34}" font-size="15" font-weight="700">{esc(name)}</text>'+lines(detail,x+18,y+62,max(24,int(width/8)-4),11,18,"m")
        y+=142
    return out+svg_close()


def render_experience() -> str:
    e=CONFIG["experience"]; out=svg_open(1280,560,"Professional experience")+heading("~/career $ experience --list","Professional Experience","Terminal-inspired record · claims limited to documented responsibilities")
    out+=f'<line x1="92" y1="178" x2="92" y2="505" stroke="{ORANGE}" stroke-width="4"/><circle cx="92" cy="212" r="12" fill="{ORANGE}"/><text class="t" x="132" y="211" font-size="30" font-weight="800">{esc(e["company"])}</text><text class="t" x="132" y="250" font-size="20" font-weight="700" fill="{ORANGE}">{esc(e["role"])}</text><text class="m mono" x="132" y="283" font-size="13">{esc(e["period"])} · {esc(e["location"])}</text><text class="m" x="132" y="318" font-size="16">{esc(e["focus"])}</text>'
    y=366
    for b in e["bullets"]: out+=f'<text class="t mono" x="134" y="{y}" font-size="13" fill="{SAGE}">›</text>'+lines(b,155,y,105,14,20,"m"); y+=42
    return out+svg_close()


def render_leadership() -> str:
    out=svg_open(1280,520,"Leadership and community")+heading("BEYOND THE CODE","Leadership · Community · Innovation","Connected milestones across university, industry and international exposure")
    out+=f'<line x1="110" y1="190" x2="110" y2="455" stroke="url(#accent)" stroke-width="5"/>'
    for i,item in enumerate(CONFIG["leadership"]):
        y=205+i*95; color=[ORANGE,SAGE,YELLOW][i]
        out+=f'<circle cx="110" cy="{y}" r="13" fill="{color}"/><text class="t" x="150" y="{y}" font-size="21" font-weight="800">{esc(item["title"])}</text><text class="t" x="510" y="{y}" font-size="15" font-weight="700" fill="{color}">{esc(item["role"])}</text><text class="m mono" x="150" y="{y+29}" font-size="11">{esc(item["period"])} · {esc(item["events"])}</text>'
    return out+svg_close()


def render_contact(key: str, label: str, glyph: str, color: str) -> str:
    out=svg_open(300,120,label+" contact link")
    out+=f'<circle cx="51" cy="60" r="26" fill="#F3EEE6"/><text x="51" y="66" font-family="Arial" font-weight="800" font-size="14" fill="{color}" text-anchor="middle">{glyph}</text><text class="t" x="92" y="56" font-size="19" font-weight="800">{label}</text><text class="m mono" x="92" y="78" font-size="10">OPEN LINK ↗</text><rect class="shine" x="-100" y="1" width="65" height="118" fill="#fff" opacity=".04" transform="skewX(-15)"/>'
    return out+svg_close()


def render_footer() -> str:
    messages=["Thanks for stopping by — let's build something that scales.",CONFIG["profile"]["slogan"],"Learn. Build. Evaluate. Improve. Repeat."]
    out=svg_open(1280,180,"Animated terminal footer")+'<rect x="52" y="38" width="1176" height="5" rx="3" fill="url(#accent)"/><text class="t mono" x="86" y="105" font-size="16" fill="#8FD694">~/skyler $</text>'
    for i,msg in enumerate(messages):
        out+=f'<text class="t mono" x="205" y="105" font-size="17" opacity="{1 if i==0 else 0}">{esc(msg)}<animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;.08;.28;.33;1" begin="{i*5}s" dur="15s" repeatCount="indefinite"/></text>'
    out+=f'<rect class="pulse" x="1135" y="86" width="13" height="24" fill="{ORANGE}"/><text class="m mono" x="640" y="147" text-anchor="middle" font-size="10">Malaysia · Singapore · Available January 2027</text>'
    return out+svg_close()


def validate() -> None:
    import xml.etree.ElementTree as ET
    errors=[]
    for path in sorted(CARDS.glob("*.svg")):
        try: ET.parse(path)
        except ET.ParseError as exc: errors.append(f"{path.name}: {exc}")
        text=path.read_text(encoding="utf-8")
        if "<script" in text.lower(): errors.append(f"{path.name}: JavaScript is not allowed")
    if errors: raise SystemExit("SVG validation failed:\n"+"\n".join(errors))


def main() -> None:
    ASSETS.mkdir(parents=True,exist_ok=True); FONTS.mkdir(parents=True,exist_ok=True); CARDS.mkdir(parents=True,exist_ok=True)
    data=refresh_github(); avatar=refresh_avatar()
    write_card("header.svg",render_header(data,avatar)); write_card("about.svg",render_about(avatar)); write_card("engineering-impact.svg",render_impact()); write_card("tech-stack.svg",render_tech())
    write_card("github-stats.svg",render_stats(data)); write_card("languages.svg",render_languages(data)); write_card("streak.svg",render_streak(data)); write_card("contribution-tetris.svg",render_tetris(data)); write_card("contribution-activity.svg",render_activity(data)); write_card("trophies.svg",render_trophies(data)); write_card("github-achievements.svg",render_achievements(data)); write_card("awards.svg",render_awards())
    for project in CONFIG["projects"]: write_card(f'project-{project["slug"]}.svg',render_project(project))
    write_card("other-projects.svg",render_other_projects()); write_card("experience.svg",render_experience()); write_card("leadership.svg",render_leadership())
    for key,label,glyph,color in [("github","GitHub","GH","#181717"),("linkedin","LinkedIn","in","#0A66C2"),("portfolio","Portfolio","P",ORANGE),("email","Email","@","#D14836")]: write_card(f"contact-{key}.svg",render_contact(key,label,glyph,color))
    write_card("footer.svg",render_footer()); validate()
    total=sum(p.stat().st_size for p in CARDS.glob("*.svg")); print(f"Generated {len(list(CARDS.glob('*.svg')))} valid SVG cards ({total/1024:.1f} KiB), STATIC={int(STATIC)}")


if __name__ == "__main__":
    main()
