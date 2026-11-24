#!/usr/bin/env python3
"""主 agent 回源核验：用 arXiv 官方 API 批量核对高风险 arXiv ID 的
标题 / 作者 / 首次提交日期 / 最新版本 / comments(投稿状态) / journal_ref。

输出 arxiv_verification.md。若某个 ID 查不到，明确写出「未检索到」，绝不推断。
"""
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OUT = Path("/Users/yishuaicai/mywork/mrbtp-demo/outputs/research/tro_multirobot_bt")

IDS = [
    "2110.11813",  # Handling Concurrency in Behavior Trees
    "1809.04898",  # Improving the Parallel Execution of Behavior Trees
    "2008.09393",  # Belief Behavior Trees (BBT)
    "2301.08038",  # BT + MILP role/coalition allocation
    "2405.16137",  # 据分册称「投稿 T-RO」
    "2406.00965",  # Efficient BT Planning / HOBTEA -> HBTP
    "2402.02833",  # BT Capabilities for Dynamic MRTA
    "2502.18072",  # MRBTP (用户本人)
    "2512.04404",  # IIBT
    "2601.00978",  # Co-Pick / Co-Install coalition BT
    "2605.21901",  # Higher Order Reasoning / communicationless
    "1502.02960",  # Adaptive Fault Tolerant Execution of Multi-Robot Missions using BT
    "2312.09348",  # LLM-MARS
    "2305.19352",  # LLM-BRAIn
    "2309.08253",  # Distributed Behavior Trees for Heterogeneous Robot Teams
]

NS = {"a": "http://www.w3.org/2005/Atom", "arx": "http://arxiv.org/schemas/atom"}


def txt(el, path):
    n = el.find(path, NS)
    return " ".join((n.text or "").split()) if n is not None and n.text else ""


def main():
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"id_list": ",".join(IDS), "max_results": len(IDS) + 5}
    )
    req = urllib.request.Request(url, headers={"User-Agent": "AcademicSurvey/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    root = ET.fromstring(raw)
    entries = root.findall("a:entry", NS)
    found = {}
    for e in entries:
        idurl = txt(e, "a:id")
        aid = idurl.rsplit("/abs/", 1)[-1]
        base = aid.split("v")[0]
        found[base] = {
            "id": aid,
            "title": txt(e, "a:title"),
            "authors": "; ".join(
                txt(c, "a:name") for c in e.findall("a:author", NS)
            ),
            "published": txt(e, "a:published")[:10],
            "updated": txt(e, "a:updated")[:10],
            "comment": txt(e, "arx:comment"),
            "journal_ref": txt(e, "arx:journal_ref"),
            "doi": txt(e, "arx:doi"),
            "primary": txt(e, "arx:primary_category"),
        }

    lines = [
        "# arXiv 一手核验（官方 Atom API，2026-11-10）",
        "",
        f"请求 {len(IDS)} 个 ID，API 返回 {len(found)} 条。",
        "字段：首次提交 published / 最近更新 updated / comments（常含投稿状态）/ journal_ref（期刊卷期，若已发表）。",
        "",
        "| arXiv ID | 是否检索到 | 标题 | 作者 | submitted | updated | comments | journal_ref |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for aid in IDS:
        r = found.get(aid)
        if r is None:
            lines.append(f"| {aid} | **未检索到** | — | — | — | — | — | — |")
            continue
        lines.append(
            "| {id} | 是 | {title} | {authors} | {published} | {updated} | {comment} | {journal_ref} |".format(
                **{k: (v or "—").replace("|", "\\|") for k, v in r.items()}
            )
        )
    lines += [
        "",
        "## 判定要点",
        "",
        "- `journal_ref` 为空 + comments 只写「submitted / accepted / to appear」→ 不能标为已发表于 T-RO。",
        "- `published` 与 `updated` 不同 → 存在 v1/v2 版本漂移，方法名与题名可能改动。",
        "- 本表由 arXiv 官方 API 生成，属一手元数据；但「comments 里作者自称被某刊录用」仍需出版社题录二次确认。",
        "",
    ]
    (OUT / "arxiv_verification.md").write_text("\n".join(lines), encoding="utf-8")
    for aid in IDS:
        r = found.get(aid)
        if r:
            print(aid, "|", r["published"], "|", r["updated"], "|", r["title"][:70], "|", r["journal_ref"][:40] or "-", "|", r["comment"][:60])
        else:
            print(aid, "| NOT FOUND")
    print("WROTE", (OUT / "arxiv_verification.md").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
