#!/usr/bin/env python3
"""主 agent 回源核验：从 Crossref 拉取 IEEE T-RO 全量题录，按关键词筛出
行为树 / 多机器人行为规划候选，用于补齐并行检索线的遗漏并纠正 venue 错标。

输出：
  tro_crossref_raw.json       全量题录（2010-01-01 ~ 2026-11-10）
  tro_crossref_candidates.md  分类候选清单（BT / 多机器人规划 / 时序逻辑 / 近年全量标题）
"""
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path("/Users/yishuaicai/mywork/mrbtp-demo/outputs/research/tro_multirobot_bt")
BASE = "https://api.crossref.org/journals/1552-3098/works"
UA = "AcademicLiteratureSurvey/1.0 (mailto:research@example.org)"

BT = re.compile(r"behaviou?r\s*trees?|behaviou?r-tree", re.I)
MR = re.compile(
    r"multi[-\s]?robot|multirobot|multi[-\s]?agent|multiagent|swarm|robot team|"
    r"teams? of robots|heterogeneous robots?|robot fleet|fleet of robots|"
    r"multiple robots|multivehicle|multi[-\s]?vehicle",
    re.I,
)
PLAN = re.compile(
    r"task allocat|task assign|task planning|mission planning|task schedul|"
    r"coordinat|cooperat|collaborat|coalition|decentrali[sz]|distributed|"
    r"temporal logic|\bLTL\b|\bSTL\b|specification|behavio|planning|"
    r"resilien|fault.toleran|failure recov|reconfigur|replan|"
    r"scheduling|role assign|reactive|shared autonomy|intent|communication",
    re.I,
)
LTL = re.compile(r"temporal logic|\bLTL\b|\bSTL\b|specification|formal method|correct.by.construction", re.I)


def fetch(cursor="*"):
    q = {
        "filter": "from-pub-date:2010-01-01,until-pub-date:2026-11-10",
        "rows": "1000",
        "cursor": cursor,
        "select": "DOI,title,author,published,volume,issue,page,type,URL,container-title,issued",
        "mailto": "research@example.org",
    }
    url = BASE + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["message"]


def year_of(it):
    for key in ("published", "issued"):
        d = it.get(key, {}).get("date-parts", [[None]])
        try:
            if d and d[0] and d[0][0]:
                return int(d[0][0])
        except (ValueError, TypeError, IndexError):
            pass
    return 0


def title_of(it):
    t = it.get("title") or [""]
    return (t[0] if t else "").strip()


def authors_of(it):
    out = []
    for a in it.get("author", []) or []:
        g = a.get("given", "").strip()
        f = a.get("family", "").strip()
        out.append((g + " " + f).strip() or a.get("name", ""))
    return "; ".join(out)


def where_of(it):
    bits = []
    if it.get("volume"):
        bits.append("vol." + str(it["volume"]))
    if it.get("issue"):
        bits.append("no." + str(it["issue"]))
    if it.get("page"):
        bits.append("pp." + str(it["page"]))
    return " ".join(bits)


def main():
    items, cursor, pages = [], "*", 0
    while True:
        try:
            msg = fetch(cursor)
        except Exception as e:
            print("FETCH ERROR at page", pages, repr(e))
            break
        batch = msg.get("items", [])
        items.extend(batch)
        pages += 1
        print("page", pages, "got", len(batch), "total so far", len(items))
        if not batch:
            break
        nxt = msg.get("next-cursor")
        if not nxt or nxt == cursor:
            break
        cursor = nxt
        time.sleep(0.5)

    # de-duplicate by DOI
    seen, uniq = set(), []
    for it in items:
        d = it.get("DOI", "")
        if d and d not in seen:
            seen.add(d)
            uniq.append(it)
    print("UNIQUE", len(uniq), "from", len(items))

    (OUT / "tro_crossref_raw.json").write_text(
        json.dumps(uniq, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    cats = {"BT": [], "MRPLAN": [], "LTL_MR": [], "RECENT": []}
    for it in uniq:
        t, y = title_of(it), year_of(it)
        rec = {
            "title": t,
            "authors": authors_of(it),
            "year": y,
            "where": where_of(it),
            "doi": it.get("DOI", ""),
            "url": "https://doi.org/" + it.get("DOI", ""),
        }
        if BT.search(t):
            cats["BT"].append(rec)
        if MR.search(t) and PLAN.search(t):
            cats["MRPLAN"].append(rec)
        if MR.search(t) and LTL.search(t):
            cats["LTL_MR"].append(rec)
        if y >= 2024 and (MR.search(t) or PLAN.search(t)):
            cats["RECENT"].append(rec)

    for k in cats:
        cats[k].sort(key=lambda r: (-r["year"], r["title"].lower()))
    print("CATEGORY COUNTS", {k: len(v) for k, v in cats.items()})

    lines = [
        "# Crossref 一手题录核验：IEEE Transactions on Robotics (ISSN 1552-3098)",
        "",
        f"抓取范围 2010-01-01 ~ 2026-11-10，去重后 {len(uniq)} 条题录（{pages} 页）。",
        "数据源：Crossref REST API `/journals/1552-3098/works`，含卷/期/页/DOI，属出版社注册元数据。",
        "说明：Crossref 只覆盖已注册 DOI 的正式卷期与部分 Early Access；未注册卷期的 EA 可能缺失。",
        "",
    ]
    for k, label in [
        ("BT", "A. 标题含 Behavior Tree 的 T-RO 论文（严格口径，全部年份）"),
        ("MRPLAN", "B. 标题含「多机器人/多智能体/集群」+「规划/分配/协同/规约」的 T-RO 论文"),
        ("LTL_MR", "C. 多机器人 × 时序逻辑/形式化规约（B 的子集，单列便于核对）"),
    ]:
        lines += ["", "## " + label + f"（{len(cats[k])} 条）", ""]
        for r in cats[k]:
            lines.append(
                f"- [{r['year']}] {r['title']}｜{r['authors']}｜{r['where']}｜{r['url']}"
            )
    lines += ["", "## D. 2024–2026 年 T-RO 中含多机器人/规划关键词的全部标题（用于查漏）", ""]
    lines.append(f"共 {len(cats['RECENT'])} 条。")
    for r in cats["RECENT"]:
        lines.append(f"- [{r['year']}] {r['title']}｜{r['where']}｜{r['url']}")
    (OUT / "tro_crossref_candidates.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("WROTE", (OUT / "tro_crossref_candidates.md").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
