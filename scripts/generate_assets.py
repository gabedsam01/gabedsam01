#!/usr/bin/env python3
"""Generate v3 animated CSS-@keyframes SVG profile assets for gabedsam01/gabedsam01.

Uses only Python 3 stdlib and GitHub's official GraphQL API. All animations are pure
CSS @keyframes inside <style> (zero <script>, zero SMIL <animate>, zero <foreignObject>,
zero external @import), compatible with GitHub's <img> SVG sanitizer and honoring
prefers-reduced-motion.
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
        "bg": "#090e16",
        "card": "#101826",
        "surface": "#152031",
        "surface2": "#1c2b40",
        "scene_bg": "#0c1420",
        "border": "#24364d",
        "border_strong": "#355070",
        "text": "#f1f5f9",
        "muted": "#a8bdd1",
        "dim": "#758ea6",
        "emerald": "#21f08a",
        "emerald_soft": "#0e4429",
        "blue": "#3aa0ff",
        "cyan": "#00d2ff",
        "amber": "#ffc857",
        "violet": "#a78bfa",
        "rose": "#fb7185",
        "grid_opacity": "0.075",
        "heat": ["#182436", "#0e4429", "#006d32", "#16a34a", "#21f08a"],
        "scan_opacity": "0.12",
        "contour_opacity": "0.14",
        "visor_bg": "#09101a",
        "pill_bg": "#1a283d",
    },
    "light": {
        "bg": "#f6f9fc",
        "card": "#ffffff",
        "surface": "#f1f5f9",
        "surface2": "#e2e8f0",
        "scene_bg": "#eef4fa",
        "border": "#d3dfeb",
        "border_strong": "#b3c5d7",
        "text": "#0f172a",
        "muted": "#475569",
        "dim": "#64748b",
        "emerald": "#059669",
        "emerald_soft": "#d1fae5",
        "blue": "#2563eb",
        "cyan": "#0284c7",
        "amber": "#d97706",
        "violet": "#7c3aed",
        "rose": "#e11d48",
        "grid_opacity": "0.06",
        "heat": ["#e4ecf3", "#a7f3d0", "#34d399", "#10b981", "#047857"],
        "scan_opacity": "0.09",
        "contour_opacity": "0.14",
        "visor_bg": "#0f172a",
        "pill_bg": "#e6eef6",
    },
}

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    followers {
      totalCount
    }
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
      totalPullRequestReviewContributions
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
    "Go": "#00d2ff",
    "HTML": "#e34c26",
    "CSS": "#a78bfa",
    "Shell": "#89e051",
    "Makefile": "#427819",
    "Dockerfile": "#64748b",
    "Svelte": "#fb7185",
    "Outros": "#758ea6",
}

OBSOLETE_ASSETS = [
    "hero-dark.svg",
    "hero-light.svg",
    "architecture-dark.svg",
    "architecture-light.svg",
    "telemetry-dark.svg",
    "telemetry-light.svg",
    "showcase-grid-dark.svg",
    "showcase-grid-light.svg",
]


def pick_lang_color(name: str, api_color: str | None) -> str:
    if name in ("TypeScript", "Python", "JavaScript", "Go", "CSS", "Outros"):
        return FALLBACK_LANG_COLORS[name]
    return api_color or FALLBACK_LANG_COLORS.get(name, "#758ea6")


def theme_lang_color(lang_name: str, base_color: str, t: dict[str, Any]) -> str:
    return {
        "TypeScript": t["blue"],
        "Python": t["emerald"],
        "JavaScript": t["amber"],
        "Go": t["cyan"],
        "Outros": t["dim"],
    }.get(lang_name, base_color)


def calculate_github_rank(
    commits: int, prs: int, issues: int, reviews: int, stars: int, followers: int
) -> dict[str, Any]:
    """Compute rank using github-readme-stats standard calculateRank formula."""
    def exp_cdf(x: float) -> float:
        return 1.0 - (2.0 ** (-x))

    def log_normal_cdf(x: float) -> float:
        return x / (1.0 + x)

    total_weight = 2 + 3 + 1 + 1 + 4 + 1
    rank = 1.0 - (
        2 * exp_cdf(commits / 250.0)
        + 3 * exp_cdf(prs / 50.0)
        + 1 * exp_cdf(issues / 25.0)
        + 1 * exp_cdf(reviews / 2.0)
        + 4 * log_normal_cdf(stars / 50.0)
        + 1 * log_normal_cdf(followers / 10.0)
    ) / total_weight

    percentile = max(0.0, min(100.0, rank * 100.0))
    progress = max(0.0, min(100.0, 100.0 - percentile))
    thresholds = [1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100]
    levels = ["S", "A+", "A", "A-", "B+", "B", "B-", "C+", "C"]
    level = next((lvl for th, lvl in zip(thresholds, levels) if percentile <= th), "C")
    return {"level": level, "percentile": percentile, "progress": progress}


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
    reviews = int(contrib.get("totalPullRequestReviewContributions") or 0)
    issues = int(contrib["totalIssueContributions"])
    followers = int((user.get("followers") or {}).get("totalCount") or 0)
    stars = sum(int(repo.get("stargazerCount") or 0) for repo in repos)
    rank = calculate_github_rank(commits, prs, issues, reviews, stars, followers)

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

    repo_by_full = {r["full"].lower(): r for r in repo_map.values()}
    owned_by_name = {r["name"].lower(): r for r in repos}

    sc_rec = repo_by_full.get(f"{login}/squad-chat".lower(), {})
    vde_rec = repo_by_full.get("bascowave/vale-dos-ecos", {})
    mt_stars = int((owned_by_name.get("meet-transcription") or {}).get("stargazerCount") or 0)
    ex_stars = int((owned_by_name.get("excalidash-v2") or {}).get("stargazerCount") or 0)
    sc_stars = int((owned_by_name.get("squad-chat") or {}).get("stargazerCount") or 0)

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
                    {"name": "Outros", "color": "#758ea6", "pct": (other_size / total_bytes) * 100.0}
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
        "reviews": reviews,
        "issues": issues,
        "followers": followers,
        "stars": stars,
        "rank": rank,
        "calendar_weeks": calendar_weeks,
        "peak_week": peak_week,
        "last_week": last_week,
        "last_week_start": last_week_start,
        "active_days": active_days,
        "active_repos": active_repos,
        "languages": languages,
        "sc_prs": int(sc_rec.get("prs") or 0),
        "sc_stars": sc_stars,
        "vde_commits": int(vde_rec.get("commits") or 0),
        "vde_prs": int(vde_rec.get("prs") or 0),
        "vde_total": int(vde_rec.get("score") or 0),
        "mt_stars": mt_stars,
        "ex_stars": ex_stars,
    }


def render_hero_stage(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    gid = f"hs3-{theme_name}"
    mx, my = 674, 174
    sc_label = f"{m['sc_prs']} PRs · voice · mobile · mcp" if m["sc_prs"] else "voice · mobile · mcp · fork"
    vde_label = (
        f"{m['vde_total']} contribs · mmo 2d · webgl · audio"
        if m["vde_total"]
        else "mmo 2d · webgl · audio · go"
    )

    sats = [
        ("SQUAD CHAT", 498, 34, 118, 32, t["blue"], f"M {mx - 42} {my - 28} Q 596 96, 557 66", "3.0s", "0s"),
        ("VALE DOS ECOS", 726, 34, 130, 32, t["emerald"], f"M {mx + 42} {my - 28} Q 752 96, 791 66", "2.6s", "0.5s"),
        ("GABE-WHATS", 498, 286, 118, 32, t["cyan"], f"M {mx - 40} {my + 36} Q 598 258, 557 286", "3.3s", "1.0s"),
        ("EXCALI · MEET", 726, 286, 130, 32, t["violet"], f"M {mx + 40} {my + 36} Q 750 258, 791 286", "2.9s", "1.5s"),
    ]
    sat_wires: list[str] = []
    sat_pills: list[str] = []
    for label, sx, sy, sw, sh, color, path_d, dur, delay in sats:
        sat_wires.append(
            f"""
    <path d="{path_d}" fill="none" stroke="{color}" stroke-opacity="0.22" stroke-width="3.5" stroke-linecap="round"/>
    <path d="{path_d}" fill="none" stroke="{color}" stroke-opacity="0.45" stroke-width="1.2" stroke-linecap="round"/>
    <path d="{path_d}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round"
          stroke-dasharray="14 140" class="packet" style="animation-duration:{dur}; animation-delay:{delay};"/>"""
        )
        sat_pills.append(
            f"""
    <g>
      <rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="16" fill="{t['surface']}" stroke="{color}" stroke-opacity="0.65" stroke-width="1.2"/>
      <circle cx="{sx + 14}" cy="{sy + 16}" r="3.2" fill="{color}" class="led-dot" style="animation-delay:{delay};"/>
      <text x="{sx + 24}" y="{sy + 19.5}" class="mono" font-size="9.6" font-weight="700" fill="{t['text']}" letter-spacing="0.4">{escape(label)}</text>
    </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="350" viewBox="0 0 880 350" role="img" aria-label="Gabriel Sampaio — Mascote animado e ecossistema de agentes IA, MCP e sistemas em produção">
  <title>Gabriel Sampaio — Mascote animado e ecossistema</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="349" rx="16"/>
    </clipPath>
    <linearGradient id="{gid}-topbar" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['emerald']}"/>
      <stop offset="38%" stop-color="{t['blue']}"/>
      <stop offset="72%" stop-color="{t['cyan']}"/>
      <stop offset="100%" stop-color="{t['violet']}"/>
    </linearGradient>
    <radialGradient id="{gid}-aura1" cx="76%" cy="50%" r="36%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="{0.22 if theme_name == 'dark' else 0.14}"/>
      <stop offset="48%" stop-color="{t['blue']}" stop-opacity="{0.13 if theme_name == 'dark' else 0.08}"/>
      <stop offset="100%" stop-color="{t['card']}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="{gid}-aura2" cx="22%" cy="18%" r="42%">
      <stop offset="0%" stop-color="{t['violet']}" stop-opacity="{0.12 if theme_name == 'dark' else 0.07}"/>
      <stop offset="100%" stop-color="{t['card']}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="{gid}-botbody" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['surface2'] if theme_name == 'dark' else '#ffffff'}"/>
      <stop offset="100%" stop-color="{t['surface'] if theme_name == 'dark' else '#e2e8f0'}"/>
    </linearGradient>
    <linearGradient id="{gid}-thruster" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['cyan']}"/>
      <stop offset="55%" stop-color="{t['emerald']}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{t['emerald']}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="{gid}-scan" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{t['cyan']}" stop-opacity="{t['scan_opacity']}"/>
      <stop offset="100%" stop-color="{t['violet']}" stop-opacity="0"/>
    </linearGradient>
    <pattern id="{gid}-grid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="{t['text']}" stroke-width="0.55" stroke-opacity="{t['grid_opacity']}"/>
    </pattern>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes hs3-scan-{theme_name} {{ 0% {{ transform: translateX(-180px); }} 100% {{ transform: translateX(920px); }} }}
      @keyframes hs3-spin-{theme_name} {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
      @keyframes hs3-spin-rev-{theme_name} {{ from {{ transform: rotate(360deg); }} to {{ transform: rotate(0deg); }} }}
      @keyframes hs3-packet-{theme_name} {{ from {{ stroke-dashoffset: 154; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes hs3-float-{theme_name} {{ 0%, 100% {{ transform: translateY(0px); }} 50% {{ transform: translateY(-7px); }} }}
      @keyframes hs3-shadow-{theme_name} {{ 0%, 100% {{ transform: scaleX(1); opacity: 0.45; }} 50% {{ transform: scaleX(0.78); opacity: 0.25; }} }}
      @keyframes hs3-blink-eye-{theme_name} {{
        0%, 84%, 92%, 100% {{ transform: scaleY(1); }}
        88% {{ transform: scaleY(0.12); }}
      }}
      @keyframes hs3-wave-arm-{theme_name} {{
        0%, 100% {{ transform: rotate(-16deg); }}
        25% {{ transform: rotate(-42deg); }}
        50% {{ transform: rotate(-10deg); }}
        75% {{ transform: rotate(-38deg); }}
      }}
      @keyframes hs3-ant-{theme_name} {{
        0% {{ transform: scale(0.5); opacity: 0.9; }}
        100% {{ transform: scale(2.8); opacity: 0; }}
      }}
      @keyframes hs3-thrust-{theme_name} {{
        0%, 100% {{ transform: scaleY(0.85); opacity: 0.85; }}
        50% {{ transform: scaleY(1.28); opacity: 1; }}
      }}
      @keyframes hs3-eq-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.35); }} 50% {{ transform: scaleY(1); }} }}
      @keyframes hs3-dot-{theme_name} {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.3; }} }}
      @keyframes hs3-ping-{theme_name} {{ 0% {{ transform: scale(0.8); opacity: 0.85; }} 75%, 100% {{ transform: scale(2.6); opacity: 0; }} }}
      @keyframes hs3-cursor-{theme_name} {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
      @keyframes hs3-drift-{theme_name} {{ 0%, 100% {{ transform: translateY(0px); opacity: 0.5; }} 50% {{ transform: translateY(-9px); opacity: 1; }} }}
      @keyframes hs3-bar-{theme_name} {{ 0%, 100% {{ transform: translateX(0px); }} 50% {{ transform: translateX(132px); }} }}
      @keyframes hs3-role1-{theme_name} {{
        0%, 29% {{ opacity: 1; transform: translateY(0px); }}
        33%, 96% {{ opacity: 0; transform: translateY(4px); }}
        100% {{ opacity: 1; transform: translateY(0px); }}
      }}
      @keyframes hs3-role2-{theme_name} {{
        0%, 30% {{ opacity: 0; transform: translateY(4px); }}
        34%, 62% {{ opacity: 1; transform: translateY(0px); }}
        66%, 100% {{ opacity: 0; transform: translateY(-4px); }}
      }}
      @keyframes hs3-role3-{theme_name} {{
        0%, 63% {{ opacity: 0; transform: translateY(4px); }}
        67%, 95% {{ opacity: 1; transform: translateY(0px); }}
        99%, 100% {{ opacity: 0; transform: translateY(-4px); }}
      }}
      .scanline {{ animation: hs3-scan-{theme_name} 9s linear infinite; }}
      .orbit-cw {{ animation: hs3-spin-{theme_name} 28s linear infinite; }}
      .orbit-ccw {{ animation: hs3-spin-rev-{theme_name} 19s linear infinite; }}
      .packet {{ animation: hs3-packet-{theme_name} 3s linear infinite; }}
      .bot-float {{ animation: hs3-float-{theme_name} 3.6s ease-in-out infinite; }}
      .bot-shadow {{ animation: hs3-shadow-{theme_name} 3.6s ease-in-out infinite; }}
      .eye-blink {{ animation: hs3-blink-eye-{theme_name} 4.6s ease-in-out infinite; }}
      .wave-arm {{ animation: hs3-wave-arm-{theme_name} 2.6s ease-in-out infinite; }}
      .ant-wave1 {{ animation: hs3-ant-{theme_name} 2.1s ease-out infinite; }}
      .ant-wave2 {{ animation: hs3-ant-{theme_name} 2.1s ease-out 1.05s infinite; }}
      .thruster {{ animation: hs3-thrust-{theme_name} 0.55s ease-in-out infinite; }}
      .ceq1 {{ animation: hs3-eq-{theme_name} 0.9s ease-in-out infinite; }}
      .ceq2 {{ animation: hs3-eq-{theme_name} 0.7s ease-in-out 0.2s infinite; }}
      .ceq3 {{ animation: hs3-eq-{theme_name} 1.05s ease-in-out 0.4s infinite; }}
      .led-dot {{ animation: hs3-dot-{theme_name} 2.2s ease-in-out infinite; }}
      .ping-ring {{ animation: hs3-ping-{theme_name} 2.2s ease-out infinite; }}
      .cursor {{ animation: hs3-cursor-{theme_name} 1.05s steps(1) infinite; }}
      .particle {{ animation: hs3-drift-{theme_name} 4.4s ease-in-out infinite; }}
      .bar-glint {{ animation: hs3-bar-{theme_name} 4.2s ease-in-out infinite; }}
      .role1 {{ animation: hs3-role1-{theme_name} 9s ease-in-out infinite; }}
      .role2 {{ animation: hs3-role2-{theme_name} 9s ease-in-out infinite; }}
      .role3 {{ animation: hs3-role3-{theme_name} 9s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        .scanline, .orbit-cw, .orbit-ccw, .packet, .bot-float, .bot-shadow, .eye-blink,
        .wave-arm, .ant-wave1, .ant-wave2, .thruster, .ceq1, .ceq2, .ceq3,
        .led-dot, .ping-ring, .cursor, .particle, .bar-glint, .role1, .role2, .role3 {{
          animation: none !important;
        }}
        .role2, .role3 {{ opacity: 0 !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="349" rx="16" fill="{t['card']}"/>
    <rect x="0" y="0" width="880" height="350" fill="url(#{gid}-grid)"/>
    <rect x="0" y="0" width="880" height="350" fill="url(#{gid}-aura1)"/>
    <rect x="0" y="0" width="880" height="350" fill="url(#{gid}-aura2)"/>

    <!-- Topographic curves -->
    <g fill="none" stroke-opacity="{t['contour_opacity']}" stroke-width="1.2">
      <path d="M 452 350 C 510 235, 620 245, 690 165 C 748 98, 825 106, 880 38" stroke="{t['emerald']}"/>
      <path d="M 412 350 C 482 195, 608 212, 678 130 C 734 62, 810 68, 880 0" stroke="{t['blue']}"/>
      <path d="M 504 350 C 570 265, 660 278, 730 205 C 788 142, 840 144, 880 112" stroke="{t['cyan']}"/>
    </g>

    <!-- Floating ambient code sparks -->
    <g class="mono" font-size="11" font-weight="700">
      <text x="530" y="138" fill="{t['emerald']}" class="particle">+</text>
      <text x="822" y="122" fill="{t['blue']}" class="particle" style="animation-delay:1.1s;">&lt;/&gt;</text>
      <text x="838" y="232" fill="{t['amber']}" class="particle" style="animation-delay:2.1s;">*</text>
      <text x="510" y="242" fill="{t['violet']}" class="particle" style="animation-delay:0.7s;">·</text>
      <text x="646" y="48" fill="{t['cyan']}" class="particle" style="animation-delay:1.6s;">{{}}</text>
    </g>

    <rect class="scanline" x="0" y="0" width="160" height="350" fill="url(#{gid}-scan)"/>
    <rect x="0" y="0" width="880" height="3.5" fill="url(#{gid}-topbar)"/>

    <!-- Left column -->
    <g transform="translate(41, 33)">
      <circle class="ping-ring" cx="0" cy="0" r="4.5" fill="none" stroke="{t['emerald']}" stroke-width="1.5"/>
      <circle cx="0" cy="0" r="3.5" fill="{t['emerald']}"/>
    </g>
    <text x="55" y="36.5" class="mono" font-size="10.2" font-weight="700" fill="{t['dim']}" letter-spacing="1">SYS://GABEDSAM01 · SAMPAIODEV · BR</text>

    <text x="34" y="92" class="sans" font-size="40" font-weight="800" fill="{t['text']}" letter-spacing="-0.9">Gabriel Sampaio</text>
    <rect x="34" y="103" width="218" height="3" rx="1.5" fill="{t['surface2']}"/>
    <rect class="bar-glint" x="34" y="103" width="86" height="3" rx="1.5" fill="{t['emerald']}"/>

    <g class="sans" font-size="14" font-weight="700">
      <text x="34" y="131" class="role1" fill="{t['emerald']}">Backend · Agentes de IA · MCP · Infra Linux</text>
      <text x="34" y="131" class="role2" opacity="0" fill="{t['blue']}">Squad Chat · Vale dos Ecos · WhatsApp MCP</text>
      <text x="34" y="131" class="role3" opacity="0" fill="{t['amber']}">Python · TypeScript · Go · Sistemas em Produção</text>
    </g>

    <!-- Live console -->
    <rect x="34" y="152" width="434" height="148" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1.1"/>
    <rect x="34" y="152" width="4" height="148" rx="1.5" fill="{t['emerald']}"/>
    <line x1="38" y1="178" x2="468" y2="178" stroke="{t['border']}" stroke-width="1"/>
    <text x="50" y="169" class="mono" font-size="10.2" fill="{t['dim']}">$ stream --active-worlds</text>
    <circle cx="426" cy="165.5" r="3" fill="{t['emerald']}" class="led-dot"/>
    <text x="434" y="169" class="mono" font-size="9.6" font-weight="700" fill="{t['emerald']}">LIVE</text>

    <circle cx="52" cy="197" r="3" fill="{t['blue']}" class="led-dot"/>
    <text x="63" y="200.5" class="mono" font-size="11" font-weight="700" fill="{t['text']}">squad-chat</text>
    <text x="167" y="200.5" class="mono" font-size="10.5" fill="{t['muted']}">{escape(sc_label)}</text>

    <circle cx="52" cy="219" r="3" fill="{t['emerald']}" class="led-dot" style="animation-delay:0.45s;"/>
    <text x="63" y="222.5" class="mono" font-size="11" font-weight="700" fill="{t['text']}">vale-dos-ecos</text>
    <text x="167" y="222.5" class="mono" font-size="10.5" fill="{t['muted']}">{escape(vde_label)}</text>

    <circle cx="52" cy="241" r="3" fill="{t['cyan']}" class="led-dot" style="animation-delay:0.9s;"/>
    <text x="63" y="244.5" class="mono" font-size="11" font-weight="700" fill="{t['text']}">gabe-whats</text>
    <text x="167" y="244.5" class="mono" font-size="10.5" fill="{t['muted']}">go · openapi 3.1 · 22 mcp tools</text>

    <circle cx="52" cy="263" r="3" fill="{t['amber']}" class="led-dot" style="animation-delay:1.35s;"/>
    <text x="63" y="266.5" class="mono" font-size="11" font-weight="700" fill="{t['text']}">prod.ops</text>
    <text x="167" y="266.5" class="mono" font-size="10.5" fill="{t['muted']}">20.7k n8n · ci &lt;5m · 2.5M reqs</text>

    <text x="50" y="288" class="mono" font-size="10.8" font-weight="700" fill="{t['emerald']}">&gt; prova_antes_da_promessa</text>
    <rect class="cursor" x="220" y="278" width="7.5" height="12.5" rx="1" fill="{t['emerald']}"/>

    <text x="34" y="325" class="mono" font-size="10.2" fill="{t['dim']}">Itaquaquecetuba, SP · ADS (cursando) · Inglês avançado</text>

    <!-- Orbital decorative rings behind mascot -->
    <g transform="translate({mx}, {my})">
      <circle class="orbit-cw" cx="0" cy="0" r="106" fill="none" stroke="{t['emerald']}" stroke-opacity="0.22" stroke-width="1.2" stroke-dasharray="10 8"/>
      <circle class="orbit-ccw" cx="0" cy="0" r="92" fill="none" stroke="{t['blue']}" stroke-opacity="0.24" stroke-width="1.1" stroke-dasharray="4 10"/>
    </g>

    <!-- Satellite energy wires -->
    {"".join(sat_wires)}

    <!-- Ground shadow beneath floating mascot -->
    <g transform="translate({mx}, {my + 90})">
      <ellipse class="bot-shadow" cx="0" cy="0" rx="34" ry="6.5" fill="{t['emerald']}" fill-opacity="{0.26 if theme_name == 'dark' else 0.18}"/>
    </g>

    <!-- Detailed Animated Mascot: SAMPAIODEV AGENT -->
    <g transform="translate({mx}, {my})">
      <g class="bot-float">
        <!-- Antenna wave rings -->
        <g transform="translate(0, -68)">
          <circle class="ant-wave1" cx="0" cy="0" r="6" fill="none" stroke="{t['emerald']}" stroke-width="1.6"/>
          <circle class="ant-wave2" cx="0" cy="0" r="6" fill="none" stroke="{t['cyan']}" stroke-width="1.4"/>
          <line x1="0" y1="0" x2="0" y2="17" stroke="{t['border_strong']}" stroke-width="3" stroke-linecap="round"/>
          <circle cx="0" cy="0" r="5.5" fill="{t['emerald']}"/>
          <circle cx="-1.5" cy="-1.5" r="1.8" fill="#ffffff" fill-opacity="0.8"/>
        </g>

        <!-- Hover thrusters -->
        <g transform="translate(-15, 62)">
          <path class="thruster" d="M -7 0 Q 0 24, 7 0 Z" fill="url(#{gid}-thruster)"/>
        </g>
        <g transform="translate(15, 62)">
          <path class="thruster" style="animation-delay:0.25s;" d="M -7 0 Q 0 24, 7 0 Z" fill="url(#{gid}-thruster)"/>
        </g>

        <!-- Left arm holding glowing MCP crystal -->
        <g transform="translate(-38, 30)">
          <path d="M 0 0 Q -18 8, -20 22" fill="none" stroke="{t['border_strong']}" stroke-width="9" stroke-linecap="round"/>
          <circle cx="-21" cy="24" r="5.5" fill="{t['surface2']}" stroke="{t['border_strong']}" stroke-width="1.4"/>
          <polygon points="-21,5 -13,13 -21,21 -29,13" fill="{t['cyan']}" stroke="#ffffff" stroke-opacity="0.55" stroke-width="0.9"/>
        </g>

        <!-- Right arm waving (pivot at shoulder 0,0) -->
        <g transform="translate(38, 28)">
          <g class="wave-arm">
            <rect x="-4" y="-3" width="28" height="10" rx="5" fill="{t['border_strong']}"/>
            <circle cx="24" cy="2" r="6" fill="{t['blue']}" stroke="{t['card']}" stroke-width="1.2"/>
          </g>
        </g>

        <!-- Torso -->
        <rect x="-34" y="18" width="68" height="45" rx="14" fill="url(#{gid}-botbody)" stroke="{t['border_strong']}" stroke-width="1.8"/>
        <rect x="-24" y="27" width="48" height="27" rx="6" fill="{t['visor_bg']}" stroke="{t['border']}" stroke-width="1"/>
        <!-- Chest energy bars -->
        <g transform="translate(-16, 46)">
          <rect x="0" y="-12" width="4" height="12" rx="1.5" fill="{t['emerald']}" class="ceq1"/>
          <rect x="6.5" y="-12" width="4" height="12" rx="1.5" fill="{t['cyan']}" class="ceq2"/>
          <rect x="13" y="-12" width="4" height="12" rx="1.5" fill="{t['blue']}" class="ceq3"/>
        </g>
        <text x="19" y="44" text-anchor="end" class="mono" font-size="8.2" font-weight="700" fill="{t['emerald']}">MCP</text>

        <!-- Neck joint -->
        <rect x="-12" y="10" width="24" height="11" rx="4" fill="{t['border_strong']}"/>

        <!-- Headset ears -->
        <rect x="-54" y="-32" width="12" height="28" rx="5" fill="{t['surface2']}" stroke="{t['blue']}" stroke-width="1.4"/>
        <circle cx="-48" cy="-18" r="2.8" fill="{t['cyan']}" class="led-dot"/>
        <rect x="42" y="-32" width="12" height="28" rx="5" fill="{t['surface2']}" stroke="{t['blue']}" stroke-width="1.4"/>
        <circle cx="48" cy="-18" r="2.8" fill="{t['emerald']}" class="led-dot" style="animation-delay:0.6s;"/>

        <!-- Head shell -->
        <rect x="-46" y="-51" width="92" height="64" rx="20" fill="url(#{gid}-botbody)" stroke="{t['emerald']}" stroke-opacity="0.7" stroke-width="1.9"/>
        <!-- Inner visor -->
        <rect x="-37" y="-40" width="74" height="42" rx="13" fill="{t['visor_bg']}" stroke="{t['border']}" stroke-width="1.1"/>
        <!-- Visor specular reflection -->
        <path d="M -30 -34 L -12 -34 L -24 -8 L -32 -14 Z" fill="#ffffff" fill-opacity="0.09"/>

        <!-- Blinking expressive eyes (centered at y=-21) -->
        <g transform="translate(-15, -21)">
          <g class="eye-blink">
            <rect x="-7" y="-9.5" width="14" height="19" rx="7" fill="{t['emerald']}"/>
            <circle cx="-2" cy="-3.5" r="2.6" fill="#ffffff" fill-opacity="0.9"/>
          </g>
        </g>
        <g transform="translate(15, -21)">
          <g class="eye-blink">
            <rect x="-7" y="-9.5" width="14" height="19" rx="7" fill="{t['emerald']}"/>
            <circle cx="-2" cy="-3.5" r="2.6" fill="#ffffff" fill-opacity="0.9"/>
          </g>
        </g>
        <!-- Friendly digital smile -->
        <path d="M -9 -7 Q 0 0, 9 -7" fill="none" stroke="{t['cyan']}" stroke-width="2.2" stroke-linecap="round"/>
      </g>
    </g>

    <!-- Static badge cleanly below hover thrusters -->
    <g transform="translate({mx}, {my + 107})">
      <rect x="-30" y="-7" width="60" height="15" rx="7.5" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="0.9"/>
      <text x="0" y="3.2" text-anchor="middle" class="mono" font-size="7.6" font-weight="700" fill="{t['emerald']}">DEV // AI</text>
    </g>

    <!-- Satellite pills -->
    {"".join(sat_pills)}
  </g>

  <rect x="0.5" y="0.5" width="879" height="349" rx="16" fill="none" stroke="{t['border']}" stroke-width="1.2"/>
</svg>
"""


def _card_shell(
    theme_name: str,
    t: dict[str, Any],
    gid: str,
    accent: str,
    badge: str,
    title: str,
    line1: str,
    line2: str,
    pills: list[str],
    scene_svg: str,
    extra_css: str,
) -> str:
    pill_parts: list[str] = []
    px = 16
    for p in pills:
        pw = max(44, len(p) * 6.4 + 16)
        pill_parts.append(
            f'<rect x="{px}" y="200" width="{pw:.1f}" height="19" rx="9.5" fill="{t["pill_bg"]}" stroke="{t["border"]}" stroke-width="0.9"/>'
            f'<text x="{px + pw / 2:.1f}" y="213" text-anchor="middle" class="mono" font-size="9.4" font-weight="600" fill="{t["muted"]}">{escape(p)}</text>'
        )
        px += int(pw) + 6

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="432" height="232" viewBox="0 0 432 232" role="img" aria-label="{escape(title)} — {escape(line1)}">
  <title>{escape(title)}</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="431" height="231" rx="14"/>
    </clipPath>
    <clipPath id="{gid}-scene">
      <rect x="14" y="14" width="404" height="98" rx="10"/>
    </clipPath>
    <radialGradient id="{gid}-glow" cx="50%" cy="35%" r="65%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="{0.20 if theme_name == 'dark' else 0.12}"/>
      <stop offset="100%" stop-color="{t['scene_bg']}" stop-opacity="0"/>
    </radialGradient>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      {extra_css}
      @media (prefers-reduced-motion: reduce) {{
        * {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="431" height="231" rx="14" fill="{t['card']}"/>
    <rect x="0" y="0" width="432" height="3.2" fill="{accent}"/>

    <!-- Animated visual stage -->
    <g clip-path="url(#{gid}-scene)">
      <rect x="14" y="14" width="404" height="98" rx="10" fill="{t['scene_bg']}"/>
      <rect x="14" y="14" width="404" height="98" rx="10" fill="url(#{gid}-glow)"/>
      {scene_svg}
    </g>
    <rect x="14" y="14" width="404" height="98" rx="10" fill="none" stroke="{accent}" stroke-opacity="0.32" stroke-width="1"/>

    <!-- Text / UX metadata -->
    <text x="16" y="132" class="mono" font-size="9.5" font-weight="700" fill="{accent}" letter-spacing="0.5">{escape(badge)}</text>
    <text x="416" y="132" text-anchor="end" class="mono" font-size="9.5" font-weight="600" fill="{t['dim']}">Abrir ↗</text>
    <text x="16" y="156" class="sans" font-size="18" font-weight="800" fill="{t['text']}" letter-spacing="-0.3">{escape(title)}</text>
    <text x="16" y="175" class="sans" font-size="11.6" fill="{t['muted']}">{escape(line1)}</text>
    <text x="16" y="191" class="sans" font-size="11.6" fill="{t['muted']}">{escape(line2)}</text>
    {"".join(pill_parts)}
  </g>

  <rect x="0.5" y="0.5" width="431" height="231" rx="14" fill="none" stroke="{t['border']}" stroke-width="1.1"/>
</svg>
"""


def render_card_squad_chat(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    badge = f"FORK ATIVO · {m['sc_prs']} PRs" if m["sc_prs"] else "FORK ATIVO"
    css = f"""
      @keyframes sc-bounce-{theme_name} {{ 0%, 100% {{ transform: translateY(0px); opacity: 0.45; }} 50% {{ transform: translateY(-4px); opacity: 1; }} }}
      @keyframes sc-eq-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.28); }} 50% {{ transform: scaleY(1); }} }}
      @keyframes sc-ring-{theme_name} {{ 0% {{ transform: scale(0.75); opacity: 0.85; }} 100% {{ transform: scale(1.9); opacity: 0; }} }}
      @keyframes sc-msg-{theme_name} {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.72; }} }}
      .td1 {{ animation: sc-bounce-{theme_name} 1.2s ease-in-out infinite; }}
      .td2 {{ animation: sc-bounce-{theme_name} 1.2s ease-in-out 0.18s infinite; }}
      .td3 {{ animation: sc-bounce-{theme_name} 1.2s ease-in-out 0.36s infinite; }}
      .eqb1 {{ animation: sc-eq-{theme_name} 0.95s ease-in-out infinite; }}
      .eqb2 {{ animation: sc-eq-{theme_name} 0.75s ease-in-out 0.15s infinite; }}
      .eqb3 {{ animation: sc-eq-{theme_name} 1.1s ease-in-out 0.3s infinite; }}
      .eqb4 {{ animation: sc-eq-{theme_name} 0.8s ease-in-out 0.45s infinite; }}
      .eqb5 {{ animation: sc-eq-{theme_name} 1.0s ease-in-out 0.2s infinite; }}
      .eqb6 {{ animation: sc-eq-{theme_name} 0.85s ease-in-out 0.55s infinite; }}
      .eqb7 {{ animation: sc-eq-{theme_name} 1.05s ease-in-out 0.1s infinite; }}
      .sc-wave {{ animation: sc-ring-{theme_name} 2.2s ease-out infinite; }}
      .sc-msg {{ animation: sc-msg-{theme_name} 2.8s ease-in-out infinite; }}
    """
    scene = f"""
      <!-- Mini Slack/Squad channels sidebar -->
      <rect x="26" y="24" width="66" height="78" rx="6" fill="{t['surface']}" stroke="{t['border']}" stroke-width="0.9"/>
      <rect x="31" y="32" width="56" height="14" rx="3" fill="{t['blue']}" fill-opacity="0.22"/>
      <text x="36" y="42" class="mono" font-size="8.2" font-weight="700" fill="{t['blue']}">#geral</text>
      <text x="36" y="59" class="mono" font-size="8.2" fill="{t['dim']}">#voice</text>
      <text x="36" y="75" class="mono" font-size="8.2" fill="{t['emerald']}">@agent</text>
      <circle cx="78" cy="72.5" r="2.3" fill="{t['emerald']}"/>
      <text x="36" y="92" class="mono" font-size="8.2" fill="{t['dim']}">#deploys</text>

      <!-- Chat bubbles -->
      <g class="sc-msg">
        <circle cx="110" cy="37" r="7" fill="{t['blue']}"/>
        <text x="110" y="40" text-anchor="middle" class="sans" font-size="7.5" font-weight="700" fill="#ffffff">G</text>
        <rect x="122" y="27" width="124" height="20" rx="6" fill="{t['surface2']}" stroke="{t['border']}" stroke-width="0.8"/>
        <text x="130" y="40" class="sans" font-size="8.6" fill="{t['text']}">Roda os testes do PR #52?</text>
      </g>
      <g>
        <rect x="103" y="54" width="14" height="14" rx="4" fill="{t['emerald']}"/>
        <circle cx="107.5" cy="60" r="1.4" fill="#09101a"/>
        <circle cx="112.5" cy="60" r="1.4" fill="#09101a"/>
        <rect x="122" y="52" width="136" height="20" rx="6" fill="{t['emerald']}" fill-opacity="0.16" stroke="{t['emerald']}" stroke-opacity="0.55" stroke-width="0.8"/>
        <text x="130" y="65" class="mono" font-size="8.3" fill="{t['emerald']}">✓ MCP: voice + mobile OK</text>
      </g>
      <!-- Typing indicator dots -->
      <rect x="122" y="79" width="38" height="16" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="0.8"/>
      <g transform="translate(132, 87)"><circle class="td1" cx="0" cy="0" r="2.2" fill="{t['blue']}"/></g>
      <g transform="translate(141, 87)"><circle class="td2" cx="0" cy="0" r="2.2" fill="{t['emerald']}"/></g>
      <g transform="translate(150, 87)"><circle class="td3" cx="0" cy="0" r="2.2" fill="{t['blue']}"/></g>
      <text x="167" y="90" class="mono" font-size="8" fill="{t['dim']}">agente digitando...</text>

      <!-- Right Voice Call panel -->
      <rect x="272" y="24" width="134" height="78" rx="8" fill="{t['surface']}" stroke="{t['blue']}" stroke-opacity="0.45" stroke-width="1"/>
      <text x="282" y="38" class="mono" font-size="8.2" font-weight="700" fill="{t['blue']}">VOICE · IA</text>
      <circle cx="394" cy="35" r="2.6" fill="{t['emerald']}"/>
      <g transform="translate(298, 69)">
        <circle class="sc-wave" cx="0" cy="0" r="11" fill="none" stroke="{t['emerald']}" stroke-width="1.3"/>
        <circle cx="0" cy="0" r="11" fill="{t['blue']}" fill-opacity="0.22" stroke="{t['blue']}" stroke-width="1.2"/>
        <circle cx="-3" cy="-1.5" r="1.5" fill="{t['emerald']}"/>
        <circle cx="3" cy="-1.5" r="1.5" fill="{t['emerald']}"/>
        <path d="M -3.5 3.5 Q 0 6, 3.5 3.5" fill="none" stroke="{t['emerald']}" stroke-width="1.2" stroke-linecap="round"/>
      </g>
      <g transform="translate(324, 86)">
        <rect x="0" y="-32" width="6" height="32" rx="3" fill="{t['blue']}" class="eqb1"/>
        <rect x="10" y="-32" width="6" height="32" rx="3" fill="{t['cyan']}" class="eqb2"/>
        <rect x="20" y="-32" width="6" height="32" rx="3" fill="{t['emerald']}" class="eqb3"/>
        <rect x="30" y="-32" width="6" height="32" rx="3" fill="{t['blue']}" class="eqb4"/>
        <rect x="40" y="-32" width="6" height="32" rx="3" fill="{t['emerald']}" class="eqb5"/>
        <rect x="50" y="-32" width="6" height="32" rx="3" fill="{t['cyan']}" class="eqb6"/>
        <rect x="60" y="-32" width="6" height="32" rx="3" fill="{t['blue']}" class="eqb7"/>
      </g>
    """
    return _card_shell(
        theme_name, t, f"csq-{theme_name}", t["blue"], badge, "squad-chat",
        "Slack self-hosted onde times e agentes IA colaboram.",
        "Voice com IA própria, Android APK e +2 PRs no upstream.",
        ["TypeScript", "Voice AI", "Android", "MCP"],
        scene, css,
    )


def render_card_vale_dos_ecos(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    badge = f"CONTRIBUIDOR · {m['vde_commits']}c / {m['vde_prs']} PRs" if m["vde_total"] else "CONTRIBUIDOR"
    css = f"""
      @keyframes vde-hero-{theme_name} {{
        0%, 100% {{ transform: translate(86px, 68px); }}
        33% {{ transform: translate(148px, 62px); }}
        66% {{ transform: translate(120px, 84px); }}
      }}
      @keyframes vde-ai-{theme_name} {{
        0%, 100% {{ transform: translate(234px, 78px); }}
        40% {{ transform: translate(268px, 58px); }}
        75% {{ transform: translate(250px, 86px); }}
      }}
      @keyframes vde-hp-{theme_name} {{ 0%, 100% {{ transform: scaleX(0.92); }} 50% {{ transform: scaleX(0.46); }} }}
      @keyframes vde-river-{theme_name} {{ from {{ stroke-dashoffset: 24; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes vde-spark-{theme_name} {{ 0%, 100% {{ transform: translateY(0px); opacity: 0.9; }} 50% {{ transform: translateY(-10px); opacity: 0.15; }} }}
      @keyframes vde-boss-{theme_name} {{ 0%, 100% {{ transform: translateY(0px); }} 50% {{ transform: translateY(-3px); }} }}
      .vde-h {{ animation: vde-hero-{theme_name} 5.5s ease-in-out infinite; }}
      .vde-a {{ animation: vde-ai-{theme_name} 4.9s ease-in-out infinite; }}
      .vde-hp {{ animation: vde-hp-{theme_name} 3.2s ease-in-out infinite; }}
      .vde-riv {{ animation: vde-river-{theme_name} 1.4s linear infinite; }}
      .vde-sp {{ animation: vde-spark-{theme_name} 2.1s ease-in-out infinite; }}
      .vde-b {{ animation: vde-boss-{theme_name} 2.4s ease-in-out infinite; }}
    """
    scene = f"""
      <!-- Sky & terrain -->
      <rect x="14" y="14" width="404" height="98" fill="{'#0c1e1a' if theme_name == 'dark' else '#dff5ec'}"/>
      <!-- Subtle tile grid -->
      <g stroke="{t['emerald']}" stroke-opacity="0.12" stroke-width="0.6">
        <line x1="14" y1="54" x2="418" y2="54"/><line x1="14" y1="74" x2="418" y2="74"/><line x1="14" y1="94" x2="418" y2="94"/>
        <line x1="74" y1="34" x2="74" y2="112"/><line x1="154" y1="34" x2="154" y2="112"/><line x1="234" y1="34" x2="234" y2="112"/><line x1="314" y1="34" x2="314" y2="112"/>
      </g>
      <!-- Flowing river -->
      <path d="M 180 34 C 195 58, 165 76, 198 112 L 222 112 C 190 78, 222 58, 204 34 Z" fill="{t['cyan']}" fill-opacity="0.32"/>
      <path d="M 192 36 C 206 60, 178 78, 208 110" fill="none" stroke="{t['cyan']}" stroke-width="1.4" stroke-dasharray="6 6" class="vde-riv"/>
      <!-- Trees -->
      <g transform="translate(46, 56)"><polygon points="0,-16 -10,4 10,4" fill="{t['emerald']}" fill-opacity="0.55"/><rect x="-2" y="4" width="4" height="6" fill="#7c5c3e"/></g>
      <g transform="translate(36, 82)"><polygon points="0,-14 -9,4 9,4" fill="{t['emerald']}" fill-opacity="0.45"/><rect x="-2" y="4" width="4" height="5" fill="#7c5c3e"/></g>
      <g transform="translate(388, 66)"><polygon points="0,-16 -10,4 10,4" fill="{t['emerald']}" fill-opacity="0.55"/><rect x="-2" y="4" width="4" height="6" fill="#7c5c3e"/></g>
      <!-- Stone forge/tower -->
      <rect x="292" y="44" width="24" height="28" rx="2" fill="{t['surface2']}" stroke="{t['border_strong']}" stroke-width="1"/>
      <polygon points="288,44 304,32 320,44" fill="{t['amber']}" fill-opacity="0.75"/>
      <rect x="300" y="58" width="8" height="14" rx="1" fill="{t['amber']}" fill-opacity="0.5"/>

      <!-- Boss Wolf/Guardian with HP bar -->
      <g transform="translate(342, 80)">
        <g class="vde-b">
          <ellipse cx="0" cy="14" rx="14" ry="4" fill="#000000" fill-opacity="0.28"/>
          <polygon points="-13,8 -8,-10 0,-3 8,-10 13,8 0,13" fill="{t['rose']}" stroke="#ffffff" stroke-opacity="0.35" stroke-width="1"/>
          <circle cx="-4.5" cy="0" r="1.8" fill="{t['amber']}"/>
          <circle cx="4.5" cy="0" r="1.8" fill="{t['amber']}"/>
        </g>
        <rect x="-20" y="-22" width="40" height="5" rx="2.5" fill="{t['card']}" stroke="{t['border']}" stroke-width="0.6"/>
        <g transform="translate(-19, -21)"><rect class="vde-hp" x="0" y="0" width="38" height="3" rx="1.5" fill="{t['rose']}"/></g>
        <text x="0" y="-25" text-anchor="middle" class="mono" font-size="6.8" font-weight="700" fill="{t['rose']}">LOBO ALFA</text>
      </g>

      <!-- Magic sparks -->
      <circle cx="176" cy="74" r="2.2" fill="{t['amber']}" class="vde-sp"/>
      <circle cx="298" cy="40" r="2" fill="{t['emerald']}" class="vde-sp" style="animation-delay:0.8s;"/>
      <circle cx="326" cy="64" r="2" fill="{t['cyan']}" class="vde-sp" style="animation-delay:0.4s;"/>

      <!-- Human Hero sprite -->
      <g class="vde-h">
        <rect x="-6" y="-8" width="12" height="14" rx="3" fill="{t['blue']}" stroke="#ffffff" stroke-width="1"/>
        <circle cx="0" cy="-12" r="5" fill="#fde68a" stroke="{t['blue']}" stroke-width="1"/>
        <line x1="7" y1="0" x2="14" y2="-11" stroke="#e2e8f0" stroke-width="2" stroke-linecap="round"/>
      </g>

      <!-- MCP AI Agent sprite -->
      <g class="vde-a">
        <rect x="-7" y="-9" width="14" height="12" rx="4" fill="{t['emerald']}" stroke="#09101a" stroke-width="1"/>
        <circle cx="-2.5" cy="-3.5" r="1.4" fill="#09101a"/>
        <circle cx="2.5" cy="-3.5" r="1.4" fill="#09101a"/>
        <line x1="0" y1="-9" x2="0" y2="-14" stroke="{t['emerald']}" stroke-width="1.4"/>
        <circle cx="0" cy="-15" r="2" fill="{t['cyan']}"/>
      </g>

      <!-- Top HUD bar -->
      <rect x="20" y="19" width="392" height="18" rx="5" fill="{t['card']}" fill-opacity="0.88" stroke="{t['border']}" stroke-width="0.8"/>
      <circle cx="30" cy="28" r="2.6" fill="{t['emerald']}"/>
      <text x="38" y="31" class="mono" font-size="8" font-weight="700" fill="{t['text']}">WEBGL · 60FPS · WEB AUDIO + 32 SFX</text>
      <text x="404" y="31" text-anchor="end" class="mono" font-size="7.8" font-weight="700" fill="{t['emerald']}">MCP WORLD</text>
    """
    return _card_shell(
        theme_name, t, f"cvde-{theme_name}", t["emerald"], badge, "vale-dos-ecos",
        "MMO-RPG 2D onde humanos e agentes MCP jogam juntos.",
        "GPU/WebGL, áudio procedural, minimapa 1:1 e Dokploy/R2.",
        ["Go", "WebGL", "Web Audio", "MCP"],
        scene, css,
    )


def render_card_gabe_whats(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    css = f"""
      @keyframes gw-eye-{theme_name} {{ 0%, 84%, 94%, 100% {{ transform: scaleY(1); }} 89% {{ transform: scaleY(0.12); }} }}
      @keyframes gw-pkt-{theme_name} {{ from {{ stroke-dashoffset: 68; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes gw-spin-{theme_name} {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
      @keyframes gw-cell-{theme_name} {{ 0%, 100% {{ opacity: 0.25; }} 45% {{ opacity: 1; }} }}
      @keyframes gw-chk-{theme_name} {{ 0%, 100% {{ opacity: 0.4; }} 50% {{ opacity: 1; }} }}
      .gw-e {{ animation: gw-eye-{theme_name} 4.2s ease-in-out infinite; }}
      .gw-p {{ animation: gw-pkt-{theme_name} 1.6s linear infinite; }}
      .gw-s {{ animation: gw-spin-{theme_name} 8s linear infinite; }}
      .gw-c {{ animation: gw-cell-{theme_name} 2.4s ease-in-out infinite; }}
      .gw-k {{ animation: gw-chk-{theme_name} 1.8s ease-in-out infinite; }}
    """
    cells: list[str] = []
    # 22 glowing MCP tool cells (6+6+6+4)
    for i in range(22):
        row = i // 6
        col = i % 6
        cx = 280 + col * 19
        cy = 42 + row * 14
        col_hex = [t["cyan"], t["emerald"], t["blue"], t["amber"]][i % 4]
        delay = f"{(i * 0.11):.2f}s"
        cells.append(f'<rect x="{cx}" y="{cy}" width="14" height="9" rx="2.5" fill="{col_hex}" class="gw-c" style="animation-delay:{delay};"/>')

    scene = f"""
      <!-- Mini stylized Go Gopher mascot -->
      <g transform="translate(66, 68)">
        <circle cx="-18" cy="-22" r="7" fill="{t['cyan']}"/>
        <circle cx="18" cy="-22" r="7" fill="{t['cyan']}"/>
        <rect x="-22" y="-22" width="44" height="48" rx="20" fill="{t['cyan']}" stroke="#ffffff" stroke-opacity="0.35" stroke-width="1"/>
        <g transform="translate(-8, -6)"><g class="gw-e"><circle cx="0" cy="0" r="6.5" fill="#ffffff"/><circle cx="1.5" cy="0" r="2.8" fill="#0f172a"/></g></g>
        <g transform="translate(8, -6)"><g class="gw-e"><circle cx="0" cy="0" r="6.5" fill="#ffffff"/><circle cx="1.5" cy="0" r="2.8" fill="#0f172a"/></g></g>
        <ellipse cx="0" cy="7" rx="8" ry="5" fill="#e2f8ff"/>
        <ellipse cx="0" cy="4.5" rx="3.2" ry="2.2" fill="#0f172a"/>
        <rect x="-3" y="9" width="6" height="5" rx="1" fill="#ffffff"/>
      </g>

      <!-- WhatsApp green bubble with glowing double check -->
      <rect x="98" y="29" width="66" height="28" rx="7" fill="{t['emerald']}" fill-opacity="0.2" stroke="{t['emerald']}" stroke-width="1"/>
      <text x="106" y="45" class="mono" font-size="8.2" font-weight="700" fill="{t['text']}">msg.in</text>
      <text x="157" y="49" text-anchor="end" class="mono gw-k" font-size="8.5" font-weight="800" fill="{t['emerald']}">✓✓</text>

      <!-- Energy wire through rotating HMAC shield -->
      <line x1="94" y1="68" x2="268" y2="68" stroke="{t['cyan']}" stroke-opacity="0.28" stroke-width="3"/>
      <line x1="94" y1="68" x2="268" y2="68" stroke="{t['cyan']}" stroke-width="2" stroke-dasharray="14 54" class="gw-p"/>
      <g transform="translate(198, 68)">
        <circle class="gw-s" cx="0" cy="0" r="22" fill="none" stroke="{t['amber']}" stroke-opacity="0.65" stroke-width="1.3" stroke-dasharray="6 5"/>
        <path d="M 0 -13 L 11 -8 L 11 2 C 11 9, 6 13, 0 16 C -6 13, -11 9, -11 2 L -11 -8 Z" fill="{t['surface']}" stroke="{t['emerald']}" stroke-width="1.4"/>
        <text x="0" y="3.5" text-anchor="middle" class="mono" font-size="6.4" font-weight="700" fill="{t['emerald']}">HMAC</text>
      </g>

      <!-- 22 MCP Tools grid -->
      <rect x="270" y="22" width="136" height="82" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="0.9"/>
      <text x="280" y="35" class="mono" font-size="8.1" font-weight="700" fill="{t['cyan']}">22 MCP TOOLS</text>
      <text x="396" y="35" text-anchor="end" class="mono" font-size="7.5" fill="{t['dim']}">STATELESS</text>
      {"".join(cells)}
    """
    return _card_shell(
        theme_name, t, f"cgw-{theme_name}", t["cyan"], "AUTOR · OPENAPI 3.1", "gabe-whats",
        "Gateway WhatsApp (whatsmeow), SSE e webhooks HMAC.",
        "Servidor MCP stateless (stdio / Streamable HTTP).",
        ["Go", "Huma v2", "MCP", "Docker"],
        scene, css,
    )


def render_card_meet_transcription(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    badge = f"AUTOR · {m['mt_stars']}★" if m["mt_stars"] else "AUTOR · OPEN-SOURCE"
    css = f"""
      @keyframes mt-rec-{theme_name} {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.2; }} }}
      @keyframes mt-bar-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.25); }} 50% {{ transform: scaleY(1); }} }}
      @keyframes mt-pkt-{theme_name} {{ from {{ stroke-dashoffset: 62; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes mt-line-{theme_name} {{ 0% {{ transform: scaleX(0.15); }} 65%, 100% {{ transform: scaleX(1); }} }}
      .mt-r {{ animation: mt-rec-{theme_name} 1.3s ease-in-out infinite; }}
      .mt-p {{ animation: mt-pkt-{theme_name} 1.6s linear infinite; }}
      .mt-l {{ animation: mt-line-{theme_name} 3.2s ease-in-out infinite; }}
      .mt-b {{ animation: mt-bar-{theme_name} 0.9s ease-in-out infinite; }}
    """
    bars: list[str] = []
    for i in range(11):
        bx = i * 9
        dur = f"{0.65 + (i % 4) * 0.16:.2f}s"
        delay = f"{i * 0.08:.2f}s"
        c = t["violet"] if i % 2 == 0 else t["blue"]
        bars.append(f'<rect x="{bx}" y="-28" width="5.5" height="28" rx="2.5" fill="{c}" class="mt-b" style="animation-duration:{dur}; animation-delay:{delay};"/>')

    scene = f"""
      <!-- Left: MEET.MP4 player -->
      <rect x="24" y="24" width="128" height="78" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <circle cx="37" cy="37" r="3.2" fill="{t['rose']}" class="mt-r"/>
      <text x="45" y="40" class="mono" font-size="8.2" font-weight="700" fill="{t['text']}">MEET.MP4</text>
      <text x="142" y="40" text-anchor="end" class="mono" font-size="7.2" fill="{t['dim']}">REC</text>
      <g transform="translate(38, 86)">
        {"".join(bars)}
      </g>

      <!-- Center pipeline bridge -->
      <line x1="152" y1="63" x2="278" y2="63" stroke="{t['violet']}" stroke-opacity="0.3" stroke-width="3"/>
      <line x1="152" y1="63" x2="278" y2="63" stroke="{t['violet']}" stroke-width="2" stroke-dasharray="12 50" class="mt-p"/>
      <rect x="176" y="49" width="76" height="28" rx="7" fill="{t['card']}" stroke="{t['violet']}" stroke-width="1.2"/>
      <text x="214" y="61" text-anchor="middle" class="mono" font-size="7.5" font-weight="700" fill="{t['violet']}">REDIS · ASR</text>
      <text x="214" y="71" text-anchor="middle" class="mono" font-size="6.8" fill="{t['dim']}">WHISPER CPU</text>

      <!-- Right: transcript.txt being typed -->
      <rect x="278" y="22" width="128" height="82" rx="8" fill="{t['surface']}" stroke="{t['emerald']}" stroke-opacity="0.55" stroke-width="1"/>
      <text x="289" y="37" class="mono" font-size="8.1" font-weight="700" fill="{t['emerald']}">transcript.txt</text>
      <g transform="translate(289, 48)"><rect class="mt-l" x="0" y="0" width="96" height="4.5" rx="2" fill="{t['muted']}"/></g>
      <g transform="translate(289, 59)"><rect class="mt-l" style="animation-delay:0.35s;" x="0" y="0" width="84" height="4.5" rx="2" fill="{t['muted']}"/></g>
      <g transform="translate(289, 70)"><rect class="mt-l" style="animation-delay:0.7s;" x="0" y="0" width="102" height="4.5" rx="2" fill="{t['muted']}"/></g>
      <g transform="translate(289, 81)"><rect class="mt-l" style="animation-delay:1.05s;" x="0" y="0" width="66" height="4.5" rx="2" fill="{t['violet']}"/></g>
      <rect x="348" y="88" width="50" height="12" rx="6" fill="{t['emerald']}" fill-opacity="0.22"/>
      <text x="373" y="96.8" text-anchor="middle" class="mono" font-size="6.6" font-weight="700" fill="{t['emerald']}">TXT READY</text>
    """
    return _card_shell(
        theme_name, t, f"cmt-{theme_name}", t["violet"], badge, "meet-transcription",
        "Pipeline multiusuário de transcrição Google Meet.",
        "API/worker, fila Redis, Deepgram/Whisper CPU-only.",
        ["Python", "FastAPI", "Redis", "PostgreSQL"],
        scene, css,
    )


def render_card_excalidash_v2(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    badge = f"AUTOR · {m['ex_stars']}★" if m["ex_stars"] else "AUTOR · OPEN-SOURCE"
    css = f"""
      @keyframes ex-draw-{theme_name} {{ 0%, 10% {{ stroke-dashoffset: 160; }} 60%, 100% {{ stroke-dashoffset: 0; }} }}
      @keyframes ex-cur1-{theme_name} {{
        0%, 100% {{ transform: translate(124px, 76px); }}
        50% {{ transform: translate(168px, 84px); }}
      }}
      @keyframes ex-cur2-{theme_name} {{
        0%, 100% {{ transform: translate(252px, 82px); }}
        50% {{ transform: translate(248px, 32px); }}
      }}
      .ex-d {{ animation: ex-draw-{theme_name} 3.6s ease-in-out infinite; }}
      .ex-c1 {{ animation: ex-cur1-{theme_name} 4.2s ease-in-out infinite; }}
      .ex-c2 {{ animation: ex-cur2-{theme_name} 3.8s ease-in-out infinite; }}
    """
    dots: list[str] = []
    for dy in range(28, 108, 16):
        for dx in range(28, 410, 18):
            dots.append(f'<circle cx="{dx}" cy="{dy}" r="0.9" fill="{t["dim"]}" fill-opacity="0.32"/>')

    scene = f"""
      <!-- Infinite whiteboard dot grid -->
      {"".join(dots)}

      <!-- Hand-drawn architecture shapes drawn live via stroke-dashoffset -->
      <rect x="44" y="42" width="76" height="40" rx="6" fill="{t['surface']}" stroke="{t['amber']}" stroke-width="1.6" stroke-dasharray="160" class="ex-d"/>
      <text x="82" y="65" text-anchor="middle" class="mono" font-size="8.8" font-weight="700" fill="{t['text']}">Client</text>

      <path d="M 120 62 Q 145 55, 168 62" fill="none" stroke="{t['amber']}" stroke-width="1.6" stroke-dasharray="160" class="ex-d"/>
      <polygon points="169,62 162,58 162,66" fill="{t['amber']}"/>

      <rect x="172" y="42" width="78" height="40" rx="6" fill="{t['surface']}" stroke="{t['blue']}" stroke-width="1.6" stroke-dasharray="160" class="ex-d"/>
      <text x="211" y="65" text-anchor="middle" class="mono" font-size="8.8" font-weight="700" fill="{t['text']}">API · MCP</text>

      <path d="M 250 54 Q 278 44, 302 44" fill="none" stroke="{t['blue']}" stroke-width="1.5" stroke-dasharray="160" class="ex-d"/>
      <path d="M 250 70 Q 278 82, 302 82" fill="none" stroke="{t['emerald']}" stroke-width="1.5" stroke-dasharray="160" class="ex-d"/>

      <rect x="304" y="28" width="84" height="30" rx="6" fill="{t['surface']}" stroke="{t['blue']}" stroke-width="1.4"/>
      <text x="346" y="46" text-anchor="middle" class="mono" font-size="8.2" font-weight="700" fill="{t['blue']}">Postgres</text>

      <rect x="304" y="68" width="84" height="30" rx="6" fill="{t['surface']}" stroke="{t['emerald']}" stroke-width="1.4"/>
      <text x="346" y="86" text-anchor="middle" class="mono" font-size="8.2" font-weight="700" fill="{t['emerald']}">OIDC Keys</text>

      <!-- Collaborative cursors -->
      <g class="ex-c1">
        <polygon points="0,0 0,12 3.5,9 8,9" fill="{t['blue']}" stroke="#ffffff" stroke-width="0.7"/>
        <rect x="8" y="8" width="38" height="12" rx="4" fill="{t['blue']}"/>
        <text x="27" y="16.5" text-anchor="middle" class="mono" font-size="6.8" font-weight="700" fill="#ffffff">Gabriel</text>
      </g>
      <g class="ex-c2">
        <polygon points="0,0 0,12 3.5,9 8,9" fill="{t['emerald']}" stroke="#09101a" stroke-width="0.7"/>
        <rect x="8" y="8" width="34" height="12" rx="4" fill="{t['emerald']}"/>
        <text x="25" y="16.5" text-anchor="middle" class="mono" font-size="6.8" font-weight="700" fill="#09101a">Agent</text>
      </g>

      <rect x="24" y="20" width="90" height="16" rx="8" fill="{t['card']}" fill-opacity="0.9" stroke="{t['amber']}" stroke-opacity="0.5" stroke-width="0.8"/>
      <text x="69" y="30.5" text-anchor="middle" class="mono" font-size="7.2" font-weight="700" fill="{t['amber']}">OIDC · API KEYS</text>
    """
    return _card_shell(
        theme_name, t, f"cex-{theme_name}", t["amber"], badge, "excalidash-v2",
        "Dashboard self-hosted para Excalidraw com colaboração.",
        "PostgreSQL, autenticação OIDC, API keys, MCP e GHCR.",
        ["TypeScript", "PostgreSQL", "OIDC", "MCP"],
        scene, css,
    )


def _gear_path(outer_r: float, inner_r: float, teeth: int) -> str:
    pts: list[str] = []
    step = (2.0 * math.pi) / (teeth * 2)
    for i in range(teeth * 2):
        r = outer_r if i % 2 == 0 else inner_r
        ang = i * step
        pts.append(f"{r * math.cos(ang):.2f},{r * math.sin(ang):.2f}")
    return "M " + " L ".join(pts) + " Z"


def render_card_private_lab(theme_name: str, t: dict[str, Any], m: dict[str, Any]) -> str:
    css = f"""
      @keyframes pl-cw-{theme_name} {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
      @keyframes pl-ccw-{theme_name} {{ from {{ transform: rotate(360deg); }} to {{ transform: rotate(0deg); }} }}
      @keyframes pl-pulse-{theme_name} {{ 0%, 100% {{ opacity: 0.45; }} 50% {{ opacity: 1; }} }}
      @keyframes pl-pkt-{theme_name} {{ from {{ stroke-dashoffset: 38; }} to {{ stroke-dashoffset: 0; }} }}
      .pl-cw {{ animation: pl-cw-{theme_name} 9s linear infinite; }}
      .pl-ccw {{ animation: pl-ccw-{theme_name} 6.5s linear infinite; }}
      .pl-p {{ animation: pl-pulse-{theme_name} 2.2s ease-in-out infinite; }}
      .pl-k {{ animation: pl-pkt-{theme_name} 1.5s linear infinite; }}
    """
    big_gear = _gear_path(25, 19, 10)
    small_gear = _gear_path(16, 12, 7)

    scene = f"""
      <!-- Left: ResisCore interlocking industrial gears -->
      <rect x="24" y="22" width="184" height="82" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="0.9"/>
      <text x="34" y="36" class="mono" font-size="8" font-weight="700" fill="{t['amber']}">RESISCORE · GO + VUE 3</text>
      <g transform="translate(82, 72)">
        <g class="pl-cw">
          <path d="{big_gear}" fill="{t['amber']}" fill-opacity="0.28" stroke="{t['amber']}" stroke-width="1.4"/>
          <circle cx="0" cy="0" r="7" fill="{t['card']}" stroke="{t['amber']}" stroke-width="1.3"/>
        </g>
      </g>
      <g transform="translate(122, 62)">
        <g class="pl-ccw">
          <path d="{small_gear}" fill="{t['rose']}" fill-opacity="0.28" stroke="{t['rose']}" stroke-width="1.3"/>
          <circle cx="0" cy="0" r="4.5" fill="{t['card']}" stroke="{t['rose']}" stroke-width="1.1"/>
        </g>
      </g>
      <!-- Mini output order bar -->
      <rect x="148" y="52" width="50" height="40" rx="5" fill="{t['card']}" stroke="{t['border']}" stroke-width="0.9"/>
      <rect x="155" y="60" width="36" height="4" rx="2" fill="{t['amber']}"/>
      <rect x="155" y="70" width="26" height="3.5" rx="1.5" fill="{t['muted']}"/>
      <rect x="155" y="79" width="32" height="3.5" rx="1.5" fill="{t['emerald']}"/>

      <!-- Right: NotebookLM API isolated sessions -->
      <rect x="224" y="22" width="184" height="82" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="0.9"/>
      <text x="234" y="36" class="mono" font-size="8" font-weight="700" fill="{t['rose']}">NOTEBOOKLM API</text>
      <rect x="336" y="26" width="64" height="14" rx="7" fill="{t['rose']}" fill-opacity="0.2" class="pl-p"/>
      <text x="368" y="35.5" text-anchor="middle" class="mono" font-size="6.4" font-weight="700" fill="{t['rose']}">DEFAULT-DENY</text>

      <rect x="234" y="48" width="46" height="44" rx="6" fill="{t['card']}" stroke="{t['blue']}" stroke-width="1.1"/>
      <text x="257" y="66" text-anchor="middle" class="mono" font-size="7" font-weight="700" fill="{t['blue']}">ACCT 1</text>
      <text x="257" y="80" text-anchor="middle" class="mono" font-size="6.4" fill="{t['dim']}">isolated</text>

      <rect x="293" y="48" width="46" height="44" rx="6" fill="{t['card']}" stroke="{t['emerald']}" stroke-width="1.1"/>
      <text x="316" y="66" text-anchor="middle" class="mono" font-size="7" font-weight="700" fill="{t['emerald']}">ACCT 2</text>
      <text x="316" y="80" text-anchor="middle" class="mono" font-size="6.4" fill="{t['dim']}">isolated</text>

      <rect x="352" y="48" width="46" height="44" rx="6" fill="{t['card']}" stroke="{t['violet']}" stroke-width="1.1"/>
      <text x="375" y="66" text-anchor="middle" class="mono" font-size="7" font-weight="700" fill="{t['violet']}">ACCT 3</text>
      <text x="375" y="80" text-anchor="middle" class="mono" font-size="6.4" fill="{t['dim']}">isolated</text>

      <line x1="257" y1="42" x2="257" y2="48" stroke="{t['blue']}" stroke-width="2" stroke-dasharray="6 12" class="pl-k"/>
      <line x1="316" y1="42" x2="316" y2="48" stroke="{t['emerald']}" stroke-width="2" stroke-dasharray="6 12" class="pl-k" style="animation-delay:0.4s;"/>
      <line x1="375" y1="42" x2="375" y2="48" stroke="{t['violet']}" stroke-width="2" stroke-dasharray="6 12" class="pl-k" style="animation-delay:0.8s;"/>
    """
    return _card_shell(
        theme_name, t, f"cpl-{theme_name}", t["rose"], "EM DEV & PRIVADO · CASE NO SITE", "ResisCore & NotebookLM API",
        "ResisCore: motor de cálculo e ordens fabris (Go + Vue 3).",
        "NotebookLM API: jobs assíncronos e isolamento por conta.",
        ["Go", "Vue 3", "FastAPI", "PostgreSQL"],
        scene, css,
    )


def render_live_pipeline(theme_name: str, t: dict[str, Any]) -> str:
    gid = f"lp3-{theme_name}"
    top_nodes = [
        ("01 · INPUT", "WhatsApp · Slack · Drive · 2D", t["blue"], "0s"),
        ("02 · API & AUTH", "Go · FastAPI · OIDC · HMAC", t["cyan"], "0.75s"),
        ("03 · AGENTES", "LLM · RAG · 22+ Tools · n8n", t["emerald"], "1.5s"),
        ("04 · SAÍDA REAL", "Voz · WebGL · TXT · Webhooks", t["amber"], "2.25s"),
    ]
    infra_nodes = [
        ("Redis Queues", "filas · retries · locks", t["emerald"]),
        ("PostgreSQL + pgvector", "persistência · RAG · cache", t["blue"]),
        ("Docker · Dokploy · CI", "GitLab/GH · 35m → <5m", t["violet"]),
        ("Cloudflare R2", "backup · ~1s → 5–20ms", t["cyan"]),
    ]
    proof_pills = [
        ("n8n · 20.798 execs (1,43s)", t["emerald"]),
        ("CI/CD · 35m → <5m (12 repos)", t["blue"]),
        ("k6 · 2,5M reqs / 30m", t["amber"]),
        ("R2 · ~1s → 5–20ms", t["cyan"]),
    ]

    xs = [29, 241, 453, 665]
    bw = 186

    # Internal micro-animations for the 4 top stages
    micro_svgs = [
        # Stage 1: webhook signal ripples
        f'<g transform="translate(190, 82)"><circle class="lp-ping" cx="0" cy="0" r="6" fill="none" stroke="{t["blue"]}" stroke-width="1.4"/><circle cx="0" cy="0" r="3" fill="{t["blue"]}"/></g>',
        # Stage 2: auth scan + OK badge
        f'<rect x="380" y="64" width="32" height="14" rx="7" fill="{t["cyan"]}" fill-opacity="0.2" class="led" style="animation-delay:0.75s;"/>'
        f'<text x="396" y="73.5" text-anchor="middle" class="mono" font-size="7" font-weight="700" fill="{t["cyan"]}">OK</text>',
        # Stage 3: neural triad
        f'<g transform="translate(614, 73)"><line x1="-10" y1="5" x2="0" y2="-6" stroke="{t["emerald"]}" stroke-width="1"/><line x1="0" y1="-6" x2="10" y2="5" stroke="{t["emerald"]}" stroke-width="1"/><line x1="-10" y1="5" x2="10" y2="5" stroke="{t["emerald"]}" stroke-width="1"/>'
        f'<circle cx="-10" cy="5" r="2.6" fill="{t["emerald"]}" class="led"/><circle cx="0" cy="-6" r="2.6" fill="{t["cyan"]}" class="led" style="animation-delay:0.4s;"/><circle cx="10" cy="5" r="2.6" fill="{t["emerald"]}" class="led" style="animation-delay:0.8s;"/></g>',
        # Stage 4: delivery mini eq
        f'<g transform="translate(814, 81)"><rect x="0" y="-16" width="4" height="16" rx="2" fill="{t["amber"]}" class="lpeq1"/>'
        f'<rect x="6" y="-16" width="4" height="16" rx="2" fill="{t["emerald"]}" class="lpeq2"/>'
        f'<rect x="12" y="-16" width="4" height="16" rx="2" fill="{t["amber"]}" class="lpeq3"/>'
        f'<rect x="18" y="-16" width="4" height="16" rx="2" fill="{t["cyan"]}" class="lpeq2"/></g>',
    ]

    horiz_svg: list[str] = []
    vert_svg: list[str] = []
    top_svg: list[str] = []
    infra_svg: list[str] = []
    proof_svg: list[str] = []

    for i, ((title, sub, color, delay), x) in enumerate(zip(top_nodes, xs)):
        top_svg.append(
            f"""
    <g>
      <rect x="{x}" y="52" width="{bw}" height="74" rx="10" fill="{t['surface']}" stroke="{color}" stroke-opacity="0.35" stroke-width="1.2" class="stage-wave" style="animation-delay:{delay};"/>
      <rect x="{x + 1}" y="53" width="{bw - 2}" height="3.2" rx="1.5" fill="{color}"/>
      <text x="{x + 13}" y="75" class="mono" font-size="9.8" font-weight="700" fill="{t['text']}" letter-spacing="0.4">{escape(title)}</text>
      <line x1="{x + 13}" y1="88" x2="{x + bw - 13}" y2="88" stroke="{t['border']}" stroke-width="1"/>
      <text x="{x + 13}" y="110" class="sans" font-size="10.8" fill="{t['muted']}">{escape(sub)}</text>
      {micro_svgs[i]}
    </g>"""
        )

        cx = x + bw / 2
        vert_svg.append(
            f"""
    <line x1="{cx:.0f}" y1="126" x2="{cx:.0f}" y2="162" stroke="{color}" stroke-opacity="0.22" stroke-width="4.5"/>
    <line x1="{cx:.0f}" y1="126" x2="{cx:.0f}" y2="162" stroke="{color}" stroke-width="2.2" stroke-dasharray="10 26" class="flow-down" style="animation-delay:{delay};"/>"""
        )

        if i < len(xs) - 1:
            x1, x2 = x + bw + 2, xs[i + 1] - 2
            horiz_svg.append(
                f"""
    <line x1="{x1}" y1="89" x2="{x2}" y2="89" stroke="{t['emerald']}" stroke-opacity="0.2" stroke-width="5"/>
    <line x1="{x1}" y1="89" x2="{x2}" y2="89" stroke="{t['emerald']}" stroke-width="2.4" stroke-dasharray="12 32" class="flow-right" style="animation-delay:{delay};"/>
    <polygon points="{x2},89 {x2 - 5.5},84.5 {x2 - 5.5},93.5" fill="{t['emerald']}"/>"""
            )

    for i, ((title, sub, color), x) in enumerate(zip(infra_nodes, xs)):
        infra_svg.append(
            f"""
    <g>
      <rect x="{x}" y="162" width="{bw}" height="54" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <circle cx="{x + 14}" cy="183" r="3" fill="{color}" class="led" style="animation-delay:{i * 0.4:.1f}s;"/>
      <text x="{x + 24}" y="186" class="mono" font-size="10.2" font-weight="700" fill="{t['text']}">{escape(title)}</text>
      <text x="{x + 14}" y="204" class="mono" font-size="9.5" fill="{t['dim']}">{escape(sub)}</text>
    </g>"""
        )
        if i < len(xs) - 1:
            x1, x2 = x + bw + 2, xs[i + 1] - 2
            infra_svg.append(
                f"""
    <line x1="{x1}" y1="189" x2="{x2}" y2="189" stroke="{t['blue']}" stroke-opacity="0.22" stroke-width="4.5"/>
    <line x1="{x1}" y1="189" x2="{x2}" y2="189" stroke="{t['blue']}" stroke-width="2" stroke-dasharray="10 30" class="flow-left"/>"""
            )

    px = 29
    pw_list = [208, 210, 188, 180]
    for i, ((label, color), pw) in enumerate(zip(proof_pills, pw_list)):
        proof_svg.append(
            f"""
    <rect x="{px}" y="236" width="{pw}" height="30" rx="8" fill="{t['surface']}" stroke="{color}" stroke-opacity="0.4" stroke-width="1"/>
    <circle cx="{px + 13}" cy="251" r="2.8" fill="{color}" class="led" style="animation-delay:{i * 0.35:.2f}s;"/>
    <text x="{px + 23}" y="254.5" class="mono" font-size="9.8" font-weight="600" fill="{t['text']}">{escape(label)}</text>"""
        )
        px += pw + 12

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="288" viewBox="0 0 880 288" role="img" aria-label="Arquitetura em movimento e provas de produção 2026">
  <title>Arquitetura em movimento e provas de produção</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="287" rx="16"/>
    </clipPath>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes lp3-right-{theme_name} {{ from {{ stroke-dashoffset: 44; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes lp3-left-{theme_name} {{ from {{ stroke-dashoffset: 0; }} to {{ stroke-dashoffset: 40; }} }}
      @keyframes lp3-down-{theme_name} {{ from {{ stroke-dashoffset: 36; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes lp3-led-{theme_name} {{ 0%, 100% {{ opacity: 0.35; }} 30% {{ opacity: 1; }} 60% {{ opacity: 0.55; }} }}
      @keyframes lp3-wave-{theme_name} {{ 0%, 100% {{ stroke-opacity: 0.28; }} 25% {{ stroke-opacity: 0.95; }} 55% {{ stroke-opacity: 0.35; }} }}
      @keyframes lp3-ping-{theme_name} {{ 0% {{ transform: scale(0.7); opacity: 0.9; }} 100% {{ transform: scale(2.1); opacity: 0; }} }}
      @keyframes lp3-eq-{theme_name} {{ 0%, 100% {{ transform: scaleY(0.3); }} 50% {{ transform: scaleY(1); }} }}
      .flow-right {{ animation: lp3-right-{theme_name} 1.2s linear infinite; }}
      .flow-left {{ animation: lp3-left-{theme_name} 1.6s linear infinite; }}
      .flow-down {{ animation: lp3-down-{theme_name} 1.35s linear infinite; }}
      .led {{ animation: lp3-led-{theme_name} 2.8s ease-in-out infinite; }}
      .stage-wave {{ animation: lp3-wave-{theme_name} 3s ease-in-out infinite; }}
      .lp-ping {{ animation: lp3-ping-{theme_name} 1.9s ease-out infinite; }}
      .lpeq1 {{ animation: lp3-eq-{theme_name} 0.9s ease-in-out infinite; }}
      .lpeq2 {{ animation: lp3-eq-{theme_name} 0.75s ease-in-out 0.2s infinite; }}
      .lpeq3 {{ animation: lp3-eq-{theme_name} 1.05s ease-in-out 0.35s infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        * {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="287" rx="16" fill="{t['card']}"/>
    <text x="29" y="31" class="mono" font-size="10.2" font-weight="700" fill="{t['dim']}" letter-spacing="0.9">ARQUITETURA EM MOVIMENTO · FLUXO DE AGENTES &amp; PROVAS DE PRODUÇÃO</text>
    <circle cx="776" cy="27.5" r="3" fill="{t['emerald']}" class="led"/>
    <text x="785" y="31" class="mono" font-size="10" font-weight="600" fill="{t['emerald']}">sinais ao vivo</text>

    {"".join(horiz_svg)}
    {"".join(vert_svg)}
    {"".join(top_svg)}
    {"".join(infra_svg)}

    <line x1="29" y1="226" x2="851" y2="226" stroke="{t['border']}" stroke-width="1" stroke-dasharray="3 4"/>
    {"".join(proof_svg)}
  </g>

  <rect x="0.5" y="0.5" width="879" height="287" rx="16" fill="none" stroke="{t['border']}" stroke-width="1.2"/>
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
    gid = f"tr3-{theme_name}"
    rank = m["rank"]
    rank_level = rank["level"]
    rank_pct = rank["percentile"]
    rank_progress = rank["progress"]

    rank_r = 32.0
    rank_circ = 2.0 * math.pi * rank_r
    rank_dash = (rank_progress / 100.0) * rank_circ

    tier_list = ["C", "B-", "B", "B+", "A", "A+", "S"]
    active_tier = rank_level if rank_level in tier_list else ("B" if rank_level == "C+" else "A")
    if rank_level == "C+":
        active_tier = "C"
    elif rank_level == "A-":
        active_tier = "B+"

    tier_chips: list[str] = []
    tx = 122
    for tr in tier_list:
        is_active = tr == active_tier
        cw = 16 if len(tr) == 1 else 21
        if is_active:
            tier_chips.append(
                f'<rect x="{tx}" y="109" width="{cw}" height="15" rx="3.5" fill="{t["emerald"]}" fill-opacity="0.24" stroke="{t["emerald"]}" stroke-width="0.9"/>'
                f'<text x="{tx + cw / 2:.1f}" y="119.5" text-anchor="middle" class="mono" font-size="7.4" font-weight="800" fill="{t["emerald"]}">{tr}</text>'
            )
        else:
            tier_chips.append(
                f'<text x="{tx + cw / 2:.1f}" y="119.5" text-anchor="middle" class="mono" font-size="7" fill="{t["dim"]}">{tr}</text>'
            )
        tx += cw + 1

    # 5 KPI cards beside Rank banner
    kpis = [
        ("Contrib.", str(m["total_contributions"]), t["emerald"]),
        ("Commits", str(m["commits"]), t["text"]),
        ("PRs", str(m["prs"]), t["blue"]),
        ("Stars", str(m["stars"]), t["amber"]),
        ("Issues", str(m["issues"]), t["violet"]),
    ]
    kpi_svg: list[str] = []
    kx0 = 282
    kw = 106
    kgap = 10
    for idx, (label, val, color) in enumerate(kpis):
        x = kx0 + idx * (kw + kgap)
        kpi_svg.append(
            f"""
    <rect x="{x}" y="46" width="{kw}" height="68" rx="9" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="{x + 12}" y="79" class="sans" font-size="22" font-weight="800" fill="{color}">{escape(val)}</text>
    <text x="{x + 12}" y="97" class="mono" font-size="9.2" fill="{t['dim']}">{escape(label)}</text>
    <rect x="{x + 12}" y="106" width="{kw - 24}" height="3" rx="1.5" fill="{t['surface2']}"/>
    <rect x="{x + 12}" y="106" width="{(kw - 24) * 0.72:.1f}" height="3" rx="1.5" fill="{color}" class="kpi-bar" style="animation-delay:{idx * 0.25:.2f}s;"/>"""
        )

    # 52-week heatmap
    weeks = m["calendar_weeks"]
    hx0, hy0 = 40.0, 198.0
    cell, cgap = 8.8, 2.2
    grid_w = len(weeks) * cell + max(len(weeks) - 1, 0) * cgap
    grid_h = 7 * cell + 6 * cgap

    heat_cells: list[str] = []
    for wi, week in enumerate(weeks):
        days = week.get("contributionDays") or []
        for di, day in enumerate(days[:7]):
            cnt = int(day.get("contributionCount") or 0)
            cx = hx0 + wi * (cell + cgap)
            cy = hy0 + di * (cell + cgap)
            heat_cells.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="2" fill="{t["heat"][heat_level(cnt)]}"/>'
            )

    legend_squares = [
        f'<rect x="{698 + li * 13}" y="236" width="9.5" height="9.5" rx="2" fill="{color}"/>'
        for li, color in enumerate(t["heat"])
    ]

    # Active repo radar
    active_repos = m["active_repos"]
    max_score = max((r["score"] for r in active_repos), default=1)
    radar_rows: list[str] = []
    for idx, rec in enumerate(active_repos):
        ry = 330 + idx * 21
        bar_w = max(6.0, (rec["score"] / max_score) * 140.0)
        rc = theme_lang_color(rec["language"], rec["color"], t)
        parts = []
        if rec["commits"]:
            parts.append(f"{rec['commits']}c")
        if rec["prs"]:
            parts.append(f"{rec['prs']} PR")
        label = rec["label"][:22] + ".." if len(rec["label"]) > 24 else rec["label"]
        radar_rows.append(
            f"""
    <circle cx="32" cy="{ry - 3.5}" r="4" fill="{escape(rc)}"/>
    <text x="44" y="{ry}" class="mono" font-size="10.4" font-weight="600" fill="{t['text']}">{escape(label)}</text>
    <rect x="228" y="{ry - 6.5}" width="140" height="6" rx="3" fill="{t['surface2']}"/>
    <rect x="228" y="{ry - 6.5}" width="{bar_w:.1f}" height="6" rx="3" fill="{escape(rc)}" class="kpi-bar" style="animation-delay:{idx * 0.2:.2f}s;"/>
    <text x="470" y="{ry}" text-anchor="end" class="mono" font-size="10" fill="{t['muted']}">{escape(" · ".join(parts))}</text>"""
        )

    # Languages animated donut
    languages = m["languages"]
    donut_r = 38.0
    circum = 2.0 * math.pi * donut_r
    donut_segs: list[str] = []
    lang_legend: list[str] = []
    offset = 0.0
    total_pct = sum(item["pct"] for item in languages) or 100.0
    for idx, lang in enumerate(languages):
        lc = theme_lang_color(lang["name"], lang["color"], t)
        seg_len = (lang["pct"] / total_pct) * circum
        gap_adj = max(0.0, seg_len - 1.5) if len(languages) > 1 else seg_len
        donut_segs.append(
            f'<circle cx="0" cy="0" r="{donut_r:.1f}" fill="none" stroke="{escape(lc)}" '
            f'stroke-width="11" stroke-dasharray="{gap_adj:.2f} {circum:.2f}" stroke-dashoffset="{-offset:.2f}"/>'
        )
        offset += seg_len
        ly = 330 + idx * 21
        lang_legend.append(
            f"""
    <circle cx="642" cy="{ly - 3.5}" r="4.2" fill="{escape(lc)}"/>
    <text x="655" y="{ly}" class="sans" font-size="11.6" font-weight="600" fill="{t['text']}">{escape(lang['name'])}</text>
    <text x="844" y="{ly}" text-anchor="end" class="mono" font-size="10.8" fill="{t['muted']}">{lang['pct']:.1f}%</text>"""
        )

    last_week_start = escape(str(m["last_week_start"]))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="444" viewBox="0 0 880 444" role="img" aria-label="GitHub Rank {escape(rank_level)}, Telemetry, Heatmap de 52 semanas, Radar e Linguagens">
  <title>GitHub Rank {escape(rank_level)} e Telemetry</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="879" height="443" rx="16"/>
    </clipPath>
    <clipPath id="{gid}-heatclip">
      <rect x="{hx0:.1f}" y="{hy0:.1f}" width="{grid_w:.1f}" height="{grid_h:.1f}" rx="4"/>
    </clipPath>
    <radialGradient id="{gid}-rankglow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="{0.26 if theme_name == 'dark' else 0.16}"/>
      <stop offset="100%" stop-color="{t['surface']}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="{gid}-heatscan" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['emerald']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{t['emerald']}" stop-opacity="{0.30 if theme_name == 'dark' else 0.20}"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0"/>
    </linearGradient>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes tr3-scan-{theme_name} {{ 0% {{ transform: translateX(-80px); }} 100% {{ transform: translateX({grid_w + 80:.0f}px); }} }}
      @keyframes tr3-spin-{theme_name} {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
      @keyframes tr3-dot-{theme_name} {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
      @keyframes tr3-glow-{theme_name} {{ 0%, 100% {{ opacity: 0.72; }} 50% {{ opacity: 1; }} }}
      .heat-beam {{ animation: tr3-scan-{theme_name} 7s linear infinite; }}
      .ring-spin {{ animation: tr3-spin-{theme_name} 22s linear infinite; }}
      .donut-spin {{ animation: tr3-spin-{theme_name} 28s linear infinite; }}
      .sync-dot {{ animation: tr3-dot-{theme_name} 2.2s ease-in-out infinite; }}
      .kpi-bar {{ animation: tr3-glow-{theme_name} 2.8s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{
        * {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="879" height="443" rx="16" fill="{t['card']}"/>

    <text x="26" y="30" class="mono" font-size="10.2" font-weight="700" fill="{t['dim']}" letter-spacing="0.9">AVALIAÇÃO &amp; GITHUB TELEMETRY · 12 MESES</text>
    <circle cx="678" cy="26.5" r="3" fill="{t['emerald']}" class="sync-dot"/>
    <text x="687" y="30" class="mono" font-size="10" font-weight="600" fill="{t['emerald']}">synced via GitHub Actions</text>

    <!-- GitHub Rank Rating Banner -->
    <rect x="26" y="46" width="244" height="112" rx="12" fill="{t['surface']}" stroke="{t['emerald']}" stroke-opacity="0.45" stroke-width="1.2"/>
    <g transform="translate(74, 102)">
      <circle cx="0" cy="0" r="46" fill="url(#{gid}-rankglow)" class="kpi-bar"/>
      <circle class="ring-spin" cx="0" cy="0" r="39" fill="none" stroke="{t['cyan']}" stroke-opacity="0.55" stroke-width="1.1" stroke-dasharray="6 6"/>
      <circle cx="0" cy="0" r="{rank_r:.1f}" fill="none" stroke="{t['surface2']}" stroke-width="6.5"/>
      <g transform="rotate(-90)">
        <circle cx="0" cy="0" r="{rank_r:.1f}" fill="none" stroke="{t['emerald']}" stroke-width="6.5"
                stroke-dasharray="{rank_dash:.2f} {rank_circ:.2f}" stroke-linecap="round"/>
      </g>
      <text x="0" y="9" text-anchor="middle" class="sans" font-size="25" font-weight="800" fill="{t['text']}">{escape(rank_level)}</text>
    </g>
    <text x="122" y="69" class="mono" font-size="9.5" font-weight="700" fill="{t['emerald']}" letter-spacing="0.6">GITHUB RANK</text>
    <text x="122" y="91" class="sans" font-size="16" font-weight="800" fill="{t['text']}">Top {rank_pct:.0f}%</text>
    <text x="256" y="91" text-anchor="end" class="mono" font-size="9.5" fill="{t['dim']}">{rank_progress:.0f} pts</text>
    {"".join(tier_chips)}
    <text x="122" y="143" class="mono" font-size="8.2" fill="{t['dim']}">commits · PRs · stars</text>

    <!-- 5 KPI strip -->
    {"".join(kpi_svg)}

    <!-- Summary bar below KPIs -->
    <rect x="282" y="124" width="570" height="34" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="298" y="144.5" class="mono" font-size="9.8" fill="{t['muted']}">
      <tspan fill="{t['emerald']}" font-weight="700">{int(m['active_days'])} dias ativos</tspan> (12m)  ·  pico: <tspan fill="{t['text']}" font-weight="700">{int(m['peak_week'])}/sem</tspan>  ·  última sem.: <tspan fill="{t['text']}" font-weight="700">{int(m['last_week'])}</tspan>  ·  sem. de {last_week_start}
    </text>

    <!-- 52-week Heatmap -->
    <rect x="26" y="170" width="826" height="112" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="40" y="188" class="mono" font-size="9.6" font-weight="700" fill="{t['dim']}" letter-spacing="0.6">HEATMAP DE CONTRIBUIÇÕES (52 SEMANAS)</text>
    <text x="838" y="188" text-anchor="end" class="mono" font-size="9.3" fill="{t['muted']}">fórmula padrão calculateRank</text>

    <g clip-path="url(#{gid}-heatclip)">
      {"".join(heat_cells)}
      <rect class="heat-beam" x="{hx0:.1f}" y="{hy0:.1f}" width="64" height="{grid_h:.1f}" fill="url(#{gid}-heatscan)"/>
    </g>

    <line x1="636" y1="199" x2="636" y2="270" stroke="{t['border']}" stroke-width="1"/>
    <text x="656" y="216" class="mono" font-size="9.5" fill="{t['dim']}">DIAS ATIVOS (12M)</text>
    <text x="836" y="216" text-anchor="end" class="mono" font-size="11.5" font-weight="700" fill="{t['emerald']}">{int(m['active_days'])}</text>
    <text x="691" y="243.5" text-anchor="end" class="mono" font-size="9" fill="{t['dim']}">Menos</text>
    {"".join(legend_squares)}
    <text x="766" y="243.5" class="mono" font-size="9" fill="{t['dim']}">Mais</text>
    <text x="656" y="266" class="mono" font-size="9.2" fill="{t['dim']}">followers: {int(m['followers'])} · reviews: {int(m['reviews'])}</text>

    <!-- Lower Left: Active repo radar -->
    <text x="26" y="307" class="mono" font-size="10" font-weight="700" fill="{t['dim']}" letter-spacing="0.7">ONDE EU MAIS CONTRIBUÍ · COMMITS + PRS</text>
    {"".join(radar_rows)}

    <line x1="494" y1="296" x2="494" y2="416" stroke="{t['border']}" stroke-width="1"/>

    <!-- Lower Right: Animated Languages Donut -->
    <text x="518" y="307" class="mono" font-size="10" font-weight="700" fill="{t['dim']}" letter-spacing="0.7">LINGUAGENS · CÓDIGO PRÓPRIO</text>
    <text x="844" y="307" text-anchor="end" class="mono" font-size="9.5" fill="{t['dim']}">sem forks</text>

    <g transform="translate(570, 368) rotate(-90)">
      {"".join(donut_segs)}
    </g>
    <g transform="translate(570, 368)">
      <circle class="donut-spin" cx="0" cy="0" r="26" fill="none" stroke="{t['border_strong']}" stroke-width="1.2" stroke-dasharray="4 4"/>
      <text x="0" y="-2" text-anchor="middle" class="mono" font-size="9.2" font-weight="700" fill="{t['text']}">CORE</text>
      <text x="0" y="9" text-anchor="middle" class="mono" font-size="7.6" fill="{t['emerald']}">STACK</text>
    </g>

    {"".join(lang_legend)}

    <line x1="26" y1="423" x2="852" y2="423" stroke="{t['border']}" stroke-width="1"/>
    <text x="440" y="436" text-anchor="middle" class="mono" font-size="9.2" fill="{t['dim']}">GitHub GraphQL API · Rank real via Actions · zero serviços externos (sem Vercel / sem shields)</text>
  </g>

  <rect x="0.5" y="0.5" width="879" height="443" rx="16" fill="none" stroke="{t['border']}" stroke-width="1.2"/>
</svg>
"""


def render_link_portfolio(theme_name: str, t: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="218" height="38" viewBox="0 0 218 38" role="img" aria-label="Portfólio sampaiodev.com.br">
  <title>Portfólio sampaiodev.com.br</title>
  <defs>
    <style>
      @keyframes lp-pulse-{theme_name} {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.45; }} }}
      .lp-dot {{ animation: lp-pulse-{theme_name} 2.4s ease-in-out infinite; }}
      @media (prefers-reduced-motion: reduce) {{ .lp-dot {{ animation: none; }} }}
    </style>
  </defs>
  <rect x="0.5" y="0.5" width="217" height="37" rx="9" fill="{t['surface']}" stroke="{t['emerald']}" stroke-opacity="0.65" stroke-width="1.2"/>
  <g transform="translate(15, 11)" fill="none" stroke="{t['emerald']}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" class="lp-dot">
    <circle cx="8" cy="8" r="6.5"/>
    <path d="M1.8 8h12.4M8 1.5c1.8 1.9 2.7 4.1 2.7 6.5S9.8 12.6 8 14.5C6.2 12.6 5.3 10.4 5.3 8S6.2 3.4 8 1.5z"/>
  </g>
  <text x="40" y="23" font-family="{FONT_MONO}" font-size="12" font-weight="700" fill="{t['text']}">sampaiodev.com.br</text>
  <text x="202" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="{t['emerald']}">↗</text>
</svg>
"""


def render_link_linkedin(theme_name: str, t: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="144" height="38" viewBox="0 0 144 38" role="img" aria-label="LinkedIn Gabriel Sampaio">
  <title>LinkedIn Gabriel Sampaio</title>
  <rect x="0.5" y="0.5" width="143" height="37" rx="9" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="1.2"/>
  <rect x="14" y="10" width="18" height="18" rx="4" fill="{t['blue']}"/>
  <text x="23" y="23" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="800" fill="#ffffff">in</text>
  <text x="42" y="23" font-family="{FONT_SANS}" font-size="12.5" font-weight="700" fill="{t['text']}">LinkedIn</text>
  <text x="129" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['dim']}">↗</text>
</svg>
"""


def render_link_instagram(theme_name: str, t: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="178" height="38" viewBox="0 0 178 38" role="img" aria-label="Instagram @sampaiodev_">
  <title>Instagram @sampaiodev_</title>
  <rect x="0.5" y="0.5" width="177" height="37" rx="9" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="1.2"/>
  <g transform="translate(15, 11)" fill="none" stroke="{t['muted']}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="1" y="1" width="14" height="14" rx="4"/>
    <circle cx="8" cy="8" r="3.2"/>
    <circle cx="11.8" cy="4.2" r="0.7" fill="{t['muted']}" stroke="none"/>
  </g>
  <text x="40" y="23" font-family="{FONT_MONO}" font-size="12" font-weight="600" fill="{t['text']}">@sampaiodev_</text>
  <text x="163" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['dim']}">↗</text>
</svg>
"""


def build_all_assets(metrics: dict[str, Any]) -> dict[str, str]:
    outputs: dict[str, str] = {}
    for theme_name, palette in THEMES.items():
        outputs[f"hero-stage-{theme_name}.svg"] = render_hero_stage(theme_name, palette, metrics)
        outputs[f"link-portfolio-{theme_name}.svg"] = render_link_portfolio(theme_name, palette)
        outputs[f"link-linkedin-{theme_name}.svg"] = render_link_linkedin(theme_name, palette)
        outputs[f"link-instagram-{theme_name}.svg"] = render_link_instagram(theme_name, palette)
        outputs[f"card-squad-chat-{theme_name}.svg"] = render_card_squad_chat(theme_name, palette, metrics)
        outputs[f"card-vale-dos-ecos-{theme_name}.svg"] = render_card_vale_dos_ecos(theme_name, palette, metrics)
        outputs[f"card-gabe-whats-{theme_name}.svg"] = render_card_gabe_whats(theme_name, palette, metrics)
        outputs[f"card-meet-transcription-{theme_name}.svg"] = render_card_meet_transcription(theme_name, palette, metrics)
        outputs[f"card-excalidash-v2-{theme_name}.svg"] = render_card_excalidash_v2(theme_name, palette, metrics)
        outputs[f"card-private-lab-{theme_name}.svg"] = render_card_private_lab(theme_name, palette, metrics)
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
    parser = argparse.ArgumentParser(description="Generate v3 animated GitHub Profile README SVG assets.")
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
    rk = metrics["rank"]
    print(
        f"Generated {len(outputs)} SVGs in {args.output_dir} | "
        f"rank={rk['level']} (top {rk['percentile']:.1f}%) | "
        f"contributions={metrics['total_contributions']}, commits={metrics['commits']}, "
        f"prs={metrics['prs']}, reviews={metrics['reviews']}, issues={metrics['issues']}, "
        f"stars={metrics['stars']}, followers={metrics['followers']}, active_days={metrics['active_days']} | "
        f"languages=[{langs_summary}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
