#!/usr/bin/env python3
"""Generate animated CSS-@keyframes SVG profile assets for gabedsam01/gabedsam01.

Uses only Python 3 stdlib and GitHub's official GraphQL API. Emits dark and light
variants compatible with GitHub's <img> SVG sanitizer (no <script>, no SMIL
<animate>, no <foreignObject>, no external @import). Respects prefers-reduced-motion.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

DEFAULT_USERNAME = "gabedsam01"
REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, 'SFMono-Regular', 'JetBrains Mono', Menlo, Monaco, Consolas, monospace"

THEMES: dict[str, dict[str, Any]] = {
    "dark": {
        "bg": "#070a0e",
        "card": "#0c1118",
        "surface": "#111923",
        "surface2": "#17222f",
        "border": "#1e2d3b",
        "border_strong": "#2c4154",
        "text": "#eaf1f8",
        "muted": "#9bb0c4",
        "dim": "#667c92",
        "emerald": "#21f08a",
        "emerald_glow": "#00d976",
        "blue": "#3aa0ff",
        "cyan": "#00ADD8",
        "amber": "#ffc857",
        "violet": "#a78bfa",
        "grid_opacity": "0.06",
        "heat": ["#151f2b", "#0e4429", "#006d32", "#16a34a", "#21f08a"],
        "scan_opacity": "0.09",
        "contour_opacity": "0.10",
    },
    "light": {
        "bg": "#f6f9fc",
        "card": "#ffffff",
        "surface": "#f1f5f9",
        "surface2": "#e2e8f0",
        "border": "#d5e0ea",
        "border_strong": "#b8c9d9",
        "text": "#0f172a",
        "muted": "#475569",
        "dim": "#64748b",
        "emerald": "#059669",
        "emerald_glow": "#047857",
        "blue": "#2563eb",
        "cyan": "#0284c7",
        "amber": "#d97706",
        "violet": "#7c3aed",
        "grid_opacity": "0.05",
        "heat": ["#e8eef4", "#a7f3d0", "#34d399", "#10b981", "#047857"],
        "scan_opacity": "0.07",
        "contour_opacity": "0.12",
    },
}

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    repositories(first: 100, ownerAffiliations: OWNER) {
      totalCount
      nodes {
        name
        isFork
        isPrivate
        stargazerCount
        primaryLanguage {
          name
          color
        }
        pushedAt
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
      contributionCalendar {
        totalContributions
        weeks {
          firstDay
          contributionDays {
            date
            contributionCount
          }
        }
      }
      commitContributionsByRepository(maxRepositories: 20) {
        repository {
          nameWithOwner
          isFork
          stargazerCount
          primaryLanguage {
            name
            color
          }
        }
        contributions {
          totalCount
        }
      }
      pullRequestContributionsByRepository(maxRepositories: 20) {
        repository {
          nameWithOwner
          isFork
          stargazerCount
          primaryLanguage {
            name
            color
          }
        }
        contributions {
          totalCount
        }
      }
    }
  }
}
"""

FALLBACK_LANG_COLORS = {
    "TypeScript": "#3aa0ff",
    "Python": "#21f08a",
    "JavaScript": "#ffc857",
    "Go": "#00ADD8",
    "HTML": "#e34c26",
    "CSS": "#a78bfa",
    "Shell": "#89e051",
    "Makefile": "#427819",
    "Dockerfile": "#64748b",
    "Svelte": "#ff5d6c",
    "Outros": "#667c92",
}


def pick_lang_color(name: str, api_color: str | None) -> str:
    if name in ("TypeScript", "Python", "JavaScript", "Go", "CSS", "Outros"):
        return FALLBACK_LANG_COLORS[name]
    return api_color or FALLBACK_LANG_COLORS.get(name, "#667c92")

OBSOLETE_ASSETS = [
    "hero-dark.svg",
    "hero-light.svg",
    "architecture-dark.svg",
    "architecture-light.svg",
    "telemetry-dark.svg",
    "telemetry-light.svg",
]


def fetch_github_data(username: str) -> dict[str, Any]:
    token = os.environ.get("GH_STATS_TOKEN") or os.environ.get("GITHUB_TOKEN")
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")

    if token:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": f"{username}-profile-generator",
                "Accept": "application/vnd.github+json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"GitHub GraphQL network error: {exc.reason}") from exc
    else:
        proc = subprocess.run(
            ["gh", "api", "graphql", "-f", f"login={username}", "-f", f"query={GRAPHQL_QUERY}"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"gh api graphql failed (exit {proc.returncode}): {proc.stderr.strip()[:300]}")
        body = json.loads(proc.stdout)

    if body.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")
    if not body.get("data") or not body["data"].get("user"):
        raise RuntimeError(f"GitHub user '{username}' not found in GraphQL response")
    return body


def compute_metrics(raw: dict[str, Any]) -> dict[str, Any]:
    user = raw["data"]["user"]
    login = user.get("login", DEFAULT_USERNAME)
    contrib = user["contributionsCollection"]
    calendar = contrib["contributionCalendar"]
    repos = (user.get("repositories") or {}).get("nodes") or []

    total_contributions = int(calendar["totalContributions"])
    commits = int(contrib["totalCommitContributions"]) + int(contrib.get("restrictedContributionsCount") or 0)
    prs = int(contrib["totalPullRequestContributions"])
    issues = int(contrib["totalIssueContributions"])
    stars = sum(int(repo.get("stargazerCount") or 0) for repo in repos)

    # Calendar weeks (up to 52 full/trailing weeks for heatmap).
    weeks_raw = calendar.get("weeks") or []
    calendar_weeks = weeks_raw[-52:] if len(weeks_raw) > 52 else weeks_raw
    weekly_totals = [
        sum(int(d.get("contributionCount") or 0) for d in (w.get("contributionDays") or []))
        for w in calendar_weeks
    ]
    peak_week = max(weekly_totals) if weekly_totals else 0
    last_week = weekly_totals[-1] if weekly_totals else 0
    last_week_start = calendar_weeks[-1].get("firstDay", "n/d") if calendar_weeks else "n/d"
    active_days = sum(
        1
        for w in calendar_weeks
        for d in (w.get("contributionDays") or [])
        if int(d.get("contributionCount") or 0) > 0
    )

    # Merge commits and PRs by repository (including forks and upstream repos).
    repo_map: dict[str, dict[str, Any]] = {}

    def ensure_repo(repo_obj: dict[str, Any]) -> dict[str, Any]:
        full = repo_obj["nameWithOwner"]
        if full not in repo_map:
            lang = repo_obj.get("primaryLanguage") or {}
            lang_name = lang.get("name") or "Other"
            repo_map[full] = {
                "full": full,
                "label": full.split("/", 1)[1] if full.startswith(f"{login}/") else full,
                "commits": 0,
                "prs": 0,
                "stars": int(repo_obj.get("stargazerCount") or 0),
                "language": lang_name,
                "color": pick_lang_color(lang_name, lang.get("color")),
            }
        return repo_map[full]

    for entry in contrib.get("commitContributionsByRepository") or []:
        repo_obj = entry.get("repository") or {}
        if not repo_obj.get("nameWithOwner"):
            continue
        rec = ensure_repo(repo_obj)
        rec["commits"] += int((entry.get("contributions") or {}).get("totalCount") or 0)

    for entry in contrib.get("pullRequestContributionsByRepository") or []:
        repo_obj = entry.get("repository") or {}
        if not repo_obj.get("nameWithOwner"):
            continue
        rec = ensure_repo(repo_obj)
        rec["prs"] += int((entry.get("contributions") or {}).get("totalCount") or 0)

    for rec in repo_map.values():
        rec["score"] = rec["commits"] + rec["prs"]

    active_repos = sorted(
        (r for r in repo_map.values() if r["full"].lower() != f"{login}/{login}".lower() and r["score"] > 0),
        key=lambda r: (r["score"], r["prs"], r["commits"]),
        reverse=True,
    )[:5]

    # Targeted metrics for hero/showcase labels.
    repo_by_full = {r["full"].lower(): r for r in repo_map.values()}
    owned_by_name = {r["name"].lower(): r for r in repos}

    sc_rec = repo_by_full.get(f"{login}/squad-chat".lower(), {})
    vde_rec = repo_by_full.get("bascowave/vale-dos-ecos", {})
    mt_stars = int((owned_by_name.get("meet-transcription") or {}).get("stargazerCount") or 0)
    ex_stars = int((owned_by_name.get("excalidash-v2") or {}).get("stargazerCount") or 0)

    # Languages aggregated strictly across non-fork owned repos so giant forks do not skew weights.
    lang_totals: dict[str, dict[str, Any]] = {}
    for repo in repos:
        if repo.get("isFork"):
            continue
        for edge in ((repo.get("languages") or {}).get("edges") or []):
            size = int(edge.get("size") or 0)
            node = edge.get("node") or {}
            name = node.get("name")
            if not name or size <= 0:
                continue
            color = pick_lang_color(name, node.get("color"))
            if name not in lang_totals:
                lang_totals[name] = {"name": name, "size": 0, "color": color}
            lang_totals[name]["size"] += size

    total_bytes = sum(item["size"] for item in lang_totals.values())
    sorted_langs = sorted(lang_totals.values(), key=lambda x: x["size"], reverse=True)
    languages: list[dict[str, Any]] = []
    if total_bytes > 0:
        if len(sorted_langs) > 4:
            for item in sorted_langs[:4]:
                languages.append(
                    {"name": item["name"], "color": item["color"], "pct": (item["size"] / total_bytes) * 100.0}
                )
            other_size = sum(item["size"] for item in sorted_langs[4:])
            if other_size > 0:
                languages.append(
                    {"name": "Outros", "color": "#667c92", "pct": (other_size / total_bytes) * 100.0}
                )
        else:
            for item in sorted_langs:
                languages.append(
                    {"name": item["name"], "color": item["color"], "pct": (item["size"] / total_bytes) * 100.0}
                )

    return {
        "login": login,
        "total_contributions": total_contributions,
        "commits": commits,
        "prs": prs,
        "issues": issues,
        "stars": stars,
        "calendar_weeks": calendar_weeks,
        "peak_week": peak_week,
        "last_week": last_week,
        "last_week_start": last_week_start,
        "active_days": active_days,
        "active_repos": active_repos,
        "languages": languages,
        "sc_prs": int(sc_rec.get("prs") or 0),
        "vde_commits": int(vde_rec.get("commits") or 0),
        "vde_prs": int(vde_rec.get("prs") or 0),
        "vde_total": int(vde_rec.get("score") or 0),
        "mt_stars": mt_stars,
        "ex_stars": ex_stars,
    }


def render_hero_stage(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    gid = f"hs-{theme_name}"
    cx, cy = 672, 165

    sc_label = f"{m['sc_prs']} PRs · voice · mobile · mcp" if m["sc_prs"] else "voice · mobile · mcp · fork"
    vde_label = (
        f"{m['vde_total']} contribs · mmo 2d · webgl · audio"
        if m["vde_total"]
        else "mmo 2d · webgl · audio · go"
    )

    nodes = [
        ("SQUAD CHAT", "Slack · AI + Voice", 494, 38, 130, 42, t["blue"], f"M {cx} {cy} C 652 110, 646 72, 624 59", "3.4s", "0s"),
        ("VALE DOS ECOS", "MMO 2D · WebGL", 716, 38, 136, 42, t["emerald"], f"M {cx} {cy} C 692 110, 698 72, 716 59", "2.9s", "0.6s"),
        ("GABE-WHATS", "Go · 22 Tools", 734, 144, 120, 42, t["cyan"], f"M {cx} {cy} L 734 165", "2.6s", "1.1s"),
        ("EXCALIDASH", "TS · OIDC · MCP", 716, 250, 136, 42, t["amber"], f"M {cx} {cy} C 692 220, 698 258, 716 271", "3.8s", "0.3s"),
        ("MEET + INFRA", "Py · Docker · R2", 494, 250, 130, 42, t["violet"], f"M {cx} {cy} C 652 220, 646 258, 624 271", "3.2s", "1.5s"),
    ]

    wires_svg: list[str] = []
    nodes_svg: list[str] = []
    for title, sub, nx, ny, nw, nh, color, path_d, dur, delay in nodes:
        wires_svg.append(
            f"""
    <path d="{path_d}" fill="none" stroke="{color}" stroke-opacity="0.22" stroke-width="1.5"/>
    <path d="{path_d}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round"
          stroke-dasharray="12 160" class="packet" style="animation-duration:{dur}; animation-delay:{delay};"/>"""
        )
        nodes_svg.append(
            f"""
    <g>
      <rect x="{nx}" y="{ny}" width="{nw}" height="{nh}" rx="8" fill="{t['surface']}" stroke="{color}" stroke-opacity="0.52" stroke-width="1.1"/>
      <circle cx="{nx + 12}" cy="{ny + 14.5}" r="2.8" fill="{color}" class="node-dot" style="animation-delay:{delay};"/>
      <text x="{nx + 21}" y="{ny + 18}" class="mono" font-size="9.6" font-weight="700" fill="{t['text']}" letter-spacing="0.3">{escape(title)}</text>
      <text x="{nx + 12}" y="{ny + 33}" class="sans" font-size="9.8" fill="{t['muted']}">{escape(sub)}</text>
    </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="330" viewBox="0 0 880 330" role="img" aria-label="Gabriel Sampaio — Topologia viva de sistemas, Squad Chat, Vale dos Ecos e MCP">
  <title>Gabriel Sampaio — Topologia viva de sistemas</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="329" rx="14"/>
    </clipPath>
    <linearGradient id="{gid}-topbar" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['emerald']}"/>
      <stop offset="50%" stop-color="{t['blue']}"/>
      <stop offset="100%" stop-color="{t['violet']}"/>
    </linearGradient>
    <linearGradient id="{gid}-scan" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{t['emerald']}" stop-opacity="{t['scan_opacity']}"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="{gid}-hubglow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="{0.26 if theme_name == 'dark' else 0.16}"/>
      <stop offset="55%" stop-color="{t['blue']}" stop-opacity="{0.10 if theme_name == 'dark' else 0.06}"/>
      <stop offset="100%" stop-color="{t['card']}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="{gid}-grid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="{t['text']}" stroke-width="0.55" stroke-opacity="{t['grid_opacity']}"/>
    </pattern>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes hs-scan-{theme_name} {{
        0% {{ transform: translateX(-180px); }}
        100% {{ transform: translateX(920px); }}
      }}
      @keyframes hs-spin-cw-{theme_name} {{
        from {{ transform: rotate(0deg); }}
        to {{ transform: rotate(360deg); }}
      }}
      @keyframes hs-spin-ccw-{theme_name} {{
        from {{ transform: rotate(360deg); }}
        to {{ transform: rotate(0deg); }}
      }}
      @keyframes hs-packet-{theme_name} {{
        from {{ stroke-dashoffset: 172; }}
        to {{ stroke-dashoffset: 0; }}
      }}
      @keyframes hs-hub-{theme_name} {{
        0%, 100% {{ transform: scale(0.95); opacity: 0.72; }}
        50% {{ transform: scale(1.08); opacity: 1; }}
      }}
      @keyframes hs-ping-{theme_name} {{
        0% {{ transform: scale(0.8); opacity: 0.85; }}
        75%, 100% {{ transform: scale(2.6); opacity: 0; }}
      }}
      @keyframes hs-dot-{theme_name} {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      @keyframes hs-contour-{theme_name} {{
        0%, 100% {{ opacity: {t['contour_opacity']}; }}
        50% {{ opacity: {float(t['contour_opacity']) * 1.9:.2f}; }}
      }}
      @keyframes hs-blink-{theme_name} {{
        0%, 49% {{ opacity: 1; }}
        50%, 100% {{ opacity: 0; }}
      }}
      @keyframes hs-role1-{theme_name} {{
        0%, 29% {{ opacity: 1; transform: translateY(0px); }}
        33%, 96% {{ opacity: 0; transform: translateY(4px); }}
        100% {{ opacity: 1; transform: translateY(0px); }}
      }}
      @keyframes hs-role2-{theme_name} {{
        0%, 30% {{ opacity: 0; transform: translateY(4px); }}
        34%, 62% {{ opacity: 1; transform: translateY(0px); }}
        66%, 100% {{ opacity: 0; transform: translateY(-4px); }}
      }}
      @keyframes hs-role3-{theme_name} {{
        0%, 63% {{ opacity: 0; transform: translateY(4px); }}
        67%, 95% {{ opacity: 1; transform: translateY(0px); }}
        99%, 100% {{ opacity: 0; transform: translateY(-4px); }}
      }}
      @keyframes hs-bar-{theme_name} {{
        0%, 100% {{ transform: translateX(0px); opacity: 0.9; }}
        50% {{ transform: translateX(130px); opacity: 0.45; }}
      }}
      .scanline {{ animation: hs-scan-{theme_name} 9s linear infinite; }}
      .ring-cw {{ animation: hs-spin-cw-{theme_name} 24s linear infinite; }}
      .ring-ccw {{ animation: hs-spin-ccw-{theme_name} 14s linear infinite; }}
      .packet {{ animation: hs-packet-{theme_name} 3s linear infinite; }}
      .hub-halo {{ animation: hs-hub-{theme_name} 3.6s ease-in-out infinite; }}
      .ping-ring {{ animation: hs-ping-{theme_name} 2.2s ease-out infinite; }}
      .node-dot {{ animation: hs-dot-{theme_name} 2.4s ease-in-out infinite; }}
      .contour {{ animation: hs-contour-{theme_name} 6s ease-in-out infinite; }}
      .cursor {{ animation: hs-blink-{theme_name} 1.05s steps(1) infinite; }}
      .role1 {{ animation: hs-role1-{theme_name} 9s ease-in-out infinite; }}
      .role2 {{ animation: hs-role2-{theme_name} 9s ease-in-out infinite; }}
      .role3 {{ animation: hs-role3-{theme_name} 9s ease-in-out infinite; }}
      .bar-glint {{ animation: hs-bar-{theme_name} 4.5s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        .scanline, .ring-cw, .ring-ccw, .packet, .hub-halo, .ping-ring,
        .node-dot, .contour, .cursor, .role1, .role2, .role3, .bar-glint {{
          animation: none !important;
        }}
        .role2, .role3 {{ opacity: 0 !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="329" rx="14" fill="{t['card']}"/>
    <rect x="0" y="0" width="880" height="330" fill="url(#{gid}-grid)"/>

    <!-- Topographic contour lines (nod to Vale dos Ecos) -->
    <g class="contour" fill="none" stroke-width="1">
      <path d="M 460 330 C 510 215, 625 225, 680 155 C 735 85, 815 95, 880 30" stroke="{t['emerald']}"/>
      <path d="M 420 330 C 485 180, 610 198, 668 122 C 722 50, 800 58, 880 -10" stroke="{t['blue']}"/>
      <path d="M 520 330 C 575 245, 660 258, 725 190 C 780 132, 835 135, 880 96" stroke="{t['emerald']}"/>
    </g>

    <!-- Soft moving scanline -->
    <rect class="scanline" x="0" y="0" width="160" height="330" fill="url(#{gid}-scan)"/>
    <rect x="0" y="0" width="880" height="3" fill="url(#{gid}-topbar)"/>

    <!-- Left system tag with expanding radar ping -->
    <g transform="translate(41, 31)">
      <circle class="ping-ring" cx="0" cy="0" r="4.5" fill="none" stroke="{t['emerald']}" stroke-width="1.4"/>
      <circle cx="0" cy="0" r="3.4" fill="{t['emerald']}"/>
    </g>
    <text x="54" y="34.5" class="mono" font-size="10.2" font-weight="600" fill="{t['dim']}" letter-spacing="1">SYS://GABEDSAM01 · ITQ-SP · ONLINE</text>

    <!-- Display title -->
    <text x="34" y="88" class="sans" font-size="38" font-weight="800" fill="{t['text']}" letter-spacing="-0.8">Gabriel Sampaio</text>
    <rect x="34" y="98" width="210" height="2.5" rx="1.2" fill="{t['border']}"/>
    <rect class="bar-glint" x="34" y="98" width="80" height="2.5" rx="1.2" fill="{t['emerald']}"/>

    <!-- Rotating 3-state subtitle (State 1 visible at t=0) -->
    <g class="sans" font-size="13.5" font-weight="600">
      <text x="34" y="125" class="role1" fill="{t['emerald']}">Backend · Agentes de IA · MCP · Infra Linux</text>
      <text x="34" y="125" class="role2" opacity="0" fill="{t['blue']}">Squad Chat · Vale dos Ecos · WhatsApp MCP</text>
      <text x="34" y="125" class="role3" opacity="0" fill="{t['amber']}">Python · TypeScript · Go · Sistemas em Produção</text>
    </g>

    <!-- Live console (no macOS circles) -->
    <rect x="34" y="146" width="432" height="138" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <rect x="34" y="146" width="3.5" height="138" rx="1.5" fill="{t['emerald']}"/>
    <line x1="37" y1="171" x2="466" y2="171" stroke="{t['border']}" stroke-width="1"/>
    <text x="48" y="162.5" class="mono" font-size="10" fill="{t['dim']}">$ stream --active-worlds</text>
    <circle cx="426" cy="159" r="2.7" fill="{t['emerald']}" class="node-dot"/>
    <text x="433" y="162.5" class="mono" font-size="9.5" font-weight="700" fill="{t['emerald']}">LIVE</text>

    <circle cx="51" cy="188.5" r="2.8" fill="{t['blue']}" class="node-dot"/>
    <text x="61" y="192" class="mono" font-size="10.8" font-weight="600" fill="{t['text']}">squad-chat</text>
    <text x="164" y="192" class="mono" font-size="10.4" fill="{t['muted']}">{escape(sc_label)}</text>

    <circle cx="51" cy="208.5" r="2.8" fill="{t['emerald']}" class="node-dot" style="animation-delay:0.5s;"/>
    <text x="61" y="212" class="mono" font-size="10.8" font-weight="600" fill="{t['text']}">vale-dos-ecos</text>
    <text x="164" y="212" class="mono" font-size="10.4" fill="{t['muted']}">{escape(vde_label)}</text>

    <circle cx="51" cy="228.5" r="2.8" fill="{t['cyan']}" class="node-dot" style="animation-delay:1s;"/>
    <text x="61" y="232" class="mono" font-size="10.8" font-weight="600" fill="{t['text']}">gabe-whats</text>
    <text x="164" y="232" class="mono" font-size="10.4" fill="{t['muted']}">go · openapi 3.1 · 22 mcp tools</text>

    <circle cx="51" cy="248.5" r="2.8" fill="{t['amber']}" class="node-dot" style="animation-delay:1.5s;"/>
    <text x="61" y="252" class="mono" font-size="10.8" font-weight="600" fill="{t['text']}">prod.ops</text>
    <text x="164" y="252" class="mono" font-size="10.4" fill="{t['muted']}">20.7k n8n · ci &lt;5m · 2.5M reqs</text>

    <text x="48" y="273" class="mono" font-size="10.6" font-weight="600" fill="{t['emerald']}">&gt; prova_antes_da_promessa</text>
    <rect class="cursor" x="216" y="263.5" width="7" height="12" rx="1" fill="{t['emerald']}"/>

    <!-- Footer left -->
    <text x="34" y="307" class="mono" font-size="10.2" fill="{t['dim']}">sampaiodev.com.br · ADS (cursando) · Inglês avançado</text>

    <!-- Connector line from live console into MCP orbital core -->
    <path d="M 466 215 C 510 215, 560 165, {cx} {cy}" fill="none" stroke="{t['emerald']}" stroke-opacity="0.18" stroke-width="1.3" stroke-dasharray="4 4"/>
    <path d="M 466 215 C 510 215, 560 165, {cx} {cy}" fill="none" stroke="{t['emerald']}" stroke-width="1.8" stroke-linecap="round"
          stroke-dasharray="10 230" class="packet" style="animation-duration:4.1s;"/>

    <!-- Orbital circuit wires -->
    {"".join(wires_svg)}

    <!-- Center MCP CORE hub (centered at 0,0 via translate for rock-solid rotation) -->
    <g transform="translate({cx}, {cy})">
      <circle class="hub-halo" cx="0" cy="0" r="54" fill="url(#{gid}-hubglow)"/>
      <circle class="ring-cw" cx="0" cy="0" r="41" fill="none" stroke="{t['emerald']}" stroke-opacity="0.6" stroke-width="1.4" stroke-dasharray="9 6"/>
      <circle class="ring-ccw" cx="0" cy="0" r="32" fill="none" stroke="{t['blue']}" stroke-opacity="0.65" stroke-width="1.3" stroke-dasharray="4 5"/>
      <circle cx="0" cy="0" r="25" fill="{t['card']}" stroke="{t['border_strong']}" stroke-width="1.3"/>
      <text x="0" y="-2" text-anchor="middle" class="mono" font-size="11" font-weight="800" fill="{t['text']}">MCP</text>
      <text x="0" y="10" text-anchor="middle" class="mono" font-size="7.8" font-weight="600" fill="{t['emerald']}" letter-spacing="0.8">CORE</text>
    </g>

    <!-- Satellite ecosystem nodes -->
    {"".join(nodes_svg)}
  </g>

  <rect x="0.5" y="0.5" width="879" height="329" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def render_link_portfolio(theme_name: str, t: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="218" height="38" viewBox="0 0 218 38" role="img" aria-label="Portfólio sampaiodev.com.br">
  <title>Portfólio sampaiodev.com.br</title>
  <defs>
    <style>
      @keyframes lp-pulse-{theme_name} {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.45; }}
      }}
      .lp-dot {{ animation: lp-pulse-{theme_name} 2.4s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{ .lp-dot {{ animation: none; }} }}
    </style>
  </defs>
  <rect x="0.5" y="0.5" width="217" height="37" rx="9" fill="{t['surface']}" stroke="{t['emerald']}" stroke-opacity="0.6" stroke-width="1.1"/>
  <g transform="translate(15, 11)" fill="none" stroke="{t['emerald']}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" class="lp-dot">
    <circle cx="8" cy="8" r="6.5"/>
    <path d="M1.8 8h12.4M8 1.5c1.8 1.9 2.7 4.1 2.7 6.5S9.8 12.6 8 14.5C6.2 12.6 5.3 10.4 5.3 8S6.2 3.4 8 1.5z"/>
  </g>
  <text x="40" y="23" font-family="{FONT_MONO}" font-size="12" font-weight="600" fill="{t['text']}">sampaiodev.com.br</text>
  <text x="202" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="{t['emerald']}">↗</text>
</svg>
"""


def render_link_linkedin(theme_name: str, t: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="144" height="38" viewBox="0 0 144 38" role="img" aria-label="LinkedIn Gabriel Sampaio">
  <title>LinkedIn Gabriel Sampaio</title>
  <rect x="0.5" y="0.5" width="143" height="37" rx="9" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="1.1"/>
  <rect x="14" y="10" width="18" height="18" rx="4" fill="{t['blue']}"/>
  <text x="23" y="23" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="800" fill="#ffffff">in</text>
  <text x="42" y="23" font-family="{FONT_SANS}" font-size="12.5" font-weight="600" fill="{t['text']}">LinkedIn</text>
  <text x="129" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['dim']}">↗</text>
</svg>
"""


def render_link_instagram(theme_name: str, t: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="178" height="38" viewBox="0 0 178 38" role="img" aria-label="Instagram @sampaiodev_">
  <title>Instagram @sampaiodev_</title>
  <rect x="0.5" y="0.5" width="177" height="37" rx="9" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="1.1"/>
  <g transform="translate(15, 11)" fill="none" stroke="{t['muted']}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="1" y="1" width="14" height="14" rx="4"/>
    <circle cx="8" cy="8" r="3.2"/>
    <circle cx="11.8" cy="4.2" r="0.7" fill="{t['muted']}" stroke="none"/>
  </g>
  <text x="40" y="23" font-family="{FONT_MONO}" font-size="12" font-weight="500" fill="{t['text']}">@sampaiodev_</text>
  <text x="163" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['dim']}">↗</text>
</svg>
"""


def render_showcase_grid(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    gid = f"sg-{theme_name}"
    sc_badge = f"FORK ATIVO · {m['sc_prs']} PRs" if m["sc_prs"] else "FORK ATIVO"
    vde_badge = (
        f"CONTRIBUIDOR · {m['vde_commits']}c / {m['vde_prs']} PRs"
        if m["vde_total"]
        else "CONTRIBUIDOR"
    )
    pair_stars = m["mt_stars"] + m["ex_stars"]
    pair_badge = f"AUTOR · {pair_stars}★" if pair_stars else "AUTOR · OPEN-SOURCE"

    # Tile grid for Vale dos Ecos mini-map (5x3)
    tiles: list[str] = []
    for row in range(3):
        for col in range(5):
            tx = col * 12
            ty = row * 9
            fill_c = t["emerald"] if (row + col) % 3 == 0 else t["surface2"]
            op = "0.28" if (row + col) % 3 == 0 else "0.95"
            tiles.append(f'<rect x="{tx}" y="{ty}" width="10" height="7" rx="1.5" fill="{fill_c}" fill-opacity="{op}"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="318" viewBox="0 0 880 318" role="img" aria-label="Sistemas ativos: Squad Chat, Vale dos Ecos, gabe-whats, meet-transcription e excalidash-v2">
  <title>Sistemas ativos em destaque</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="317" rx="14"/>
    </clipPath>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes eq-a-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.35); }} 50% {{ transform: scaleY(1); }} }}
      @keyframes eq-b-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.95); }} 45% {{ transform: scaleY(0.3); }} }}
      @keyframes eq-c-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.5); }} 55% {{ transform: scaleY(0.98); }} }}
      @keyframes sprite-human-{theme_name} {{
        0%, 100% {{ transform: translate(5px, 4px); }}
        25% {{ transform: translate(29px, 4px); }}
        50% {{ transform: translate(29px, 13px); }}
        75% {{ transform: translate(17px, 22px); }}
      }}
      @keyframes sprite-agent-{theme_name} {{
        0%, 100% {{ transform: translate(53px, 22px); }}
        33% {{ transform: translate(41px, 13px); }}
        66% {{ transform: translate(41px, 4px); }}
      }}
      @keyframes gw-pulse-{theme_name} {{
        from {{ stroke-dashoffset: 64; }}
        to {{ stroke-dashoffset: 0; }}
      }}
      @keyframes wave-draw-{theme_name} {{
        from {{ stroke-dashoffset: 92; }}
        to {{ stroke-dashoffset: 0; }}
      }}
      @keyframes sg-blink-{theme_name} {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .eq1 {{ animation: eq-a-{theme_name} 1.1s ease-in-out infinite; }}
      .eq2 {{ animation: eq-b-{theme_name} 0.9s ease-in-out infinite; }}
      .eq3 {{ animation: eq-c-{theme_name} 1.25s ease-in-out infinite; }}
      .eq4 {{ animation: eq-a-{theme_name} 0.95s ease-in-out 0.3s infinite; }}
      .eq5 {{ animation: eq-b-{theme_name} 1.15s ease-in-out 0.2s infinite; }}
      .sp-h {{ animation: sprite-human-{theme_name} 6.4s ease-in-out infinite; }}
      .sp-a {{ animation: sprite-agent-{theme_name} 5.6s ease-in-out infinite; }}
      .gw-wire {{ animation: gw-pulse-{theme_name} 1.8s linear infinite; }}
      .wave-line {{ animation: wave-draw-{theme_name} 2.6s linear infinite; }}
      .sg-dot {{ animation: sg-blink-{theme_name} 2.2s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        .eq1, .eq2, .eq3, .eq4, .eq5, .sp-h, .sp-a, .gw-wire, .wave-line, .sg-dot {{
          animation: none !important;
        }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="317" rx="14" fill="{t['card']}"/>
    <text x="24" y="27" class="mono" font-size="10.2" font-weight="600" fill="{t['dim']}" letter-spacing="0.9">SISTEMAS ATIVOS · PROJETOS &amp; CONTRIBUIÇÕES EM DESTAQUE</text>
    <text x="856" y="27" text-anchor="end" class="mono" font-size="10" fill="{t['emerald']}">open-source · mcp · produção</text>

    <!-- Card 1: squad-chat -->
    <g>
      <rect x="20" y="42" width="412" height="124" rx="11" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="21" y="43" width="410" height="3" rx="1.5" fill="{t['blue']}"/>
      <text x="38" y="67" class="mono" font-size="9.5" font-weight="700" fill="{t['blue']}" letter-spacing="0.4">{escape(sc_badge)}</text>
      <text x="38" y="90" class="sans" font-size="17" font-weight="700" fill="{t['text']}">squad-chat</text>
      <text x="136" y="89" class="mono" font-size="9.8" fill="{t['dim']}">TypeScript · Android · MCP</text>
      <text x="38" y="116" class="sans" font-size="11.6" fill="{t['muted']}">Slack self-hosted onde times e agentes de IA colaboram juntos.</text>
      <text x="38" y="135" class="sans" font-size="11.6" fill="{t['muted']}">Voice com IA própria, app mobile, ACP/MCP e +2 PRs no upstream.</text>
      <text x="38" y="154" class="mono" font-size="9.5" fill="{t['dim']}">fork de agentes-chat/agentes-chat (2.5k★)</text>

      <!-- Mini voice equalizer (origin at y=0 via translate) -->
      <g transform="translate(362, 84)">
        <rect x="0" y="-24" width="5" height="24" rx="2" fill="{t['blue']}" class="eq1"/>
        <rect x="9" y="-24" width="5" height="24" rx="2" fill="{t['emerald']}" class="eq2"/>
        <rect x="18" y="-24" width="5" height="24" rx="2" fill="{t['blue']}" class="eq3"/>
        <rect x="27" y="-24" width="5" height="24" rx="2" fill="{t['emerald']}" class="eq4"/>
        <rect x="36" y="-24" width="5" height="24" rx="2" fill="{t['blue']}" class="eq5"/>
      </g>
    </g>

    <!-- Card 2: vale-dos-ecos -->
    <g>
      <rect x="448" y="42" width="412" height="124" rx="11" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="449" y="43" width="410" height="3" rx="1.5" fill="{t['emerald']}"/>
      <text x="466" y="67" class="mono" font-size="9.5" font-weight="700" fill="{t['emerald']}" letter-spacing="0.4">{escape(vde_badge)}</text>
      <text x="466" y="90" class="sans" font-size="17" font-weight="700" fill="{t['text']}">vale-dos-ecos</text>
      <text x="588" y="89" class="mono" font-size="9.8" fill="{t['dim']}">Go · WebGL · Web Audio</text>
      <text x="466" y="116" class="sans" font-size="11.6" fill="{t['muted']}">MMO-RPG 2D onde humanos e agentes MCP jogam no mesmo mundo.</text>
      <text x="466" y="135" class="sans" font-size="11.6" fill="{t['muted']}">Render GPU/WebGL, áudio procedural + 32 SFX e minimapa 1:1.</text>
      <text x="466" y="154" class="mono" font-size="9.5" fill="{t['dim']}">bascowave/vale-dos-ecos · CI/CD Dokploy + backup R2</text>

      <!-- Mini 2D tile map with patrolling human & AI agent sprites -->
      <g transform="translate(780, 62)">
        {"".join(tiles)}
        <circle cx="0" cy="0" r="3.4" fill="{t['blue']}" stroke="{t['card']}" stroke-width="1" class="sp-h"/>
        <circle cx="0" cy="0" r="3.4" fill="{t['emerald']}" stroke="{t['card']}" stroke-width="1" class="sp-a"/>
      </g>
    </g>

    <!-- Card 3: gabe-whats -->
    <g>
      <rect x="20" y="180" width="412" height="124" rx="11" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="21" y="181" width="410" height="3" rx="1.5" fill="{t['cyan']}"/>
      <text x="38" y="205" class="mono" font-size="9.5" font-weight="700" fill="{t['cyan']}" letter-spacing="0.4">AUTOR · OPENAPI 3.1</text>
      <text x="38" y="228" class="sans" font-size="17" font-weight="700" fill="{t['text']}">gabe-whats</text>
      <text x="140" y="227" class="mono" font-size="9.8" fill="{t['dim']}">Go · Huma v2 · 22 Tools</text>
      <text x="38" y="254" class="sans" font-size="11.6" fill="{t['muted']}">Gateway pessoal WhatsApp (whatsmeow), SSE e webhooks HMAC.</text>
      <text x="38" y="273" class="sans" font-size="11.6" fill="{t['muted']}">Servidor MCP stateless (stdio / Streamable HTTP) em Docker.</text>
      <text x="38" y="292" class="mono" font-size="9.5" fill="{t['dim']}">gabedsam01/gabe-whats · 3 resources · pronto p/ Dokploy</text>

      <!-- Mini API -> MCP animated wire -->
      <g transform="translate(324, 198)">
        <rect x="0" y="0" width="32" height="20" rx="4" fill="{t['card']}" stroke="{t['cyan']}" stroke-opacity="0.7" stroke-width="1"/>
        <text x="16" y="13.5" text-anchor="middle" class="mono" font-size="8.2" font-weight="700" fill="{t['cyan']}">API</text>
        <line x1="32" y1="10" x2="58" y2="10" stroke="{t['cyan']}" stroke-opacity="0.28" stroke-width="1.5"/>
        <line x1="32" y1="10" x2="58" y2="10" stroke="{t['cyan']}" stroke-width="2" stroke-dasharray="10 54" class="gw-wire"/>
        <rect x="58" y="0" width="32" height="20" rx="4" fill="{t['card']}" stroke="{t['emerald']}" stroke-opacity="0.7" stroke-width="1"/>
        <text x="74" y="13.5" text-anchor="middle" class="mono" font-size="8.2" font-weight="700" fill="{t['emerald']}">MCP</text>
      </g>
    </g>

    <!-- Card 4: meet-transcription & excalidash-v2 -->
    <g>
      <rect x="448" y="180" width="412" height="124" rx="11" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="449" y="181" width="410" height="3" rx="1.5" fill="{t['violet']}"/>
      <text x="466" y="205" class="mono" font-size="9.5" font-weight="700" fill="{t['violet']}" letter-spacing="0.4">{escape(pair_badge)}</text>
      <text x="466" y="228" class="sans" font-size="16.2" font-weight="700" fill="{t['text']}">meet · excalidash-v2</text>
      <text x="634" y="227" class="mono" font-size="9.8" fill="{t['dim']}">Python · TS · Docker</text>
      <text x="466" y="254" class="sans" font-size="11.6" fill="{t['muted']}">Transcrição multiusuário Google Meet (Redis, Whisper CPU-only).</text>
      <text x="466" y="273" class="sans" font-size="11.6" fill="{t['muted']}">Dashboard Excalidraw self-hosted: PostgreSQL, OIDC, API keys e MCP.</text>
      <text x="466" y="292" class="mono" font-size="9.5" fill="{t['dim']}">meet-transcription ({m['mt_stars']}★) · excalidash-v2 ({m['ex_stars']}★)</text>

      <!-- Mini audio wave + connected canvas nodes -->
      <g transform="translate(756, 198)">
        <path d="M 0 11 Q 8 2, 16 11 T 32 11 T 48 11" fill="none" stroke="{t['violet']}" stroke-opacity="0.28" stroke-width="1.6"/>
        <path d="M 0 11 Q 8 2, 16 11 T 32 11 T 48 11" fill="none" stroke="{t['violet']}" stroke-width="2" stroke-linecap="round"
              stroke-dasharray="28 64" class="wave-line"/>
        <line x1="56" y1="6" x2="78" y2="16" stroke="{t['amber']}" stroke-opacity="0.5" stroke-width="1.2"/>
        <circle cx="56" cy="6" r="3.6" fill="{t['amber']}" class="sg-dot"/>
        <circle cx="78" cy="16" r="3.6" fill="{t['emerald']}" class="sg-dot" style="animation-delay:0.8s;"/>
      </g>
    </g>
  </g>

  <rect x="0.5" y="0.5" width="879" height="317" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def render_live_pipeline(theme_name: str, t: dict[str, Any]) -> str:
    gid = f"lp-{theme_name}"
    top_nodes = [
        ("01 · INPUT & EVENTOS", "WhatsApp · Slack · Drive · 2D", t["blue"], "0s"),
        ("02 · API & SEGURANÇA", "Go · FastAPI · OIDC · HMAC", t["cyan"], "0.7s"),
        ("03 · AGENTES & MCP", "LLM · RAG · 22+ Tools · n8n", t["emerald"], "1.4s"),
        ("04 · SAÍDA REAL", "Voz · WebGL · TXT · Webhooks", t["amber"], "2.1s"),
    ]
    infra_nodes = [
        ("Redis Queues", "filas · retries · locks", t["emerald"]),
        ("PostgreSQL + pgvector", "persistência · RAG · cache", t["blue"]),
        ("Docker · Dokploy · CI", "GitLab/GH · 35m → <5m", t["violet"]),
        ("Cloudflare R2", "backup · ~1s → 5–20ms", t["cyan"]),
    ]

    x_starts = [29, 241, 453, 665]
    bw = 186

    top_svg: list[str] = []
    vert_svg: list[str] = []
    infra_svg: list[str] = []
    horiz_svg: list[str] = []

    for i, ((title, sub, color, delay), x) in enumerate(zip(top_nodes, x_starts)):
        top_svg.append(
            f"""
    <g>
      <rect x="{x}" y="52" width="{bw}" height="70" rx="9" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="{x + 1}" y="53" width="{bw - 2}" height="3" rx="1.5" fill="{color}"/>
      <circle cx="{x + bw - 14}" cy="71" r="3" fill="{color}" class="led" style="animation-delay:{delay};"/>
      <text x="{x + 13}" y="74" class="mono" font-size="9.6" font-weight="700" fill="{t['text']}" letter-spacing="0.3">{escape(title)}</text>
      <line x1="{x + 13}" y1="84" x2="{x + bw - 13}" y2="84" stroke="{t['border']}" stroke-width="1"/>
      <text x="{x + 13}" y="106" class="sans" font-size="10.8" fill="{t['muted']}">{escape(sub)}</text>
    </g>"""
        )

        cx = x + bw / 2
        vert_svg.append(
            f"""
    <line x1="{cx:.0f}" y1="122" x2="{cx:.0f}" y2="158" stroke="{color}" stroke-opacity="0.25" stroke-width="1.4"/>
    <line x1="{cx:.0f}" y1="122" x2="{cx:.0f}" y2="158" stroke="{color}" stroke-width="2" stroke-dasharray="8 28"
          class="flow-down" style="animation-delay:{delay};"/>"""
        )

        if i < len(x_starts) - 1:
            x1 = x + bw + 2
            x2 = x_starts[i + 1] - 2
            horiz_svg.append(
                f"""
    <line x1="{x1}" y1="87" x2="{x2}" y2="87" stroke="{t['border_strong']}" stroke-width="1.5"/>
    <line x1="{x1}" y1="87" x2="{x2}" y2="87" stroke="{t['emerald']}" stroke-width="2.2" stroke-dasharray="10 34"
          class="flow-right" style="animation-delay:{delay};"/>
    <polygon points="{x2},{87} {x2 - 5},{83} {x2 - 5},{91}" fill="{t['emerald']}"/>"""
            )

    for i, ((title, sub, color), x) in enumerate(zip(infra_nodes, x_starts)):
        infra_svg.append(
            f"""
    <g>
      <rect x="{x}" y="158" width="{bw}" height="54" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <circle cx="{x + 14}" cy="179" r="2.8" fill="{color}"/>
      <text x="{x + 23}" y="182" class="mono" font-size="10.2" font-weight="600" fill="{t['text']}">{escape(title)}</text>
      <text x="{x + 14}" y="200" class="mono" font-size="9.6" fill="{t['dim']}">{escape(sub)}</text>
    </g>"""
        )
        if i < len(x_starts) - 1:
            x1 = x + bw + 2
            x2 = x_starts[i + 1] - 2
            infra_svg.append(
                f"""
    <line x1="{x1}" y1="185" x2="{x2}" y2="185" stroke="{t['border']}" stroke-width="1.4"/>
    <line x1="{x1}" y1="185" x2="{x2}" y2="185" stroke="{t['blue']}" stroke-width="1.8" stroke-dasharray="8 32"
          class="flow-left"/>"""
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="240" viewBox="0 0 880 240" role="img" aria-label="Arquitetura em movimento — fluxo animado de agentes e infraestrutura">
  <title>Arquitetura em movimento</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="239" rx="14"/>
    </clipPath>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes pipe-right-{theme_name} {{
        from {{ stroke-dashoffset: 44; }}
        to {{ stroke-dashoffset: 0; }}
      }}
      @keyframes pipe-left-{theme_name} {{
        from {{ stroke-dashoffset: 0; }}
        to {{ stroke-dashoffset: 40; }}
      }}
      @keyframes pipe-down-{theme_name} {{
        from {{ stroke-dashoffset: 36; }}
        to {{ stroke-dashoffset: 0; }}
      }}
      @keyframes pipe-led-{theme_name} {{
        0%, 100% {{ opacity: 0.28; }}
        25% {{ opacity: 1; }}
        50% {{ opacity: 0.45; }}
      }}
      .flow-right {{ animation: pipe-right-{theme_name} 1.3s linear infinite; }}
      .flow-left {{ animation: pipe-left-{theme_name} 1.8s linear infinite; }}
      .flow-down {{ animation: pipe-down-{theme_name} 1.5s linear infinite; }}
      .led {{ animation: pipe-led-{theme_name} 2.8s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        .flow-right, .flow-left, .flow-down, .led {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="239" rx="14" fill="{t['card']}"/>
    <text x="29" y="31" class="mono" font-size="10.2" font-weight="600" fill="{t['dim']}" letter-spacing="0.9">ARQUITETURA EM MOVIMENTO · FLUXO DE AGENTES &amp; INFRAESTRUTURA</text>
    <circle cx="776" cy="27.5" r="2.8" fill="{t['emerald']}" class="led"/>
    <text x="784" y="31" class="mono" font-size="10" fill="{t['emerald']}">sinais ao vivo</text>

    {"".join(horiz_svg)}
    {"".join(vert_svg)}
    {"".join(top_svg)}
    {"".join(infra_svg)}
  </g>

  <rect x="0.5" y="0.5" width="879" height="239" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def heat_level(count: int) -> int:
    if count <= 0:
        return 0
    if count <= 2:
        return 1
    if count <= 5:
        return 2
    if count <= 9:
        return 3
    return 4


def render_telemetry_radar(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    gid = f"tr-{theme_name}"

    kpis = [
        ("Contribuições", str(m["total_contributions"]), t["emerald"]),
        ("Commits", str(m["commits"]), t["text"]),
        ("Pull Requests", str(m["prs"]), t["blue"]),
        ("Stars", str(m["stars"]), t["amber"]),
        ("Issues", str(m["issues"]), t["text"]),
    ]
    kpi_svg: list[str] = []
    kw = 156
    kgap = 12
    for idx, (label, val, color) in enumerate(kpis):
        x = 26 + idx * (kw + kgap)
        kpi_svg.append(
            f"""
    <rect x="{x}" y="46" width="{kw}" height="52" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="{x + 14}" y="77" class="sans" font-size="22" font-weight="700" fill="{color}">{escape(val)}</text>
    <text x="{x + kw - 12}" y="75" text-anchor="end" class="mono" font-size="9.5" fill="{t['dim']}">{escape(label)}</text>"""
        )

    # 52-week contribution heatmap
    weeks = m["calendar_weeks"]
    hx0 = 40.0
    hy0 = 138.0
    cell = 8.8
    cgap = 2.2
    grid_w = len(weeks) * cell + max(len(weeks) - 1, 0) * cgap
    grid_h = 7 * cell + 6 * cgap

    heat_cells: list[str] = []
    for wi, week in enumerate(weeks):
        days = week.get("contributionDays") or []
        for di, day in enumerate(days[:7]):
            cnt = int(day.get("contributionCount") or 0)
            lvl = heat_level(cnt)
            cx = hx0 + wi * (cell + cgap)
            cy = hy0 + di * (cell + cgap)
            heat_cells.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="2" fill="{t["heat"][lvl]}"/>'
            )

    legend_squares = []
    for li, color in enumerate(t["heat"]):
        lx = 698 + li * 13
        legend_squares.append(f'<rect x="{lx}" y="176" width="9.5" height="9.5" rx="2" fill="{color}"/>')

    # Theme-aware contrast overrides so light mode stays crisp.
    def theme_color(lang_name: str, base_color: str) -> str:
        mapping = {
            "TypeScript": t["blue"],
            "Python": t["emerald"],
            "JavaScript": t["amber"],
            "Go": t["cyan"],
            "Outros": t["dim"],
        }
        return mapping.get(lang_name, base_color)

    # Active repositories radar (commits + PRs, incl. forks & upstream)
    active_repos = m["active_repos"]
    max_score = max((r["score"] for r in active_repos), default=1)
    radar_rows: list[str] = []
    for idx, rec in enumerate(active_repos):
        ry = 274 + idx * 22
        bar_w = max(6.0, (rec["score"] / max_score) * 140.0)
        rc = theme_color(rec["language"], rec["color"])
        parts = []
        if rec["commits"]:
            parts.append(f"{rec['commits']}c")
        if rec["prs"]:
            parts.append(f"{rec['prs']} PR")
        stat_text = " · ".join(parts)
        label = rec["label"]
        if len(label) > 24:
            label = label[:22] + ".."
        radar_rows.append(
            f"""
    <circle cx="32" cy="{ry - 3.5}" r="4" fill="{escape(rc)}"/>
    <text x="44" y="{ry}" class="mono" font-size="10.4" font-weight="500" fill="{t['text']}">{escape(label)}</text>
    <rect x="228" y="{ry - 6.5}" width="140" height="6" rx="3" fill="{t['surface2']}"/>
    <rect x="228" y="{ry - 6.5}" width="{bar_w:.1f}" height="6" rx="3" fill="{escape(rc)}" class="radar-bar" style="animation-delay:{idx * 0.25:.2f}s;"/>
    <text x="470" y="{ry}" text-anchor="end" class="mono" font-size="10" fill="{t['muted']}">{escape(stat_text)}</text>"""
        )

    # Languages animated donut chart (owned non-fork repos)
    languages = m["languages"]
    donut_r = 38.0
    circum = 2.0 * math.pi * donut_r
    donut_segs: list[str] = []
    lang_legend: list[str] = []
    offset = 0.0
    total_pct = sum(item["pct"] for item in languages) or 100.0
    for idx, lang in enumerate(languages):
        lc = theme_color(lang["name"], lang["color"])
        seg_len = (lang["pct"] / total_pct) * circum
        gap_adj = max(0.0, seg_len - 1.5) if len(languages) > 1 else seg_len
        donut_segs.append(
            f'<circle cx="0" cy="0" r="{donut_r:.1f}" fill="none" stroke="{escape(lc)}" '
            f'stroke-width="11" stroke-dasharray="{gap_adj:.2f} {circum:.2f}" stroke-dashoffset="{-offset:.2f}" '
            f'stroke-linecap="butt"/>'
        )
        offset += seg_len

        ly = 274 + idx * 22
        lang_legend.append(
            f"""
    <circle cx="642" cy="{ly - 3.5}" r="4.2" fill="{escape(lc)}"/>
    <text x="655" y="{ly}" class="sans" font-size="11.6" font-weight="500" fill="{t['text']}">{escape(lang['name'])}</text>
    <text x="844" y="{ly}" text-anchor="end" class="mono" font-size="10.8" fill="{t['muted']}">{lang['pct']:.1f}%</text>"""
        )

    last_week_start = escape(str(m["last_week_start"]))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="396" viewBox="0 0 880 396" role="img" aria-label="GitHub Telemetry, Heatmap de 52 semanas, Radar de Contribuições e Donut de Linguagens">
  <title>GitHub Telemetry e Radar de Contribuições</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="395" rx="14"/>
    </clipPath>
    <clipPath id="{gid}-heatclip">
      <rect x="{hx0:.1f}" y="{hy0:.1f}" width="{grid_w:.1f}" height="{grid_h:.1f}" rx="4"/>
    </clipPath>
    <linearGradient id="{gid}-heatscan" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{t['emerald']}" stop-opacity="{0.28 if theme_name == 'dark' else 0.18}"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0"/>
    </linearGradient>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes tr-scan-{theme_name} {{
        0% {{ transform: translateX(-80px); }}
        100% {{ transform: translateX({grid_w + 80:.0f}px); }}
      }}
      @keyframes tr-spin-{theme_name} {{
        from {{ transform: rotate(0deg); }}
        to {{ transform: rotate(360deg); }}
      }}
      @keyframes tr-dot-{theme_name} {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      @keyframes tr-bar-{theme_name} {{
        0%, 100% {{ opacity: 0.96; }}
        50% {{ opacity: 0.72; }}
      }}
      .heat-beam {{ animation: tr-scan-{theme_name} 7s linear infinite; }}
      .donut-inner {{ animation: tr-spin-{theme_name} 28s linear infinite; }}
      .sync-dot {{ animation: tr-dot-{theme_name} 2.4s ease-in-out infinite; }}
      .radar-bar {{ animation: tr-bar-{theme_name} 3.2s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        .heat-beam, .donut-inner, .sync-dot, .radar-bar {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="395" rx="14" fill="{t['card']}"/>

    <!-- Top header -->
    <text x="26" y="30" class="mono" font-size="10.2" font-weight="600" fill="{t['dim']}" letter-spacing="0.9">GITHUB TELEMETRY · DADOS REAIS (12 MESES)</text>
    <circle cx="678" cy="26.5" r="2.9" fill="{t['emerald']}" class="sync-dot"/>
    <text x="687" y="30" class="mono" font-size="10" fill="{t['emerald']}">synced via GitHub Actions</text>

    <!-- 5 KPI strip -->
    {"".join(kpi_svg)}

    <!-- Heatmap card -->
    <rect x="26" y="112" width="828" height="110" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="40" y="129" class="mono" font-size="9.6" font-weight="600" fill="{t['dim']}" letter-spacing="0.6">HEATMAP DE CONTRIBUIÇÕES (52 SEMANAS)</text>
    <text x="840" y="129" text-anchor="end" class="mono" font-size="9.5" fill="{t['muted']}">pico: {int(m['peak_week'])}/sem · última sem.: {int(m['last_week'])}</text>

    <g clip-path="url(#{gid}-heatclip)">
      {"".join(heat_cells)}
      <rect class="heat-beam" x="{hx0:.1f}" y="{hy0:.1f}" width="64" height="{grid_h:.1f}" fill="url(#{gid}-heatscan)"/>
    </g>

    <!-- Heatmap summary / legend on the right -->
    <line x1="636" y1="141" x2="636" y2="211" stroke="{t['border']}" stroke-width="1"/>
    <text x="656" y="156" class="mono" font-size="9.5" fill="{t['dim']}">DIAS ATIVOS (12M)</text>
    <text x="836" y="156" text-anchor="end" class="mono" font-size="11" font-weight="700" fill="{t['emerald']}">{int(m['active_days'])}</text>
    <text x="691" y="183.5" text-anchor="end" class="mono" font-size="9" fill="{t['dim']}">Menos</text>
    {"".join(legend_squares)}
    <text x="766" y="183.5" class="mono" font-size="9" fill="{t['dim']}">Mais</text>
    <text x="656" y="206" class="mono" font-size="9.2" fill="{t['dim']}">sem. de {last_week_start}</text>

    <!-- Lower Left: Active repo radar -->
    <text x="26" y="250" class="mono" font-size="10" font-weight="600" fill="{t['dim']}" letter-spacing="0.7">ONDE EU MAIS CONTRIBUÍ · COMMITS + PRS</text>
    {"".join(radar_rows)}

    <!-- Vertical divider -->
    <line x1="494" y1="238" x2="494" y2="366" stroke="{t['border']}" stroke-width="1"/>

    <!-- Lower Right: Animated Languages Donut -->
    <text x="518" y="250" class="mono" font-size="10" font-weight="600" fill="{t['dim']}" letter-spacing="0.7">LINGUAGENS · CÓDIGO PRÓPRIO</text>
    <text x="844" y="250" text-anchor="end" class="mono" font-size="9.5" fill="{t['dim']}">sem forks</text>

    <g transform="translate(570, 316) rotate(-90)">
      {"".join(donut_segs)}
    </g>
    <g transform="translate(570, 316)">
      <circle class="donut-inner" cx="0" cy="0" r="26" fill="none" stroke="{t['border_strong']}" stroke-width="1.2" stroke-dasharray="4 4"/>
      <text x="0" y="-2" text-anchor="middle" class="mono" font-size="9.2" font-weight="700" fill="{t['text']}">CORE</text>
      <text x="0" y="9" text-anchor="middle" class="mono" font-size="7.6" fill="{t['emerald']}">STACK</text>
    </g>

    {"".join(lang_legend)}

    <!-- Bottom footer -->
    <line x1="26" y1="373" x2="854" y2="373" stroke="{t['border']}" stroke-width="1"/>
    <text x="440" y="387" text-anchor="middle" class="mono" font-size="9.3" fill="{t['dim']}">GitHub GraphQL API · atualizado diariamente por Actions · zero serviços externos (sem Vercel / sem shields)</text>
  </g>

  <rect x="0.5" y="0.5" width="879" height="395" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def build_all_assets(metrics: dict[str, Any]) -> dict[str, str]:
    outputs: dict[str, str] = {}
    for theme_name, palette in THEMES.items():
        outputs[f"hero-stage-{theme_name}.svg"] = render_hero_stage(theme_name, palette, metrics)
        outputs[f"link-portfolio-{theme_name}.svg"] = render_link_portfolio(theme_name, palette)
        outputs[f"link-linkedin-{theme_name}.svg"] = render_link_linkedin(theme_name, palette)
        outputs[f"link-instagram-{theme_name}.svg"] = render_link_instagram(theme_name, palette)
        outputs[f"showcase-grid-{theme_name}.svg"] = render_showcase_grid(theme_name, palette, metrics)
        outputs[f"live-pipeline-{theme_name}.svg"] = render_live_pipeline(theme_name, palette)
        outputs[f"telemetry-radar-{theme_name}.svg"] = render_telemetry_radar(theme_name, palette, metrics)
    return outputs


def validate_svg_xml(outputs: dict[str, str]) -> None:
    for filename, content in outputs.items():
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            raise RuntimeError(f"Generated invalid SVG XML for {filename}: {exc}") from exc
        if not root.tag.endswith("svg"):
            raise RuntimeError(f"Root tag for {filename} is not <svg>: {root.tag}")


def write_assets(outputs: dict[str, str], target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    for obsolete in OBSOLETE_ASSETS:
        old_path = target_dir / obsolete
        if old_path.exists():
            old_path.unlink()
    for filename, content in outputs.items():
        tmp_path = target_dir / f".{filename}.tmp"
        final_path = target_dir / filename
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, final_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate animated GitHub Profile README SVG assets.")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", DEFAULT_USERNAME))
    parser.add_argument("--output-dir", default=str(ASSETS_DIR))
    parser.add_argument("--offline-json", help="Optional local GraphQL response JSON file for testing.")
    args = parser.parse_args()

    if args.offline_json:
        raw = json.loads(Path(args.offline_json).read_text(encoding="utf-8"))
    else:
        raw = fetch_github_data(args.username)

    metrics = compute_metrics(raw)
    outputs = build_all_assets(metrics)
    validate_svg_xml(outputs)
    write_assets(outputs, Path(args.output_dir))

    langs_summary = ", ".join(f"{item['name']} {item['pct']:.1f}%" for item in metrics["languages"])
    repos_summary = ", ".join(
        f"{r['label']}({r['commits']}c/{r['prs']}pr)" for r in metrics["active_repos"]
    )
    print(
        f"Generated {len(outputs)} animated SVGs in {args.output_dir} | "
        f"contributions={metrics['total_contributions']}, commits={metrics['commits']}, "
        f"prs={metrics['prs']}, issues={metrics['issues']}, stars={metrics['stars']}, "
        f"active_days={metrics['active_days']} | top_repos=[{repos_summary}] | languages=[{langs_summary}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
