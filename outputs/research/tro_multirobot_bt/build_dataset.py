#!/usr/bin/env python3
"""合并四册分册 + Crossref 一手题录查漏 → merged_papers.json / p_array.js

P 数组字段：t,a,y,v,c,ar,em,n,u,f,tr,mr
  t 标题 / a 作者 / y 年份 / v venue / c 类别 / ar 架构标签 / em 是否真机
  n 一句话贡献 / u 证据URL / f 核实状态 / tr TRO口径 / mr 是否多机器人
"""
import json
import re
from pathlib import Path

OUT = Path("/Users/yishuaicai/mywork/mrbtp-demo/outputs/research/tro_multirobot_bt")

FILES = {
    "01_classic.md": "① 理论根基 / 奠基",
    "02a_recent_org.md": "② T-RO 近期机制",
    "02b_recent_eval.md": "③ BT×多机 / 生成验证",
    "03_embodied.md": "④ 应用域 / 竞品",
}

FIELDS = ["标题", "作者", "年月", "venue", "TRO标签", "一句话贡献", "架构标签", "是否多机器人", "是否真机", "证据 URL", "核实状态"]

STRONG = re.compile(
    r"task allocat|task planning|task and motion|task assign|mission planning|"
    r"temporal logic|specification|coalition|collaborat|cooperat|coordinat|"
    r"behavior tree|behaviour tree|role allocat|replan|resilien|failure|recover|"
    r"scheduling|long.horizon|rearrangement|planning and collaboration|"
    r"decision making|task execution|knowledge transfer|active inference|"
    r"reconfigur|heterogeneous mult|multi.robot.*plan|plan.*multi.robot",
    re.I,
)
LOWLEVEL = re.compile(
    r"localization|odometry|\bSLAM\b|tracking|\bcontrol\b|kinodynamic|trajectory|"
    r"collision avoidance|formation control|estimation|calibration|visual|"
    r"navigation|path planning|motion planning|velocity|consensus|coverage control|"
    r"mapping|perception|sensor|communication|attack",
    re.I,
)


def norm(t):
    t = re.sub(r"<[^>]+>", "", t or "")
    return re.sub(r"[^a-z0-9]+", "", t.lower())


def get_year(s):
    m = re.search(r"(19|20)\d{2}", s or "")
    return int(m.group(0)) if m else 0


def get_tr(label, venue):
    """严格口径：只认分册显式标签；venue 仅在明确写出正刊卷号时才兜底。
    避免把「不是 T-RO」「投稿 T-RO」「IEEE Trans. Cybernetics」误判成正刊。"""
    lab = (label or "").upper()
    v = venue or ""
    if "[TRO-EA]" in lab:
        return "TRO-EA"
    if "[TRO]" in lab:
        if "EARLY ACCESS" in (lab + v).upper() and "待编卷" in (lab + v):
            return "TRO-EA"
        return "TRO"
    if "[RAL]" in lab:
        return "RAL"
    if re.search(r"IEEE\s+Transactions\s+on\s+Robotics\s+\d", v, re.I) and not re.search(
        r"在审|submitted|to appear|投稿|under review", v, re.I
    ):
        return "TRO"
    return "OTHER"


def clean(s):
    s = re.sub(r"\*\*", "", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    return s.strip()


def from_fields(d, cat):
    t = clean(d.get("标题", ""))
    if not t:
        return None
    v = clean(d.get("venue", ""))
    tr = get_tr(d.get("TRO标签", ""), v)
    n = clean(d.get("一句话贡献", ""))
    f = clean(d.get("核实状态", "待核实"))
    if "待核实" in f or "二手" in f or "未检索到" in f:
        fshort = "待核实"
    elif "一手" in f:
        fshort = "一手核实"
    else:
        fshort = "二手题录"
    return {
        "t": t,
        "a": clean(d.get("作者", "")),
        "y": get_year(d.get("年月", "")) or get_year(v),
        "v": v[:220],
        "c": cat,
        "ar": clean(d.get("架构标签", ""))[:90],
        "em": clean(d.get("是否真机", "待核实"))[:40],
        "n": n[:160],
        "u": clean(d.get("证据 URL", "")).split(";")[0].split(" ")[0][:180],
        "f": fshort,
        "tr": tr,
        "mr": "是" if "是" in d.get("是否多机器人", "") else "否",
    }


def parse_01(text, cat):
    out = []
    for block in re.findall(r"```text\s*\n(.*?)\n```", text, re.S):
        d = {}
        for line in block.splitlines():
            if "｜" in line:
                k, v = line.split("｜", 1)
                d[k.strip()] = v.strip()
        r = from_fields(d, cat)
        if r:
            out.append(r)
    return out


def parse_singleline(text, cat):
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s[0] in "#|>-*" or s.startswith("**L"):
            continue
        if s.count("｜") < 9:
            continue
        parts = [p.strip() for p in s.split("｜")]
        if len(parts) < 10:
            continue
        # 03 册 §7 行首带 **L01** 前缀
        m = re.match(r"^\*\*L\d+\*\*\s+(.*)$", s)
        if m:
            s = m.group(1)
            parts = [p.strip() for p in s.split("｜")]
        d = dict(zip(FIELDS, parts[:11]))
        r = from_fields(d, cat)
        if r:
            out.append(r)
    return out


def parse_03(text, cat):
    out = []
    for line in text.splitlines():
        m = re.match(r"^\*\*L\d+\*\*\s+(.+)$", line.strip())
        if not m or line.strip().count("｜") < 9:
            continue
        parts = [p.strip() for p in m.group(1).split("｜")]
        if len(parts) < 10:
            continue
        d = dict(zip(FIELDS, parts[:11]))
        r = from_fields(d, cat)
        if r:
            out.append(r)
    return out


def crossref_extra(seen_titles):
    raw = json.loads((OUT / "tro_crossref_raw.json").read_text(encoding="utf-8"))
    out = []
    for it in raw:
        t = (it.get("title") or [""])[0]
        t = re.sub(r"<[^>]+>", "", t).strip()
        if not t or norm(t) in seen_titles:
            continue
        year = 0
        for k in ("published", "issued"):
            try:
                year = int(it.get(k, {}).get("date-parts", [[0]])[0][0])
                break
            except (ValueError, TypeError, IndexError):
                pass
        if year < 2023:
            continue
        if not (STRONG.search(t) and re.search(r"multi|robot|swarm|team|agent|fleet", t, re.I)):
            continue
        vol = str(it.get("volume", ""))
        iss = str(it.get("issue", ""))
        pg = str(it.get("page", ""))
        where = "IEEE T-RO " + (f"{vol}({iss}):{pg}" if vol and iss else (f"{vol}:{pg}" if vol else f"Early Access pp.{pg}"))
        authors = "; ".join(
            ((a.get("given", "") + " " + a.get("family", "")).strip() or a.get("name", ""))
            for a in (it.get("author") or [])
        )
        is_low = bool(LOWLEVEL.search(t)) and not re.search(r"task allocat|task planning|task and motion|temporal logic|behavior tree|coalition|rearrangement", t, re.I)
        out.append({
            "t": t,
            "a": authors,
            "y": year,
            "v": where,
            "c": "⑤ Crossref 查漏·低层协同" if is_low else "⑤ Crossref 查漏·高层规划",
            "ar": "多机器人协同（题录推断）",
            "em": "待核实",
            "n": "Crossref 一手题录命中，四册未收录；仅题名与卷期页，未读摘要/全文。",
            "u": "https://doi.org/" + it.get("DOI", ""),
            "f": "一手核实",
            "tr": "TRO",
            "mr": "是",
        })
    return out


def main():
    papers, seen = [], {}
    for fn, cat in FILES.items():
        text = (OUT / fn).read_text(encoding="utf-8")
        if fn == "01_classic.md":
            rs = parse_01(text, cat)
        elif fn == "03_embodied.md":
            rs = parse_03(text, cat)
        else:
            rs = parse_singleline(text, cat)
        print(fn, "parsed", len(rs))
        papers.extend(rs)

    # 去重（保留先出现的，即靠前分册优先）
    uniq = []
    for p in papers:
        k = norm(p["t"])
        if not k or k in seen:
            continue
        seen[k] = True
        uniq.append(p)
    print("four-book unique:", len(uniq))

    extra = crossref_extra(seen)
    print("crossref extras:", len(extra))
    uniq.extend(extra)
    uniq.sort(key=lambda p: (-p["y"], p["c"], p["t"].lower()))

    # 强制修正：主 agent 一手核验得到的错标
    fixes = {
        "2512.04404": "arXiv:2512.04404 真实题名为《Bridging Probabilistic Inference and Behavior Trees: An Interactive Framework…》，comments 仅标「submitted RAS Journal」；「IIBT」是方法名而非论文题名。",
        "2601.00978": "arXiv:2601.00978 真实题名为《From Perception to Symbolic Task Planning: Vision-Language Guided Human…》，v2 journal_ref 指向 IEEE TASE 2026；Co-Pick/Co-Install 是内部动作名。",
    }
    for p in uniq:
        blob = (p["t"] + p["v"] + p["n"]).lower()
        for key, note in fixes.items():
            if key.replace(".", "") in blob.replace(".", ""):
                p["n"] = (p["n"] + " ｜【主 agent 纠正】" + note)[:200]

    (OUT / "merged_papers.json").write_text(
        json.dumps(uniq, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    js = "const P=" + json.dumps(uniq, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (OUT / "p_array.js").write_text(js, encoding="utf-8")
    print("TOTAL", len(uniq), "| by tr:", {k: sum(1 for p in uniq if p["tr"] == k) for k in sorted({p["tr"] for p in uniq})})
    print("by cat:", {c: sum(1 for p in uniq if p["c"] == c) for c in sorted({p["c"] for p in uniq})})
    print("p_array.js bytes:", (OUT / "p_array.js").stat().st_size)


if __name__ == "__main__":
    main()
