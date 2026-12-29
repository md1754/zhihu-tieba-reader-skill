#!/usr/bin/env python3
"""百度贴吧免登录读取工具（基于 aiotieba 客户端协议，匿名无需 BDUSS/Cookie）。

子命令:
  forum <吧名> [--pn 1] [--rn 15] [--good]
  thread <tid或链接> [--pn 1] [--rn 20] [--lz] [--comments 3]
  comments <tid或链接> <pid> [--pn 1]
  search-in <吧名> <关键词> [--pn 1] [--rn 10] [--only-thread]
  hot

stdout 只输出 JSON。所有接口均不需要登录或 Cookie。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import subprocess
import sys
import urllib.request

# 压低第三方库日志，保证 stdout 只输出干净 JSON
logging.basicConfig(level=logging.CRITICAL)
logging.getLogger().setLevel(logging.CRITICAL)


def ensure_aiotieba():
    try:
        import aiotieba  # noqa: F401
        return
    except ImportError:
        pass
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--user", "-q", "aiotieba"],
        timeout=180,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("自动安装贴吧依赖失败: " + (proc.stderr or "")[-300:])
    import site, importlib
    user_site = site.getusersitepackages()
    if user_site not in sys.path:
        sys.path.insert(0, user_site)
    site.addsitedir(user_site)
    importlib.invalidate_caches()


def emit(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    sys.exit(code)


def parse_tid(value: str) -> int:
    m = re.search(r"/p/(\d+)", value)
    if m:
        return int(m.group(1))
    if value.strip().isdigit():
        return int(value.strip())
    raise ValueError(f"无法从 {value!r} 解析出帖子 tid（支持纯数字或含 /p/数字 的贴吧链接）")


def uname(user) -> str:
    if not user:
        return ""
    return (
        getattr(user, "show_name", None)
        or getattr(user, "nick_name_new", None)
        or getattr(user, "user_name", None)
        or str(getattr(user, "user_id", ""))
    )


def fmt_comment(c):
    return {"author": uname(getattr(c, "user", None)), "text": getattr(c, "text", "") or ""}


def fmt_post(p, comment_limit=0):
    item = {
        "floor": p.floor,
        "pid": p.pid,
        "author": uname(getattr(p, "user", None)),
        "is_lz": bool(getattr(p, "is_thread_author", False)),
        "time": p.create_time,
        "reply_num": getattr(p, "reply_num", 0),
        "text": (getattr(p, "text", "") or "").strip(),
    }
    imgs = []
    try:
        for ct in p.contents:
            if getattr(ct, "src", None):
                imgs.append(ct.src)
    except Exception:
        pass
    if imgs:
        item["images"] = imgs[:6]
    cs = list(getattr(p, "comments", None) or [])
    if comment_limit > 0 and cs:
        item["replies_preview"] = [fmt_comment(x) for x in cs[:comment_limit]]
    return item


async def run_forum(args):
    import aiotieba
    async with aiotieba.Client(BDUSS="") as client:
        ths = await client.get_threads(args.forum, pn=args.pn, rn=args.rn, is_good=args.good)
    items = [
        {
            "tid": t.tid,
            "title": t.title,
            "reply_num": t.reply_num,
            "is_top": bool(t.is_top),
            "author": uname(getattr(t, "user", None)),
            "url": f"https://tieba.baidu.com/p/{t.tid}",
        }
        for t in ths
    ]
    emit({"ok": True, "forum": args.forum, "page": args.pn, "count": len(items), "threads": items})


async def run_thread(args):
    import aiotieba
    tid = parse_tid(args.target)
    pn = args.pn
    m = re.search(r"[?&]pn=(\d+)", args.target)
    if m and pn == 1:
        pn = int(m.group(1))
    async with aiotieba.Client(BDUSS="") as client:
        posts = await client.get_posts(
            tid,
            pn=pn,
            rn=args.rn,
            only_thread_author=args.lz,
            with_comments=args.comments > 0,
            comment_rn=max(args.comments, 1),
        )
    th = getattr(posts, "thread", None)
    fo = getattr(posts, "forum", None)
    title = getattr(th, "title", None) if th else None
    forum_name = (getattr(fo, "fname", None) if fo else None) or (getattr(th, "fname", None) if th else None)
    items = [fmt_post(p, args.comments) for p in posts]
    emit({
        "ok": True,
        "tid": tid,
        "title": title,
        "forum": forum_name,
        "url": f"https://tieba.baidu.com/p/{tid}",
        "page": pn,
        "only_lz": args.lz,
        "count": len(items),
        "has_more": bool(getattr(posts, "has_more", False)),
        "posts": items,
    })


async def run_comments(args):
    import aiotieba
    tid = parse_tid(args.tid)
    async with aiotieba.Client(BDUSS="") as client:
        cs = await client.get_comments(tid, int(args.pid), pn=args.pn)
    emit({
        "ok": True,
        "tid": tid,
        "pid": int(args.pid),
        "page": args.pn,
        "count": len(cs),
        "replies": [fmt_comment(c) for c in cs],
    })


async def run_search_in(args):
    import aiotieba
    async with aiotieba.Client(BDUSS="") as client:
        res = await client.search_in_forum(
            args.forum, args.query, pn=args.pn, rn=args.rn, only_thread=args.only_thread
        )
    items = [
        {
            "tid": r.tid,
            "title": (r.title or "").strip(),
            "snippet": (getattr(r, "text", "") or "").strip()[:400],
            "forum": getattr(r, "fname", None) or args.forum,
            "url": f"https://tieba.baidu.com/p/{r.tid}",
        }
        for r in res
        if getattr(r, "tid", None)
    ]
    emit({"ok": True, "forum": args.forum, "query": args.query, "page": args.pn, "count": len(items), "results": items})


def run_hot(_args):
    req = urllib.request.Request(
        "https://60s.viki.moe/v3/tieba",
        headers={"User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = [
        {"title": d.get("title"), "summary": d.get("description"), "url": d.get("url")}
        for d in (data if isinstance(data, list) else data.get("data", []))
    ]
    emit({"ok": True, "source": "60s /v3/tieba（贴吧热议榜，非全站实时热榜）", "count": len(items), "items": items})


def main():
    ap = argparse.ArgumentParser(description="百度贴吧免登录读取（无需 Cookie）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("forum", help="吧内帖子列表")
    p.add_argument("forum")
    p.add_argument("--pn", type=int, default=1)
    p.add_argument("--rn", type=int, default=15)
    p.add_argument("--good", action="store_true", help="只看精品帖")
    p.set_defaults(fn=run_forum)

    p = sub.add_parser("thread", help="读取帖子楼层正文（默认附带每楼前几条楼中楼）")
    p.add_argument("target", help="tid 数字或贴吧帖子链接")
    p.add_argument("--pn", type=int, default=1)
    p.add_argument("--rn", type=int, default=20)
    p.add_argument("--lz", action="store_true", help="只看楼主")
    p.add_argument("--comments", type=int, default=3, help="每楼附带楼中楼预览条数，0 为不附带")
    p.set_defaults(fn=run_thread)

    p = sub.add_parser("comments", help="读取某楼的楼中楼回复")
    p.add_argument("tid", help="tid 数字或帖子链接")
    p.add_argument("pid", help="楼层 pid（由 thread 命令输出）")
    p.add_argument("--pn", type=int, default=1)
    p.set_defaults(fn=run_comments)

    p = sub.add_parser("search-in", help="在指定贴吧内搜索关键词")
    p.add_argument("forum")
    p.add_argument("query")
    p.add_argument("--pn", type=int, default=1)
    p.add_argument("--rn", type=int, default=10)
    p.add_argument("--only-thread", action="store_true")
    p.set_defaults(fn=run_search_in)

    p = sub.add_parser("hot", help="贴吧热议榜（免登录公共接口）")
    p.set_defaults(fn=run_hot)

    args = ap.parse_args()
    try:
        ensure_aiotieba()
        fn = args.fn
        if asyncio.iscoroutinefunction(fn):
            asyncio.run(fn(args))
        else:
            fn(args)
    except SystemExit:
        raise
    except Exception as e:
        msg = str(e)
        err = getattr(e, "err", None)
        code_str = getattr(err, "code", None) if err else None
        emit({
            "ok": False,
            "error_code": str(code_str or type(e).__name__),
            "error": msg[:300],
            "hint": "350004/220036 通常表示帖子已删除、隐藏或访问受限；若是网络超时，换关键词或改用内置联网搜索查贴吧。",
        }, 1)


if __name__ == "__main__":
    main()
