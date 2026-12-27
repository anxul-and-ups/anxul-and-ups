#!/usr/bin/env python3
import datetime
import json
import math
import os
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USER", "anxul-and-ups")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()


def gh_get(url: str):
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-stats-generator")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def gh_graphql(query: str, variables: dict):
    if not TOKEN:
        return None
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request("https://api.github.com/graphql", data=body, method="POST")
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "profile-stats-generator")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def esc(s: str) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def fetch_stats():
    repos = gh_get(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&type=owner")
    repo_count = len(repos)
    stars = sum(int(r.get("stargazers_count", 0)) for r in repos)

    lang_bytes = {}
    for r in repos:
        if r.get("fork"):
            continue
        l_url = r.get("languages_url")
        if not l_url:
            continue
        try:
            langs = gh_get(l_url)
            for k, v in langs.items():
                lang_bytes[k] = lang_bytes.get(k, 0) + int(v)
        except Exception:
            pass

    commits_1y = 0
    prs_total = 0
    try:
        gql = gh_graphql(
            """
            query($login: String!) {
              user(login: $login) {
                contributionsCollection {
                  totalCommitContributions
                  restrictedContributionsCount
                }
                pullRequests {
                  totalCount
                }
              }
            }
            """,
            {"login": USERNAME},
        )
        if gql and gql.get("data", {}).get("user"):
            u = gql["data"]["user"]
            cc = u.get("contributionsCollection", {})
            commits_1y = int(cc.get("totalCommitContributions", 0)) + int(cc.get("restrictedContributionsCount", 0))
            prs_total = int(u.get("pullRequests", {}).get("totalCount", 0))
    except Exception:
        pass

    if not lang_bytes:
        lang_bytes = {"Kotlin": 58, "HTML": 20, "JavaScript": 14, "Python": 8}

    sorted_langs = sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:4]
    total_b = sum(v for _, v in sorted_langs) or 1
    top_langs = [(k, round((v / total_b) * 100, 1)) for k, v in sorted_langs]
    while len(top_langs) < 4:
        top_langs.append(("Other", 0.0))

    return repo_count, commits_1y, prs_total, stars, top_langs


def build_svg(repo_count, commits_1y, prs_total, stars, top_langs):
    colors = ["#ef5350", "#a855f7", "#3b82f6", "#ec4899"]
    today = datetime.date.today().isoformat()

    cx, cy, max_r = 220.0, 165.0, 76.0
    angles = [-math.pi / 2, 0.0, math.pi / 2, math.pi]

    rings_svg = []
    for frac in (0.25, 0.5, 0.75, 1.0):
        pts = [
            f"{cx + max_r * frac * math.cos(a):.1f},{cy + max_r * frac * math.sin(a):.1f}"
            for a in angles
        ]
        rings_svg.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="#262c36" stroke-width="1"/>')

    axes_svg = [
        f'<line x1="{cx}" y1="{cy - max_r}" x2="{cx}" y2="{cy + max_r}" stroke="#262c36" stroke-width="1"/>',
        f'<line x1="{cx - max_r}" y1="{cy}" x2="{cx + max_r}" y2="{cy}" stroke="#262c36" stroke-width="1"/>',
    ]

    data_pts = []
    dots_svg = []
    labels_svg = []
    label_offsets = [(0, -14, "middle"), (12, 4, "start"), (0, 20, "middle"), (-12, 4, "end")]

    for i, (name, pct) in enumerate(top_langs):
        norm = math.sqrt(max(pct, 2.0) / 100.0)
        r = max(14.0, max_r * norm)
        px = cx + r * math.cos(angles[i])
        py = cy + r * math.sin(angles[i])
        data_pts.append(f"{px:.1f},{py:.1f}")
        dots_svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.5" fill="#34d399"/>')

        lx = cx + max_r * math.cos(angles[i]) + label_offsets[i][0]
        ly = cy + max_r * math.sin(angles[i]) + label_offsets[i][1]
        anchor = label_offsets[i][2]
        labels_svg.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" fill="#c9d1d9" '
            f'font-family="Segoe UI, Ubuntu, sans-serif" font-size="11.5" font-weight="600">{esc(name)}</text>'
        )

    seg_x = 480.0
    total_bar_w = 376.0
    stacked_svg = ['<defs><clipPath id="stackClip"><rect x="480" y="64" width="376" height="8" rx="4"/></clipPath></defs><g clip-path="url(#stackClip)">']
    pct_sum = sum(p for _, p in top_langs) or 100.0
    for i, (_, pct) in enumerate(top_langs):
        w = (total_bar_w * pct) / pct_sum
        col = colors[i % len(colors)]
        stacked_svg.append(f'<rect x="{seg_x:.1f}" y="64" width="{max(w, 2.0):.1f}" height="8" fill="{col}"/>')
        seg_x += w
    stacked_svg.append("</g>")

    bars_svg = []
    y_start = 104
    for i, (name, pct) in enumerate(top_langs):
        y = y_start + i * 44
        col = colors[i % len(colors)]
        bar_w = max(8.0, (total_bar_w * pct) / 100.0)
        bars_svg.append(
            f'<circle cx="485" cy="{y - 4}" r="4.5" fill="{col}"/>'
            f'<text x="498" y="{y}" fill="#e6edf3" font-family="Segoe UI, Ubuntu, sans-serif" font-size="13" font-weight="600">{esc(name)}</text>'
            f'<text x="856" y="{y}" text-anchor="end" fill="#34d399" font-family="Fira Code, monospace" font-size="12.5" font-weight="600">{pct}%</text>'
            f'<rect x="480" y="{y + 9}" width="{total_bar_w:.0f}" height="6" rx="3" fill="#21262d"/>'
            f'<rect x="480" y="{y + 9}" width="{bar_w:.1f}" height="6" rx="3" fill="{col}"/>'
        )

    return f'''<svg width="900" height="410" viewBox="0 0 900 410" xmlns="http://www.w3.org/2000/svg">
  <rect width="900" height="410" rx="12" fill="#0d1117"/>

  <rect x="12" y="12" width="428" height="292" rx="10" fill="#0d1117" stroke="#30363d" stroke-width="1.4"/>
  <text x="32" y="42" fill="#34d399" font-family="Segoe UI, Ubuntu, sans-serif" font-size="14.5" font-weight="700">Language radar</text>
  {"".join(rings_svg)}
  {"".join(axes_svg)}
  <polygon points="{" ".join(data_pts)}" fill="#10b981" fill-opacity="0.28" stroke="#34d399" stroke-width="2"/>
  {"".join(dots_svg)}
  {"".join(labels_svg)}
  <text x="32" y="288" fill="#8b949e" font-family="Segoe UI, Ubuntu, sans-serif" font-size="11">Code proportion by language, square-root scale</text>

  <rect x="456" y="12" width="432" height="292" rx="10" fill="#0d1117" stroke="#30363d" stroke-width="1.4"/>
  <text x="480" y="42" fill="#34d399" font-family="Segoe UI, Ubuntu, sans-serif" font-size="14.5" font-weight="700">Top languages</text>
  {"".join(stacked_svg)}
  {"".join(bars_svg)}
  <text x="480" y="288" fill="#8b949e" font-family="Fira Code, monospace" font-size="11">updated on {today}</text>

  <rect x="12" y="318" width="876" height="80" rx="10" fill="#0d1117" stroke="#30363d" stroke-width="1.4"/>

  <text x="36" y="344" fill="#8b949e" font-family="Segoe UI, Ubuntu, sans-serif" font-size="12">Repositories</text>
  <text x="36" y="378" fill="#34d399" font-family="Fira Code, monospace" font-size="24" font-weight="700">{repo_count}</text>
  <line x1="230" y1="332" x2="230" y2="384" stroke="#21262d" stroke-width="1.2"/>

  <text x="254" y="344" fill="#8b949e" font-family="Segoe UI, Ubuntu, sans-serif" font-size="12">Commits (last year)</text>
  <text x="254" y="378" fill="#34d399" font-family="Fira Code, monospace" font-size="24" font-weight="700">{commits_1y}</text>
  <line x1="450" y1="332" x2="450" y2="384" stroke="#21262d" stroke-width="1.2"/>

  <text x="474" y="344" fill="#8b949e" font-family="Segoe UI, Ubuntu, sans-serif" font-size="12">Pull requests</text>
  <text x="474" y="378" fill="#34d399" font-family="Fira Code, monospace" font-size="24" font-weight="700">{prs_total}</text>
  <line x1="670" y1="332" x2="670" y2="384" stroke="#21262d" stroke-width="1.2"/>

  <text x="694" y="344" fill="#8b949e" font-family="Segoe UI, Ubuntu, sans-serif" font-size="12">Stars received</text>
  <text x="694" y="378" fill="#34d399" font-family="Fira Code, monospace" font-size="24" font-weight="700">{stars}</text>
</svg>
'''


if __name__ == "__main__":
    stats = fetch_stats()
    svg = build_svg(*stats)
    out = Path(__file__).resolve().parent.parent / "assets/stats.svg"
    out.write_text(svg, encoding="utf-8")
    print("OK: Generated assets/stats.svg ->", stats)
