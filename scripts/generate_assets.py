#!/usr/bin/env python3
"""Generate themed SVG profile assets for gabedsam01/gabedsam01 from GitHub GraphQL API.

Uses only Python 3 standard library. Emits dark and light variants aligned with
the sampaiodev.com.br design system and writes files atomically only after data
collection and XML validation succeed.
"""

from __future__ import annotations

import argparse
import json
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

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#080b0f",
        "card": "#0d131a",
        "surface": "#111a22",
        "surface2": "#16212b",
        "border": "#1e2c38",
        "border_strong": "#2a3c4a",
        "text": "#e8eef4",
        "muted": "#9fb2c2",
        "dim": "#6f8497",
        "accent": "#21f08a",
        "accent_strong": "#00d976",
        "accent2": "#3aa0ff",
        "accent2_strong": "#1f7fe0",
        "warning": "#ffc857",
        "grid_opacity": "0.06",
        "pill_bg": "#111a22",
        "dot_dim": "#334454",
    },
    "light": {
        "bg": "#f8fafc",
        "card": "#ffffff",
        "surface": "#f1f5f9",
        "surface2": "#e2e8f0",
        "border": "#d8e1ea",
        "border_strong": "#cbd5e1",
        "text": "#0f172a",
        "muted": "#475569",
        "dim": "#64748b",
        "accent": "#059669",
        "accent_strong": "#047857",
        "accent2": "#2563eb",
        "accent2_strong": "#1d4ed8",
        "warning": "#d97706",
        "grid_opacity": "0.05",
        "pill_bg": "#f1f5f9",
        "dot_dim": "#cbd5e1",
    },
}

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        name
        isPrivate
        stargazerCount
        forkCount
        pushedAt
        primaryLanguage {
          name
          color
        }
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
    }
  }
}
"""

FALLBACK_LANG_COLORS = {
    "TypeScript": "#3178c6",
    "Python": "#3572A5",
    "JavaScript": "#f1e05a",
    "Go": "#00ADD8",
    "HTML": "#e34c26",
    "CSS": "#663399",
    "Shell": "#89e051",
    "Makefile": "#427819",
    "Dockerfile": "#384d54",
    "Outros": "#6f8497",
}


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
    contrib = user["contributionsCollection"]
    calendar = contrib["contributionCalendar"]
    repos_conn = user["repositories"]
    repos = repos_conn.get("nodes") or []

    total_contributions = int(calendar["totalContributions"])
    commits = int(contrib["totalCommitContributions"]) + int(contrib.get("restrictedContributionsCount") or 0)
    prs = int(contrib["totalPullRequestContributions"])
    issues = int(contrib["totalIssueContributions"])
    stars = sum(int(repo.get("stargazerCount") or 0) for repo in repos)
    own_repos = int(repos_conn["totalCount"])

    weeks_raw = calendar.get("weeks") or []
    recent_weeks = weeks_raw[-26:] if len(weeks_raw) >= 26 else weeks_raw
    weekly_series: list[dict[str, Any]] = []
    for week in recent_weeks:
        total = sum(int(day.get("contributionCount") or 0) for day in (week.get("contributionDays") or []))
        weekly_series.append({"firstDay": week.get("firstDay", ""), "count": total})

    if not weekly_series:
        weekly_series = [{"firstDay": "", "count": 0}]

    peak_week = max(item["count"] for item in weekly_series)
    last_week = weekly_series[-1]["count"]
    last_week_start = weekly_series[-1]["firstDay"] or "n/d"

    # Aggregate language bytes across owned non-fork repositories.
    lang_totals: dict[str, dict[str, Any]] = {}
    for repo in repos:
        edges = (repo.get("languages") or {}).get("edges") or []
        for edge in edges:
            size = int(edge.get("size") or 0)
            node = edge.get("node") or {}
            name = node.get("name")
            if not name or size <= 0:
                continue
            color = node.get("color") or FALLBACK_LANG_COLORS.get(name, "#6f8497")
            if name not in lang_totals:
                lang_totals[name] = {"name": name, "size": 0, "color": color}
            lang_totals[name]["size"] += size

    total_bytes = sum(item["size"] for item in lang_totals.values())
    sorted_langs = sorted(lang_totals.values(), key=lambda x: x["size"], reverse=True)

    languages: list[dict[str, Any]] = []
    if total_bytes > 0:
        if len(sorted_langs) > 4:
            top = sorted_langs[:4]
            other_size = sum(item["size"] for item in sorted_langs[4:])
            for item in top:
                pct = (item["size"] / total_bytes) * 100.0
                languages.append({"name": item["name"], "color": item["color"], "size": item["size"], "pct": pct})
            if other_size > 0:
                languages.append(
                    {
                        "name": "Outros",
                        "color": "#6f8497",
                        "size": other_size,
                        "pct": (other_size / total_bytes) * 100.0,
                    }
                )
        else:
            for item in sorted_langs:
                pct = (item["size"] / total_bytes) * 100.0
                languages.append({"name": item["name"], "color": item["color"], "size": item["size"], "pct": pct})

    return {
        "login": user.get("login", DEFAULT_USERNAME),
        "total_contributions": total_contributions,
        "commits": commits,
        "prs": prs,
        "issues": issues,
        "stars": stars,
        "own_repos": own_repos,
        "weekly_series": weekly_series,
        "peak_week": peak_week,
        "last_week": last_week,
        "last_week_start": last_week_start,
        "languages": languages,
    }


def render_hero(theme_name: str, t: dict[str, str]) -> str:
    gid = f"hero-{theme_name}"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="224" viewBox="0 0 840 224" role="img" aria-label="Gabriel Sampaio — Desenvolvedor de Software">
  <title>Gabriel Sampaio — Desenvolvedor de Software</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="839" height="223" rx="14"/>
    </clipPath>
    <linearGradient id="{gid}-topbar" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent']}"/>
      <stop offset="55%" stop-color="{t['accent2']}"/>
      <stop offset="100%" stop-color="{t['accent2']}" stop-opacity="0.15"/>
    </linearGradient>
    <linearGradient id="{gid}-glow" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['accent']}" stop-opacity="{0.09 if theme_name == 'dark' else 0.05}"/>
      <stop offset="45%" stop-color="{t['card']}" stop-opacity="0"/>
      <stop offset="100%" stop-color="{t['accent2']}" stop-opacity="{0.08 if theme_name == 'dark' else 0.04}"/>
    </linearGradient>
    <pattern id="{gid}-grid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="{t['text']}" stroke-width="0.6" stroke-opacity="{t['grid_opacity']}"/>
    </pattern>
    <style>
      .sans {{ font-family: {FONT_SANS}; }}
      .mono {{ font-family: {FONT_MONO}; }}
      @keyframes pulse-{theme_name} {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .pulse-dot {{
        animation: pulse-{theme_name} 2.6s ease-in-out infinite;
      }}
      @media (prefers-reduced-motion: reduce) {{
        .pulse-dot {{ animation: none; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="839" height="223" rx="14" fill="{t['card']}"/>
    <rect x="0" y="0" width="840" height="224" fill="url(#{gid}-grid)"/>
    <rect x="0" y="0" width="840" height="224" fill="url(#{gid}-glow)"/>
    <rect x="0" y="0" width="840" height="3" fill="url(#{gid}-topbar)"/>

    <!-- Left status pill -->
    <rect x="34" y="28" width="336" height="24" rx="12" fill="{t['pill_bg']}" stroke="{t['border']}" stroke-width="1"/>
    <circle class="pulse-dot" cx="48" cy="40" r="3.5" fill="{t['accent']}"/>
    <text x="60" y="43.5" class="mono" font-size="10.5" fill="{t['muted']}" letter-spacing="0.2">sampaiodev · backend · automações · ia &amp; infra</text>

    <!-- Primary identity -->
    <text x="34" y="96" class="sans" font-size="35" font-weight="700" fill="{t['text']}" letter-spacing="-0.6">Gabriel Sampaio</text>
    <text x="34" y="122" class="sans" font-size="14" font-weight="600" fill="{t['accent2']}">Desenvolvedor de Software · Python, TypeScript e Go</text>

    <!-- Short positioning -->
    <text x="34" y="152" class="sans" font-size="13" fill="{t['muted']}">APIs, agentes de IA/MCP, automações de produção e infra Linux</text>
    <text x="34" y="171" class="sans" font-size="13" fill="{t['muted']}">que saem do manual e sobrevivem fora da máquina local.</text>

    <!-- Footer metadata -->
    <text x="34" y="200" class="mono" font-size="10.5" fill="{t['dim']}">Itaquaquecetuba, SP · ADS (cursando) · Inglês avançado</text>

    <!-- Right runtime.spec card -->
    <rect x="546" y="28" width="260" height="168" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <line x1="546" y1="58" x2="806" y2="58" stroke="{t['border']}" stroke-width="1"/>
    <circle cx="564" cy="43" r="3.5" fill="{t['dot_dim']}"/>
    <circle cx="576" cy="43" r="3.5" fill="{t['dot_dim']}"/>
    <circle cx="588" cy="43" r="3.5" fill="{t['accent']}"/>
    <text x="602" y="46.5" class="mono" font-size="10.5" fill="{t['dim']}">runtime.spec</text>
    <text x="790" y="46.5" text-anchor="end" class="mono" font-size="9.5" fill="{t['accent']}">v2026</text>

    <text x="564" y="86" class="mono" font-size="11.5" fill="{t['dim']}">core</text>
    <text x="626" y="86" class="mono" font-size="11.5" fill="{t['text']}">Python · Go · TS</text>

    <text x="564" y="114" class="mono" font-size="11.5" fill="{t['dim']}">ai/mcp</text>
    <text x="626" y="114" class="mono" font-size="11.5" fill="{t['text']}">Agents · RAG · n8n</text>

    <text x="564" y="142" class="mono" font-size="11.5" fill="{t['dim']}">infra</text>
    <text x="626" y="142" class="mono" font-size="11.5" fill="{t['text']}">Docker · AWS · CI/CD</text>

    <line x1="564" y1="158" x2="788" y2="158" stroke="{t['border']}" stroke-width="1" stroke-dasharray="3,3"/>
    <text x="564" y="178" class="mono" font-size="11.5" fill="{t['dim']}">focus</text>
    <text x="626" y="178" class="mono" font-size="11.5" font-weight="600" fill="{t['accent']}">Prova &gt; promessa</text>
  </g>

  <rect x="0.5" y="0.5" width="839" height="223" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def render_link_portfolio(theme_name: str, t: dict[str, str]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="214" height="36" viewBox="0 0 214 36" role="img" aria-label="Portfólio sampaiodev.com.br">
  <title>Portfólio sampaiodev.com.br</title>
  <rect x="0.5" y="0.5" width="213" height="35" rx="8" fill="{t['surface']}" stroke="{t['accent']}" stroke-opacity="0.55" stroke-width="1"/>
  <g transform="translate(14, 10)" fill="none" stroke="{t['accent']}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="8" cy="8" r="6.5"/>
    <path d="M1.8 8h12.4M8 1.5c1.8 1.9 2.7 4.1 2.7 6.5S9.8 12.6 8 14.5C6.2 12.6 5.3 10.4 5.3 8S6.2 3.4 8 1.5z"/>
  </g>
  <text x="38" y="22" font-family="{FONT_MONO}" font-size="12" font-weight="600" fill="{t['text']}">sampaiodev.com.br</text>
  <text x="198" y="22" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="{t['accent']}">↗</text>
</svg>
"""


def render_link_linkedin(theme_name: str, t: dict[str, str]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="140" height="36" viewBox="0 0 140 36" role="img" aria-label="LinkedIn Gabriel Sampaio">
  <title>LinkedIn Gabriel Sampaio</title>
  <rect x="0.5" y="0.5" width="139" height="35" rx="8" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="1"/>
  <rect x="13" y="9" width="18" height="18" rx="4" fill="{t['accent2']}"/>
  <text x="22" y="22" text-anchor="middle" font-family="{FONT_SANS}" font-size="11.5" font-weight="700" fill="#ffffff">in</text>
  <text x="41" y="22" font-family="{FONT_SANS}" font-size="12.5" font-weight="600" fill="{t['text']}">LinkedIn</text>
  <text x="125" y="22" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['dim']}">↗</text>
</svg>
"""


def render_link_instagram(theme_name: str, t: dict[str, str]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="174" height="36" viewBox="0 0 174 36" role="img" aria-label="Instagram @sampaiodev_">
  <title>Instagram @sampaiodev_</title>
  <rect x="0.5" y="0.5" width="173" height="35" rx="8" fill="{t['surface']}" stroke="{t['border_strong']}" stroke-width="1"/>
  <g transform="translate(14, 10)" fill="none" stroke="{t['muted']}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="1" y="1" width="14" height="14" rx="4"/>
    <circle cx="8" cy="8" r="3.2"/>
    <circle cx="11.8" cy="4.2" r="0.7" fill="{t['muted']}" stroke="none"/>
  </g>
  <text x="38" y="22" font-family="{FONT_MONO}" font-size="12" font-weight="500" fill="{t['text']}">@sampaiodev_</text>
  <text x="159" y="22" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['dim']}">↗</text>
</svg>
"""


def render_architecture(theme_name: str, t: dict[str, str]) -> str:
    stages = [
        ("01 · ENTRADA", t["dim"], ["Webhooks · REST", "Drive · WhatsApp", "OAuth · HMAC"]),
        ("02 · API & AUTH", t["accent2"], ["FastAPI · Go", "NestJS · OIDC", "OpenAPI · Schema"]),
        ("03 · FILA & DADOS", t["accent2"], ["Redis · Queues", "PostgreSQL", "pgvector · Cache"]),
        ("04 · WORKERS & IA", t["accent"], ["Agentes · RAG", "MCP · n8n", "Whisper · Deepgram"]),
        ("05 · OPERAÇÃO", t["accent"], ["Docker · Dokploy", "GitLab / GH CI", "/health · Logs"]),
    ]

    blocks_svg: list[str] = []
    start_x = 29
    block_w = 142
    block_h = 104
    gap = 18
    block_y = 50
    clip_id = f"arch-{theme_name}"

    for idx, (title, bar_color, lines) in enumerate(stages):
        x = start_x + idx * (block_w + gap)
        line_items = []
        for l_idx, text in enumerate(lines):
            ly = block_y + 49 + l_idx * 19
            line_items.append(
                f'<text x="{x + 12}" y="{ly}" font-family="{FONT_SANS}" font-size="11.2" fill="{t["muted"]}">{escape(text)}</text>'
            )
        blocks_svg.append(
            f"""
    <g>
      <rect x="{x}" y="{block_y}" width="{block_w}" height="{block_h}" rx="9" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="{x + 1}" y="{block_y + 1}" width="{block_w - 2}" height="3" rx="1.5" fill="{bar_color}"/>
      <text x="{x + 12}" y="{block_y + 24}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700" fill="{t['text']}" letter-spacing="0.3">{escape(title)}</text>
      <line x1="{x + 12}" y1="{block_y + 33}" x2="{x + block_w - 12}" y2="{block_y + 33}" stroke="{t['border']}" stroke-width="1"/>
      {"".join(line_items)}
    </g>"""
        )

        if idx < len(stages) - 1:
            ax1 = x + block_w + 2
            ax2 = x + block_w + gap - 3
            ay = block_y + block_h / 2
            blocks_svg.append(
                f"""
    <g>
      <line x1="{ax1}" y1="{ay:.1f}" x2="{ax2 - 4}" y2="{ay:.1f}" stroke="{t['border_strong']}" stroke-width="1.5"/>
      <polygon points="{ax2},{ay:.1f} {ax2 - 6},{ay - 4:.1f} {ax2 - 6},{ay + 4:.1f}" fill="{t['accent']}"/>
    </g>"""
            )

    invariants = [
        (30, "Retries &amp; deduplicação"),
        (292, "Logs JSON sem segredos"),
        (560, "Deploy reproduzível (Docker / IaC)"),
    ]
    invariants_svg = []
    for ix, label in invariants:
        invariants_svg.append(
            f"""
    <circle cx="{ix + 5}" cy="189" r="3" fill="{t['accent']}"/>
    <text x="{ix + 14}" y="192.5" font-family="{FONT_MONO}" font-size="10.5" fill="{t['muted']}">{label}</text>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="214" viewBox="0 0 840 214" role="img" aria-label="Pipeline de produção — arquitetura de referência">
  <title>Pipeline de produção — arquitetura de referência</title>
  <defs>
    <clipPath id="{clip_id}-clip">
      <rect x="0.5" y="0.5" width="839" height="213" rx="14"/>
    </clipPath>
  </defs>
  <g clip-path="url(#{clip_id}-clip)">
    <rect x="0.5" y="0.5" width="839" height="213" rx="14" fill="{t['card']}"/>
    <text x="29" y="30" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" fill="{t['dim']}" letter-spacing="0.8">PIPELINE DE PRODUÇÃO · ARQUITETURA DE REFERÊNCIA</text>
    <text x="811" y="30" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t['accent']}">observabilidade · resiliência</text>

    {"".join(blocks_svg)}

    <line x1="29" y1="170" x2="811" y2="170" stroke="{t['border']}" stroke-width="1"/>
    {"".join(invariants_svg)}
  </g>
  <rect x="0.5" y="0.5" width="839" height="213" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def build_sparkline_paths(
    series: list[dict[str, Any]],
    x0: float,
    y0: float,
    width: float,
    height: float,
) -> tuple[str, str, float, float]:
    counts = [int(item["count"]) for item in series]
    n = len(counts)
    max_val = max(max(counts), 1)

    pts: list[tuple[float, float]] = []
    for i, val in enumerate(counts):
        px = x0 + (width * i / (n - 1)) if n > 1 else x0 + width / 2
        py = y0 + height - (val / max_val) * (height - 4)
        pts.append((px, py))

    if n == 1:
        line_d = f"M {x0:.1f} {pts[0][1]:.1f} L {x0 + width:.1f} {pts[0][1]:.1f}"
        area_d = f"{line_d} L {x0 + width:.1f} {y0 + height:.1f} L {x0:.1f} {y0 + height:.1f} Z"
        return line_d, area_d, pts[0][0], pts[0][1]

    # Monotone-clamped cubic Bezier path so curves never dip below the baseline.
    line_parts = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    min_y = y0
    max_y = y0 + height
    for i in range(n - 1):
        p1 = pts[i]
        p2 = pts[i + 1]
        dx = p2[0] - p1[0]
        cp1x = p1[0] + dx * 0.42
        cp2x = p2[0] - dx * 0.42
        cp1y = max(min_y, min(max_y, p1[1]))
        cp2y = max(min_y, min(max_y, p2[1]))
        line_parts.append(f"C {cp1x:.1f} {cp1y:.1f}, {cp2x:.1f} {cp2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")

    line_d = " ".join(line_parts)
    area_d = f"{line_d} L {pts[-1][0]:.1f} {y0 + height:.1f} L {pts[0][0]:.1f} {y0 + height:.1f} Z"
    return line_d, area_d, pts[-1][0], pts[-1][1]


def render_telemetry(theme_name: str, t: dict[str, str], metrics: dict[str, Any]) -> str:
    gid = f"tel-{theme_name}"

    kpis = [
        ("Contribuições", f"{metrics['total_contributions']}", t["accent"]),
        ("Commits", f"{metrics['commits']}", t["text"]),
        ("Pull Requests", f"{metrics['prs']}", t["text"]),
        ("Stars", f"{metrics['stars']}", t["accent2"]),
    ]
    kpi_svg: list[str] = []
    kpi_x0 = 28
    kpi_w = 90
    kpi_gap = 10
    kpi_y = 50
    for idx, (label, val, color) in enumerate(kpis):
        x = kpi_x0 + idx * (kpi_w + kpi_gap)
        kpi_svg.append(
            f"""
    <rect x="{x}" y="{kpi_y}" width="{kpi_w}" height="68" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="{x + 10}" y="{kpi_y + 34}" font-family="{FONT_SANS}" font-size="22" font-weight="700" fill="{color}">{escape(val)}</text>
    <text x="{x + 10}" y="{kpi_y + 53}" font-family="{FONT_MONO}" font-size="8.8" fill="{t['dim']}">{escape(label)}</text>"""
        )

    spark_line, spark_area, end_x, end_y = build_sparkline_paths(
        metrics["weekly_series"],
        x0=42.0,
        y0=169.0,
        width=362.0,
        height=44.0,
    )

    # Language segmented bar and list
    bar_x = 468.0
    bar_y = 50.0
    bar_w = 344.0
    bar_h = 12.0
    languages = metrics["languages"]

    seg_svg: list[str] = []
    list_svg: list[str] = []
    if languages:
        cursor = bar_x
        total_pct = sum(item["pct"] for item in languages) or 100.0
        for idx, lang in enumerate(languages):
            seg_w = (lang["pct"] / total_pct) * bar_w
            if idx == len(languages) - 1:
                seg_w = max(0.0, (bar_x + bar_w) - cursor)
            seg_svg.append(
                f'<rect x="{cursor:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{escape(lang["color"])}"/>'
            )
            cursor += seg_w

        row_y0 = 88
        for idx, lang in enumerate(languages):
            ry = row_y0 + idx * 29
            pct_val = lang["pct"]
            fill_w = max(3.0, (pct_val / 100.0) * 150.0) if pct_val > 0 else 0.0
            list_svg.append(
                f"""
    <circle cx="474" cy="{ry - 3.5}" r="4.5" fill="{escape(lang['color'])}"/>
    <text x="488" y="{ry}" font-family="{FONT_SANS}" font-size="12" font-weight="500" fill="{t['text']}">{escape(lang['name'])}</text>
    <rect x="602" y="{ry - 7}" width="150" height="6" rx="3" fill="{t['surface2']}"/>
    <rect x="602" y="{ry - 7}" width="{fill_w:.1f}" height="6" rx="3" fill="{escape(lang['color'])}"/>
    <text x="812" y="{ry}" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['muted']}">{pct_val:.1f}%</text>"""
            )
    else:
        seg_svg.append(f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" fill="{t["surface2"]}"/>')
        list_svg.append(
            f'<text x="468" y="96" font-family="{FONT_MONO}" font-size="11" fill="{t["dim"]}">Sem dados de linguagem disponíveis.</text>'
        )

    last_week_start = escape(str(metrics["last_week_start"]))
    peak_week = int(metrics["peak_week"])
    last_week = int(metrics["last_week"])
    issues = int(metrics["issues"])
    own_repos = int(metrics["own_repos"])

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="268" viewBox="0 0 840 268" role="img" aria-label="GitHub Telemetry e Linguagens — {escape(metrics['login'])}">
  <title>GitHub Telemetry e Linguagens — {escape(metrics['login'])}</title>
  <defs>
    <clipPath id="{gid}-clip">
      <rect x="0.5" y="0.5" width="839" height="267" rx="14"/>
    </clipPath>
    <clipPath id="{gid}-langbar">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6"/>
    </clipPath>
    <linearGradient id="{gid}-sparkfill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent']}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{t['accent']}" stop-opacity="0.02"/>
    </linearGradient>
    <style>
      @keyframes telpulse-{theme_name} {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .tel-dot {{
        animation: telpulse-{theme_name} 2.6s ease-in-out infinite;
      }}
      @media (prefers-reduced-motion: reduce) {{
        .tel-dot {{ animation: none; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#{gid}-clip)">
    <rect x="0.5" y="0.5" width="839" height="267" rx="14" fill="{t['card']}"/>

    <!-- Left column header -->
    <text x="28" y="31" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" fill="{t['dim']}" letter-spacing="0.8">GITHUB TELEMETRY · 12 MESES</text>
    <circle class="tel-dot" cx="313" cy="27.5" r="3" fill="{t['accent']}"/>
    <text x="322" y="31" font-family="{FONT_MONO}" font-size="10" fill="{t['accent']}">live via Actions</text>

    {"".join(kpi_svg)}

    <!-- Sparkline container -->
    <rect x="28" y="134" width="390" height="92" rx="8" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="42" y="153" font-family="{FONT_SANS}" font-size="10.5" font-weight="500" fill="{t['muted']}">Atividade (últimas 26 semanas)</text>
    <text x="404" y="153" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t['dim']}">pico: {peak_week}/sem · última: {last_week}</text>

    <line x1="42" y1="169" x2="404" y2="169" stroke="{t['border']}" stroke-width="1" stroke-dasharray="3,4"/>
    <line x1="42" y1="191" x2="404" y2="191" stroke="{t['border']}" stroke-width="1" stroke-dasharray="3,4"/>
    <line x1="42" y1="213" x2="404" y2="213" stroke="{t['border_strong']}" stroke-width="1"/>

    <path d="{spark_area}" fill="url(#{gid}-sparkfill)"/>
    <path d="{spark_line}" fill="none" stroke="{t['accent']}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="{end_x:.1f}" cy="{end_y:.1f}" r="4.5" fill="{t['card']}" stroke="{t['accent']}" stroke-width="2"/>

    <text x="28" y="247" font-family="{FONT_MONO}" font-size="9.8" fill="{t['dim']}">Issues: {issues} · Repos próprios: {own_repos} · sem. de {last_week_start}</text>

    <!-- Center divider -->
    <line x1="443" y1="24" x2="443" y2="244" stroke="{t['border']}" stroke-width="1"/>

    <!-- Right column header -->
    <text x="468" y="31" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" fill="{t['dim']}" letter-spacing="0.8">LINGUAGENS · CÓDIGO PÚBLICO</text>
    <text x="812" y="31" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="{t['dim']}">sem forks</text>

    <!-- Segmented bar -->
    <g clip-path="url(#{gid}-langbar)">
      {"".join(seg_svg)}
    </g>

    {"".join(list_svg)}

    <line x1="468" y1="224" x2="812" y2="224" stroke="{t['border']}" stroke-width="1"/>
    <text x="468" y="247" font-family="{FONT_MONO}" font-size="9.8" fill="{t['dim']}">Atualizado por GitHub Actions · zero serviços externos</text>
  </g>

  <rect x="0.5" y="0.5" width="839" height="267" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def build_all_assets(metrics: dict[str, Any]) -> dict[str, str]:
    outputs: dict[str, str] = {}
    for theme_name, palette in THEMES.items():
        outputs[f"hero-{theme_name}.svg"] = render_hero(theme_name, palette)
        outputs[f"link-portfolio-{theme_name}.svg"] = render_link_portfolio(theme_name, palette)
        outputs[f"link-linkedin-{theme_name}.svg"] = render_link_linkedin(theme_name, palette)
        outputs[f"link-instagram-{theme_name}.svg"] = render_link_instagram(theme_name, palette)
        outputs[f"architecture-{theme_name}.svg"] = render_architecture(theme_name, palette)
        outputs[f"telemetry-{theme_name}.svg"] = render_telemetry(theme_name, palette, metrics)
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
    for filename, content in outputs.items():
        tmp_path = target_dir / f".{filename}.tmp"
        final_path = target_dir / filename
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, final_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate GitHub Profile README SVG assets.")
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
    print(
        f"Generated {len(outputs)} SVGs in {args.output_dir} | "
        f"contributions={metrics['total_contributions']}, commits={metrics['commits']}, "
        f"prs={metrics['prs']}, issues={metrics['issues']}, stars={metrics['stars']}, "
        f"repos={metrics['own_repos']} | languages=[{langs_summary}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
