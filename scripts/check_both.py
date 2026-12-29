#!/usr/bin/env python3
"""知乎 + 贴吧一键双查脚本（纯标准库，并发查询，一条命令出两边结果）。

用法:
  python3 check_both.py "<关键词>" [--zn 5] [--tn 10] [--pages-tieba 2] [--page-tid 数字或链接]

默认行为:
  1. 并行调知乎官方搜索（读持久密钥，返回正文片段/精选评论/链接）和贴吧全站搜索（按最新排）。
  2. 对贴吧搜索结果中前 --deep 条（默认 2 条）顺手拉出前若干楼正文（如果已有 aiotieba 环境，秒拉；没有则只返回搜索摘要，不强制装依赖拖慢速度）。
  3. 输出单个合并 JSON，包含 zhihu、tieba、errors，供 AI 直接交叉总结并附链接。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://developer.zhihu.com"
MOBILE_UA = "osee2unifiedRelease/23321 (iPhone; iOS 17.0; Scale/3.00)"


def load_secret():
    env = os.environ.get("ZHIHU_ACCESS_SECRET", "").strip()
    if env:
        return env
    for cp in [
        "/mnt/agents/.config/zhihu-tieba-reader/config.json",
        os.path.expanduser("~/.config/zhihu-tieba-reader/config.json"),
    ]:
        try:
            with open(cp, "r", encoding="utf-8") as f:
                s = (json.load(f).get("access_secret") or "").strip()
            if s:
                return s
        except Exception:
            continue
    return None


def clean_html(t: str) -> str:
    t = re.sub(r"</?em>", "", t or "")
    t = re.sub(r"<[^>]+>", "", t)
    return t.replace("&nbsp;", " ").strip()


def strip_utm(url: str) -> str:
    if not url:
        return ""
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def fetch_zhihu(query: str, count: int):
    secret = load_secret()
    if not secret:
        return {"ok": False, "skipped": "no_secret", "items": [], "hint": "未找到知乎密钥，请用 zhihu.py hot 或联网搜索兜底知乎侧"}
    params = urllib.parse.urlencode({"Query": query, "Count": min(max(count, 1), 10)})
    req = urllib.request.Request(
        f"{API_BASE}/api/v1/content/zhihu_search?{params}",
        headers={
            "User-Agent": MOBILE_UA,
            "Accept": "application/json",
            "Authorization": f"Bearer {secret}",
            "X-Request-Timestamp": str(int(time.time())),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            j = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")[:200]
        return {"ok": False, "error": f"HTTP {e.code}: {raw}", "items": []}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200], "items": []}

    if j.get("Code") != 0:
        return {"ok": False, "error_code": j.get("Code"), "error": j.get("Message"), "items": []}
    items = []
    for it in ((j.get("Data") or {}).get("Items") or []):
        comments = [clean_html(c.get("Content")) for c in (it.get("CommentInfoList") or [])[:2]]
        items.append({
            "title": clean_html(it.get("Title")),
            "type": it.get("ContentType"),
            "author": it.get("AuthorName"),
            "vote_up": it.get("VoteUpCount"),
            "text": clean_html(it.get("ContentText")),
            "top_comments": [c for c in comments if c],
            "url": strip_utm(it.get("Url")),
        })
    return {"ok": True, "count": len(items), "items": items}


def fetch_tieba(query: str, count: int, pn: int = 1):
    params = [("kw", ""), ("only_thread", 1), ("pn", pn), ("rn", count), ("sm", 1), ("word", query)]
    raw = "".join(f"{k}={v}" for k, v in sorted(params)) + "tiebaclient!!!"
    sign = hashlib.md5(raw.encode("utf-8")).hexdigest()
    body = urllib.parse.urlencode(params + [("sign", sign)]).encode("utf-8")
    req = urllib.request.Request(
        "http://tiebac.baidu.com/c/s/searchpost",
        data=body,
        headers={"User-Agent": "bdtb for Android 12.64.1.0", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            j = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)[:200], "items": []}
    if int(j.get("error_code") or 0) != 0:
        return {"ok": False, "error_code": j.get("error_code"), "error": j.get("error_msg"), "items": []}
    items = []
    for p in j.get("post_list") or []:
        tid = p.get("tid")
        items.append({
            "tid": tid,
            "title": clean_html(p.get("title")),
            "snippet": clean_html(p.get("content"))[:300],
            "forum": p.get("fname") or "",
            "url": f"https://tieba.baidu.com/p/{tid}" if tid else "",
            "floors_preview": [],
        })
    return {"ok": True, "count": len(items), "items": items}


def attach_tieba_floors(items, top_n: int, rn: int):
    try:
        import aiotieba
    except ImportError:
        return "未预装 aiotieba，本次只返回贴吧搜索摘要；需要读全楼时跑 tieba.py thread <tid>"
    import asyncio

    async def _load():
        out = []
        async with aiotieba.Client(BDUSS="") as client:
            for it in items[:top_n]:
                try:
                    ps = await client.get_posts(int(it["tid"]), pn=1, rn=rn)
                    th = getattr(ps, "thread", None)
                    if th and getattr(th, "title", None):
                        it["title"] = th.title
                    floors = []
                    for p in list(ps)[:rn]:
                        txt = (getattr(p, "text", "") or "").strip()
                        u = getattr(p, "user", None)
                        name = (getattr(u, "show_name", None) or getattr(u, "user_name", "")) if u else ""
                        floors.append({"floor": p.floor, "author": name, "text": txt[:500]})
                    it["floors_preview"] = floors
                except Exception as e:
                    it["floor_error"] = str(e)[:100]
        return out

    asyncio.run(_load())
    return None


def main():
    ap = argparse.ArgumentParser(description="知乎+贴吧一键双查")
    ap.add_argument("query")
    ap.add_argument("--zn", type=int, default=5, help="知乎返回条数（最多10）")
    ap.add_argument("--tn", type=int, default=8, help="贴吧返回条数")
    ap.add_argument("--deep", type=int, default=2, help="自动拉前几条贴吧帖子的楼层正文，0 为不拉")
    ap.add_argument("--floor-rn", type=int, default=6, help="每帖附带楼层数")
    args = ap.parse_args()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_zh = ex.submit(fetch_zhihu, args.query, args.zn)
        f_tb = ex.submit(fetch_tieba, args.query, args.tn)
        zh = f_zh.result()
        tb = f_tb.result()

    note = None
    if args.deep > 0 and tb.get("items"):
        note = attach_tieba_floors(tb["items"], args.deep, args.floor_rn)

    result = {
        "ok": bool(zh.get("ok") or tb.get("ok")),
        "query": args.query,
        "zhihu": zh,
        "tieba": tb,
    }
    if note:
        result["tieba_note"] = note
    result["usage_note"] = "请分别综合知乎和贴吧观点、用大白话交叉回答并附上方链接；若某一边报错或空结果，如实说明并用联网搜索补齐那一边。"
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
