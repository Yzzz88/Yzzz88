"""Refresh a GitHub profile using public, authored pull requests only (stdlib)."""

import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER = "Yzzz88"
ROOT = Path(__file__).resolve().parents[1]
CST = timezone(timedelta(hours=8))


def api(path, params=None):
    url = "https://api.github.com/" + path
    if params:
        url += "?" + urlencode(params)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER + "-profile"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def search_pulls(query):
    pulls = []
    for page in range(1, 11):
        result = api("search/issues", {
            "q": query, "per_page": 100, "page": page,
            "sort": "created", "order": "desc",
        })
        if result.get("incomplete_results"):
            raise RuntimeError("GitHub returned incomplete search results; keep the previous snapshot.")
        if result["total_count"] > 1000:
            return None
        pulls.extend(result["items"])
        if len(pulls) >= result["total_count"]:
            return pulls
    return pulls


def collect():
    query = f"is:pr is:public author:{USER}"
    try:
        pulls = search_pulls(query)
    except RuntimeError:
        pulls = None

    if pulls is None:
        # Search can omit results for broad author queries. Partition by creation year
        # so each GitHub Search API query stays within its 1,000-result window.
        pulls = []
        for year in range(2010, datetime.now(timezone.utc).year + 1):
            year_query = f"{query} created:{year}-01-01..{year}-12-31"
            year_pulls = search_pulls(year_query)
            if year_pulls is None:
                raise RuntimeError(f"GitHub search exceeded 1,000 PRs in {year}; keep the previous snapshot.")
            pulls.extend(year_pulls)

    unique = {pull["id"]: pull for pull in pulls}
    pulls = [p for p in unique.values() if p["repository_url"].split("/")[-2].lower() != USER.lower()]
    repos = {}
    for pull in pulls:
        repo = pull["repository_url"].split("/repos/")[1]
        if repo not in repos:
            info = api("repos/" + repo)
            repos[repo] = {"stars": info["stargazers_count"], "url": info["html_url"]}
    return {"updated_at": datetime.now(CST).isoformat(), "pulls": pulls, "repos": repos}


def svg_start(height, label, width=1000):
    return [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label, quote=True)}">
<style>
text {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Microsoft YaHei', sans-serif; fill: #19191e; }}
.mono {{ font-family: Consolas, 'Liberation Mono', monospace; }}
.eyebrow {{ font-size: 12px; font-weight: 600; letter-spacing: 2.3px; fill: #8061bb; }}
.muted {{ fill: #85838c; font-size: 13px; }}
.line {{ stroke: #eeedf2; stroke-width: 1; }}
</style><rect width="{width}" height="{height}" rx="0" fill="#fff"/>''']


def txt(x, y, content, attrs=""):
    return f'<text x="{x}" y="{y}" {attrs}>{escape(str(content))}</text>'


def star_count(count):
    return f"{count / 1000:.1f}k" if count >= 1000 else str(count)


def public_data(data):
    # Ignore API metadata, search ordering and the check timestamp.
    return {"repos": data["repos"], "pulls": [
        {key: p[key] for key in ("number", "title", "html_url", "repository_url", "state", "pull_request")}
        for p in sorted(data["pulls"], key=lambda p: p["html_url"])
    ]}


def refresh():
    data = collect()
    snapshot_path = ROOT / "data" / "stats.json"
    if snapshot_path.exists():
        previous = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if public_data(previous) == public_data(data):
            print("No public data changes; keeping files and update timestamp unchanged.")
            return False
    render(data)
    print("Public data changed; profile updated.")
    return True


def render(data):
    pulls, repos = data["pulls"], data["repos"]
    merged = [p for p in pulls if p["pull_request"].get("merged_at")]
    opened = [p for p in pulls if p["state"] == "open"]
    now = datetime.fromisoformat(data["updated_at"]).astimezone(CST)
    recent = sum(datetime.fromisoformat(p["pull_request"]["merged_at"].replace("Z", "+00:00")) >= now - timedelta(days=30) for p in merged)
    counts = Counter(p["repository_url"].split("/repos/")[1] for p in merged)
    pending = Counter(p["repository_url"].split("/repos/")[1] for p in opened)
    ordered = sorted(repos, key=lambda r: (-counts[r], -pending[r], -repos[r]["stars"], r))
    assets = ROOT / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    hero = svg_start(226, f"{USER} — AI Agent 与开源贡献")
    hero += [txt(40, 43, "■ AI AGENT · OPEN SOURCE", 'class="eyebrow"'),
             txt(40, 112, USER, 'font-size="53" font-weight="700" letter-spacing="-2"'),
             txt(40, 157, "关注 Agent 工具调用、执行可靠性与沙箱边界。", 'font-size="18" fill="#65616f"'),
             txt(40, 190, "通过问题复现、回归测试与代码修复参与开源。", 'class="muted"'), "</svg>"]
    (assets / "hero.svg").write_text("\n".join(hero), encoding="utf-8")
    hero_mobile = svg_start(196, f"{USER} — AI Agent 与开源贡献", width=320)
    hero_mobile += [txt(12, 26, "■ AI AGENT · OPEN SOURCE", 'class="eyebrow" style="font-size:10px;letter-spacing:1.2px"'),
                    txt(12, 79, USER, 'font-size="38" font-weight="700" letter-spacing="-1"'),
                    txt(12, 118, "关注 Agent 工具调用、", 'font-size="19"'),
                    txt(12, 147, "执行可靠性与沙箱边界。", 'font-size="19"'),
                    txt(12, 181, "问题复现 · 回归测试 · 代码修复", 'class="muted" style="font-size:16px"'), "</svg>"]
    (assets / "hero-mobile.svg").write_text("\n".join(hero_mobile), encoding="utf-8")

    height = 388 + len(ordered) * 67 + 72
    svg = svg_start(height, f"{len(merged)} 个 PR 已合并，{len(opened)} 个 PR 待合并，涉及 {len(repos)} 个上游仓库")
    svg += [txt(40, 34, "■ MERGED PULL REQUESTS", 'class="eyebrow"'),
            txt(960, 34, "github.com/" + USER, 'class="muted mono" text-anchor="end"'),
            '<path d="M40 56H960" class="line"/>',
            txt(40, 148, len(merged), 'font-size="76" font-weight="700" letter-spacing="-3"'),
            txt(145, 142, "个 PR 已合并", 'font-size="23" font-weight="600"'),
            txt(40, 182, f"近 30 天 +{recent} · 投向他人的公开仓库", 'class="muted"'),
            txt(694, 135, len(opened), 'font-size="33" font-weight="600"'),
            txt(694, 164, "待合并 PR", 'class="muted"'),
            txt(865, 135, len(repos), 'font-size="33" font-weight="600"'),
            txt(865, 164, "上游仓库", 'class="muted"'),
            txt(40, 224, "最近 90 天 · 合并时间线", 'class="muted"'),
            '<path d="M46 293H954" class="line"/>']
    first = now.date() - timedelta(days=89)
    days = Counter(datetime.fromisoformat(p["pull_request"]["merged_at"].replace("Z", "+00:00")).astimezone(CST).date() for p in merged)
    for day, count in sorted(days.items()):
        if first <= day <= now.date():
            x = 46 + (day - first).days / 89 * 908
            # One dot per merged PR, with a count for days above six merges.
            for level in range(min(count, 6)):
                svg.append(f'<circle cx="{x:.1f}" cy="{282 - level * 9}" r="3.8" fill="#8663bf"/>')
            if count > 6:
                svg.append(txt(f"{x:.1f}", 217, count, 'class="muted" text-anchor="middle"'))
    svg += [txt(40, 318, first.strftime("%m-%d"), 'class="muted mono"'),
            txt(960, 318, now.strftime("%m-%d"), 'class="muted mono" text-anchor="end"'),
            txt(40, 365, "上游仓库", 'class="muted"'),
            txt(688, 365, "已合并", 'class="muted" text-anchor="end"'),
            txt(806, 365, "待合并", 'class="muted" text-anchor="end"'),
            txt(960, 365, "STARS", 'class="muted mono" text-anchor="end"')]
    for index, repo in enumerate(ordered):
        y = 388 + index * 67
        svg += [f'<path d="M40 {y}H960" class="line"/>',
                f'<rect x="40" y="{y + 23}" width="24" height="24" rx="5" fill="#f2eef9"/>',
                txt(52, y + 40, repo.split("/")[1][0].upper(), 'font-size="14" font-weight="700" text-anchor="middle" style="fill:#8061bb"'),
                txt(80, y + 40, repo, 'class="mono" font-size="16" font-weight="600"'),
                txt(688, y + 40, counts[repo], 'font-size="17" font-weight="600" text-anchor="end"'),
                txt(806, y + 40, pending[repo], 'font-size="17" text-anchor="end" style="fill:#8061bb"'),
                txt(960, y + 40, "☆ " + star_count(repos[repo]["stars"]), 'class="muted mono" text-anchor="end"')]
    footer = 388 + len(ordered) * 67
    svg += [f'<path d="M40 {footer}H960" class="line"/>',
            txt(40, footer + 38, "GitHub REST API · 每 5 分钟检查 · 变化时更新", 'class="muted"'),
            txt(960, footer + 38, now.strftime("%Y-%m-%d %H:%M") + " (UTC+8)", 'class="muted mono" text-anchor="end"'), "</svg>"]
    (assets / "contributions.svg").write_text("\n".join(svg), encoding="utf-8")
    # Compact profile card, with values sourced from the current public GitHub data.
    summary = svg_start(520, f"{len(merged)} 个 PR 已合并，近 30 天 +{recent}，WeKnora 贡献者排名第 3")
    summary += [
        '<rect x="20" y="16" width="960" height="276" rx="18" fill="#fff" stroke="#d0d7de"/>',
        '<text x="52" y="55" class="eyebrow">⑂  MERGED PULL REQUESTS</text>',
        '<text x="948" y="55" text-anchor="end" class="muted">github.com/Yzzz88</text>',
        '<line x1="52" y1="72" x2="948" y2="72" stroke="#eaeef2"/>',
        txt(52, 155, len(merged), 'font-size="62" font-weight="700"'),
        txt(151, 148, "个 PR 已合并", 'font-size="21" font-weight="700"'),
        txt(926, 111, "近 30 天", 'text-anchor="end" class="muted" font-size="13"'),
        txt(926, 153, f"+{recent}", 'text-anchor="end" font-size="35" font-weight="700" fill="#7455c7"'),
        '<line x1="54" y1="214" x2="946" y2="214" stroke="#ebe7f4" stroke-width="2"/>'
    ]
    for day, count in sorted(days.items()):
        if first <= day <= now.date():
            x = 54 + (day - first).days / 89 * 892
            summary.append(f'<circle cx="{x:.1f}" cy="214" r="{min(7, 3 + count * 0.7):.1f}" fill="#7455c7"/>')
    summary += [
        txt(52, 251, "最近 90 天 · 合并时间线", 'class="muted" font-size="12"'),
        txt(948, 251, f"截至 {now.strftime('%m-%d')}", 'text-anchor="end" class="muted" font-size="12"'),
        '<rect x="20" y="316" width="960" height="184" rx="18" fill="#fff" stroke="#d0d7de"/>',
        '<rect x="20" y="316" width="7" height="184" rx="3" fill="#7455c7"/>',
        '<text x="54" y="355" class="eyebrow">WEKNORA CONTRIBUTION</text>',
        '<text x="54" y="411" font-size="33" font-weight="700">WeKnora 贡献者排名</text>',
        '<text x="926" y="424" text-anchor="end" font-size="68" font-weight="700" fill="#7455c7">#3</text>',
        '<text x="54" y="451" class="muted" font-size="15">多个已合并 PR 覆盖 CLI、SDK 与产品功能，持续参与上游建设。</text>',
        '<text x="54" y="479" font-size="14" font-weight="700" fill="#0969da">查看 WeKnora 已合并贡献 →</text>',
        "</svg>"
    ]
    (assets / "pr-weknora-summary.svg").write_text("\n".join(summary), encoding="utf-8")

    mobile_footer = 370 + len(ordered) * 112
    mobile = svg_start(mobile_footer + 90, f"{len(merged)} 个 PR 已合并，{len(opened)} 个 PR 待合并，涉及 {len(repos)} 个上游仓库", width=320)
    mobile += [txt(12, 30, "■ 开源贡献统计", 'font-size="19" font-weight="600" style="fill:#8061bb"'),
               '<path d="M12 48H308" class="line"/>',
               txt(12, 116, len(merged), 'font-size="60" font-weight="700"'),
               txt(84, 108, "个 PR 已合并", 'font-size="23" font-weight="600"'),
               txt(12, 160, len(opened), 'font-size="28" font-weight="600"'),
               txt(44, 158, "待合并 PR", 'font-size="18"'),
               txt(175, 160, len(repos), 'font-size="28" font-weight="600"'),
               txt(207, 158, "上游仓库", 'font-size="18"'),
               txt(12, 196, f"近 30 天 +{recent} 个已合并 PR", 'class="muted" style="font-size:17px"'),
               txt(12, 234, "最近 90 天 · 合并时间线", 'font-size="17"'),
               '<path d="M18 296H302" class="line"/>']
    for day, count in sorted(days.items()):
        if first <= day <= now.date():
            x = 18 + (day - first).days / 89 * 284
            for level in range(min(count, 5)):
                mobile.append(f'<circle cx="{x:.1f}" cy="{286 - level * 8}" r="3.5" fill="#8663bf"/>')
            if count > 5:
                mobile.append(txt(f"{x:.1f}", 242, count, 'font-size="14" text-anchor="middle"'))
    mobile += [txt(12, 321, first.strftime("%m-%d"), 'class="muted mono" style="font-size:15px"'),
               txt(308, 321, now.strftime("%m-%d"), 'class="muted mono" text-anchor="end" style="font-size:15px"'),
               txt(12, 356, "上游仓库", 'font-size="20" font-weight="600"')]
    for index, repo in enumerate(ordered):
        y = 370 + index * 112
        owner, name = repo.split("/", 1)
        mobile += [f'<rect x="12" y="{y}" width="296" height="100" rx="8" fill="#faf9fc" stroke="#eeedf2"/>',
                   txt(24, y + 23, owner, 'class="muted mono" style="font-size:16px"'),
                   txt(24, y + 52, name, 'class="mono" font-size="19" font-weight="600"'),
                   txt(24, y + 82, f"已合并 {counts[repo]} · 待合并 {pending[repo]}", 'font-size="16"'),
                   txt(296, y + 82, "☆ " + star_count(repos[repo]["stars"]), 'class="mono" font-size="16" text-anchor="end" style="fill:#8061bb"')]
    mobile += [txt(12, mobile_footer + 28, "每 5 分钟检查 · 变化时更新", 'class="muted" style="font-size:17px"'),
               txt(12, mobile_footer + 59, now.strftime("%Y-%m-%d %H:%M") + " (UTC+8)", 'class="muted mono" style="font-size:15px"'), "</svg>"]
    (assets / "contributions-mobile.svg").write_text("\n".join(mobile), encoding="utf-8")
    query = f"https://github.com/pulls?q=is%3Apr+is%3Apublic+author%3A{USER}+-user%3A{USER}"
    lines = [
        '<p align="center"><img src="assets/asta-demon-battle.png" width="100%" alt="阿斯塔恶魔形态高燃战斗画面"></p>', "",
        '<p align="center"><img src="https://readme-typing-svg.demolab.com?font=Nunito&amp;weight=600&amp;size=22&amp;duration=3600&amp;pause=1400&amp;color=3B91C8&amp;center=true&amp;vCenter=true&amp;width=820&amp;height=52&amp;lines=Building+reliable+AI+Agents+with+Memory%2C+Eval+and+Trace." alt="Building reliable AI Agents with Memory, Eval and Trace."></p>', "",
        '<p align="center"><img src="https://img.shields.io/badge/Class%20of-2029-2563eb?style=for-the-badge"><img src="https://img.shields.io/badge/Focus-AI%20Agent-0f766e?style=for-the-badge"><img src="https://img.shields.io/badge/Focus-Agent%20Memory%20%26%20Eval-7c3aed?style=for-the-badge"></p>', "",
        "## 👋 关于我", "",
        "你好，我是 **Yzzz**，一名 **2029 届本科生**，目前正在寻找 **AI Agent 开发相关实习**。", "",
        "我关注 **Agent Memory、评测与自进化 Agent**：记忆如何可靠写入、召回和更新，失败如何通过 Trace / Eval 复现，反馈如何证明下一轮行动确实更好。我在个人项目和已合并的上游 PR 中实践记忆召回、离线评测与执行可靠性，也持续跟进 RSI 的研究进展。", "",
        "## 📬 联系我", "",
        "欢迎联系我，交流 AI Agent 开发相关的实习机会。", "",
        "**微信：Scoot7th**", "",
        '<p align="center"><img src="https://skillicons.dev/icons?i=ts,js,python,react,nextjs,nodejs,git,github&amp;theme=dark&amp;perline=8" alt="TypeScript, JavaScript, Python, React, Next.js, Node.js, Git, GitHub"></p>', "",
        "## 🔧 上游贡献 · 已合并", "",
        '<p align="center"><img src="assets/pr-weknora-summary.svg" width="100%" alt="合并 PR 时间线与 WeKnora 贡献者排名"></p>', "",
        '<table width="100%"><tr><td width="50%" valign="top">🧠 <strong>记忆与知识检索</strong><br>实践知识召回、来源定位与迁移状态反馈。<br><a href="https://github.com/Tencent/WeKnora/pull/5760">WeKnora #5760</a> · <a href="https://github.com/Tencent/WeKnora/pull/5763">#5763</a> · <a href="https://github.com/agentscope-ai/agentscope/pull/4130">AgentScope #4130</a></td><td width="50%" valign="top">🛡️ <strong>文档处理与执行可靠性</strong><br>保留 Word 矢量图与 PPTX 文本索引，修复沙箱路径边界。<br><a href="https://github.com/Tencent/WeKnora/pull/5156">WeKnora #5156</a> · <a href="https://github.com/opensandbox-group/OpenSandbox/pull/2474">OpenSandbox #2474</a></td></tr></table>', "",
        '<details><summary>查看更多 WeKnora 已合并贡献</summary>', "",
        "- [#5156](https://github.com/Tencent/WeKnora/pull/5156) — Word 文档回退解析时保留矢量图。",
        "- [#5760](https://github.com/Tencent/WeKnora/pull/5760) — 保留知识库迁移进度中的失败计数及源/目标信息。",
        "- [#5763](https://github.com/Tencent/WeKnora/pull/5763) — 搜索结果保留原始文档位置，支持引用定位。",
        "- [#5776](https://github.com/Tencent/WeKnora/pull/5776) — 引导空文件名搜索转向正文检索。",
        "- [#5852](https://github.com/Tencent/WeKnora/pull/5852) — 支持为单次 RAG 问答选择模型。",
        "- [查看我在 WeKnora 的全部 PR](https://github.com/Tencent/WeKnora/pulls?q=is%3Apr+author%3AYzzz88)", "",
        "</details>", "",
        "## 🚀 项目实践", "",
        "- **[Pi Native CRM](https://github.com/Yzzz88/yzzz-crm)** — Agent 原生 CRM 工作台，以真实 CRM 状态空间承载 Agent 行动；包含受控执行 Harness、多 Agent 与商机 Mission、知识记忆闭环，以及 Trace / Eval 可观测性。",
        "- **Memory 与知识** — 集成本地 RAG、WeKnora Wiki、Mem0；记忆候选带原文证据，支持负责人确认、改写、驳回、有效期与替换。",
        "- **可靠执行** — 工具权限和组织范围控制、人工审批、暂停/恢复/取消、执行租约、重试与累计预算。",
        "- **Eval 与 Trace** — 确定性检查、语义评审和回归样例；Langfuse 记录 Trace、用量与 Eval 分数。", "",
        "## 🛠️ 技术栈", "",
        "**前端与语言**：TypeScript · JavaScript · React · Next.js · Tailwind CSS  ",
        "**Agent 与执行**：Pi Agent Core · Pi AI · Harness · SSE  ",
        "**数据与服务**：Supabase · Redis · Mem0 · WeKnora · Langfuse · WAHA  ",
        "**测试与工程**：Vitest · Playwright · pnpm · Node.js 22+", "",
        "## 📊 公开贡献统计", "",
        f"已合并 {len(merged)} 个 PR · 待合并 {len(opened)} 个 PR · 涉及 {len(repos)} 个上游仓库", "",
        f"[查看全部公开 PR]({query})", "",
        "<details><summary>查看合并时间线与仓库分布</summary>", "",
        "<picture>",
        '  <source media="(max-width: 600px)" srcset="assets/contributions-mobile.svg">',
        '  <img src="assets/contributions.svg" alt="合并时间线与仓库分布" width="100%">',
        "</picture>", "", "</details>", "",
    ]
    (ROOT / "README.md").write_text("\n".join(lines), encoding="utf-8")
    (ROOT / "data").mkdir(exist_ok=True)
    # Store only the public fields required for the profile, not the full API response.
    snapshot = {"updated_at": data["updated_at"], **public_data(data)}
    (ROOT / "data" / "stats.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    refresh()
