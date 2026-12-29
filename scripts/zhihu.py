#!/usr/bin/env python3
"""知乎免网页登录查询工具（纯标准库，无需 Cookie）。

免密钥直接可用:
  hot [--limit 20]          知乎热榜（走知乎官方移动端公开接口，带问题描述，不消耗开放平台额度）

配置 Access Secret 后可用（官方开放平台接口，不是爬虫 Cookie）:
  search <关键词> [--count 10] [--global] [--filter 表达式] [--search-db all]
  question <问题ID或链接> [--limit 20] [--offset 0]
  zhida <问题> [--model zhida-fast-1p5]
  quota

密钥管理（永不回显完整密钥）:
  auth-status
  set-secret                从标准输入读取密钥保存到本地持久目录（权限 0600）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MOBILE_UA = "osee2unifiedRelease/23321 (iPhone; iOS 17.0; Scale/3.00)"
API_BASE = "https://developer.zhihu.com"


def config_path() -> str:
    persistent_dir = "/mnt/agents/.config/zhihu-tieba-reader"
    try:
        os.makedirs(persistent_dir, exist_ok=True)
        return os.path.join(persistent_dir, "config.json")
    except Exception:
        home = os.path.expanduser("~/.config/zhihu-tieba-reader")
        os.makedirs(home, exist_ok=True)
        return os.path.join(home, "config.json")


def load_secret():
    env = os.environ.get("ZHIHU_ACCESS_SECRET", "").strip()
    if env:
        return env, "env"
    cp = config_path()
    try:
        with open(cp, "r", encoding="utf-8") as f:
            s = (json.load(f).get("access_secret") or "").strip()
        if s:
            return s, "file"
    except Exception:
        pass
    return None, None


def mask(s: str) -> str:
    if len(s) <= 8:
        return "****"
    return s[:4] + "****" + s[-4:]


def emit(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    sys.exit(code)


def http_json(url: str, method="GET", params=None, body=None, secret=None, timeout=25):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    headers = {"User-Agent": MOBILE_UA, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
        headers["X-Request-Timestamp"] = str(int(time.time()))
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")[:500]
        try:
            j = json.loads(raw)
            msg = j.get("Message") or j.get("message") or (j.get("error") or {}).get("message") or raw
            code = j.get("Code") or (j.get("error") or {}).get("code") or e.code
            return {"_http_error": True, "Code": code, "Message": str(msg)}
        except Exception:
            return {"_http_error": True, "Code": e.code, "Message": raw}
    except Exception as e:
        return {"_http_error": True, "Code": type(e).__name__, "Message": str(e)[:300]}


def clean_text(t: str) -> str:
    if not t:
        return ""
    t = re.sub(r"</?em>", "", t)
    return re.sub(r"<[^>]+>", "", t).strip()


def strip_utm(url: str) -> str:
    if not url:
        return ""
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def require_secret():
    secret, source = load_secret()
    if not secret:
        emit({
            "ok": False,
            "error_code": "NO_SECRET",
            "message": "未配置知乎开放平台 Access Secret。",
            "fallback": "不要反复重试或让用户扫码登录知乎网页。改用内置 web_search 工具搜索（查询词加“知乎”或直接用问题标题），用搜索返回的正文片段与链接回答；热榜直接用 zhihu.py hot。",
            "setup_hint": "想解锁官方知乎搜索（带正文、赞同数、精选评论），可在 https://developer.zhihu.com/profile 登录一次领取免费 Access Secret，再运行 set-secret 写入本地。",
        }, 2)
    return secret


def check_api(j, label):
    if j.get("_http_error") or (isinstance(j.get("Code"), int) and j.get("Code") != 0):
        emit({
            "ok": False,
            "error_code": str(j.get("Code", "HTTP_ERROR")),
            "message": j.get("Message") or j.get("message") or f"{label} 调用失败",
            "hint": "Code=30001 或提示频率/额度限制时，运行 zhihu.py quota 查看剩余额度，不要高频重试。",
        }, 1)


def cmd_auth_status(_args):
    s, src = load_secret()
    emit({
        "ok": True,
        "configured": bool(s),
        "source": src,
        "masked": mask(s) if s else None,
        "config_file": config_path(),
    })


def cmd_set_secret(_args):
    s = sys.stdin.read().strip()
    if not s or len(s) < 10 or any(ch.isspace() for ch in s):
        emit({"ok": False, "message": "标准输入里的密钥为空或格式不对（应为不含空白的字符串）。"}, 1)
    cp = config_path()
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    with open(cp, "w", encoding="utf-8") as f:
        json.dump({"access_secret": s}, f)
    os.chmod(cp, stat.S_IRUSR | stat.S_IWUSR)
    emit({"ok": True, "saved_to": cp, "masked": mask(s), "note": "已保存在本地持久目录，未写入技能文件；之后换会话也能直接用。"})


def cmd_hot(args):
    j = http_json(
        "https://api.zhihu.com/topstory/hot-lists/total",
        params={"limit": min(max(args.limit, 1), 50)},
        timeout=20,
    )
    if isinstance(j, dict) and isinstance(j.get("data"), list) and j["data"]:
        items = []
        for d in j["data"][: args.limit]:
            t = d.get("target") or {}
            qid = t.get("id")
            items.append({
                "title": t.get("title"),
                "description": (t.get("excerpt") or "").strip(),
                "answer_count": t.get("answer_count"),
                "follower_count": t.get("follower_count"),
                "url": f"https://www.zhihu.com/question/{qid}" if qid else strip_utm(t.get("url")),
            })
        emit({"ok": True, "source": "知乎官方移动端公开热榜接口（免密钥、不耗开放平台额度）", "count": len(items), "items": items})
    # 回退 60s v3
    j2 = http_json("https://60s.viki.moe/v3/zhihu", timeout=20)
    if isinstance(j2, list):
        items = [{"title": d.get("title"), "description": d.get("description"), "url": d.get("url")} for d in j2[: args.limit]]
        emit({"ok": True, "source": "60s /v3/zhihu 备用源", "count": len(items), "items": items})
    emit({"ok": False, "message": "热榜两个免登录源都暂时没拿到数据，请改用内置 web_search 搜“知乎热榜”。"}, 1)


def cmd_search(args):
    secret = require_secret()
    if args.global_search:
        params = {"Query": args.query, "Count": min(max(args.count, 1), 20)}
        if args.filter:
            params["Filter"] = args.filter
        if args.search_db:
            params["SearchDB"] = args.search_db
        j = http_json(f"{API_BASE}/api/v1/content/global_search", params=params, secret=secret)
    else:
        params = {"Query": args.query, "Count": min(max(args.count, 1), 10)}
        j = http_json(f"{API_BASE}/api/v1/content/zhihu_search", params=params, secret=secret)
    check_api(j, "知乎搜索")
    items_raw = ((j.get("Data") or {}).get("Items")) or []
    items = []
    for it in items_raw:
        comments = [clean_text(c.get("Content")) for c in (it.get("CommentInfoList") or [])[:3]]
        items.append({
            "title": clean_text(it.get("Title")),
            "type": it.get("ContentType"),
            "author": it.get("AuthorName"),
            "vote_up": it.get("VoteUpCount"),
            "comment_count": it.get("CommentCount"),
            "authority_level": it.get("AuthorityLevel"),
            "text": clean_text(it.get("ContentText")),
            "top_comments": [c for c in comments if c],
            "url": strip_utm(it.get("Url")),
        })
    emit({
        "ok": True,
        "mode": "global" if args.global_search else "zhihu",
        "query": args.query,
        "note": "ContentText 为官方返回的正文或摘要片段；需要某个问题的更多回答摘要用 question 子命令。",
        "count": len(items),
        "results": items,
    })


def cmd_question(args):
    secret = require_secret()
    q = args.target.strip()
    m = re.search(r"question/(\d+)", q)
    qid = m.group(1) if m else (q if q.isdigit() else None)
    if not qid:
        emit({"ok": False, "message": "请传入知乎问题链接（zhihu.com/question/数字）或纯数字问题 ID。"}, 1)
    url = f"https://www.zhihu.com/question/{qid}"
    j = http_json(
        f"{API_BASE}/api/v1/content/question_answers",
        params={"QuestionUrl": url, "Offset": max(args.offset, 0), "Limit": min(max(args.limit, 1), 50)},
        secret=secret,
    )
    check_api(j, "问题回答摘要")
    data = j.get("Data") or {}
    items = [
        {"summary": it.get("Summary") or "", "url": strip_utm(it.get("Url")), "type": it.get("ContentType")}
        for it in (data.get("Items") or [])
    ]
    emit({
        "ok": True,
        "question_url": url,
        "count": len(items),
        "paging": data.get("Paging"),
        "note": "Summary 是官方返回的摘要或截取文本，不是每条回答全文。",
        "answers": items,
    })


def cmd_zhida(args):
    secret = require_secret()
    j = http_json(
        f"{API_BASE}/v1/chat/completions",
        method="POST",
        body={
            "model": args.model,
            "messages": [{"role": "user", "content": args.query}],
            "stream": False,
        },
        secret=secret,
        timeout=90,
    )
    if j.get("_http_error") or not j.get("choices"):
        emit({"ok": False, "error": j.get("Message") or j.get("error") or j}, 1)
    msg = (j["choices"][0].get("message") or {})
    emit({"ok": True, "model": j.get("model"), "answer": msg.get("content") or "", "note": "知乎直答为 AI 综合答案；严肃查资料请配合 search 拿原始回答链接交叉核对。"})


def cmd_quota(_args):
    secret = require_secret()
    j = http_json(f"{API_BASE}/api/v1/quota", secret=secret)
    check_api(j, "额度查询")
    data = j.get("Data")
    rows = data if isinstance(data, list) else (data.get("Items") if isinstance(data, dict) else data)
    emit({"ok": True, "quota": rows})


def main():
    ap = argparse.ArgumentParser(description="知乎免网页登录查询（官方接口）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("hot")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_hot)

    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--global", dest="global_search", action="store_true", help="全网搜索（默认搜知乎站内）")
    p.add_argument("--filter", default=None, help='如 host=="example.com" AND publish_time>=1778494631')
    p.add_argument("--search-db", default=None, choices=["all", "realtime", "static"])
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("question")
    p.add_argument("target", help="知乎问题 URL 或纯数字 ID")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--offset", type=int, default=0)
    p.set_defaults(fn=cmd_question)

    p = sub.add_parser("zhida")
    p.add_argument("query")
    p.add_argument("--model", default="zhida-fast-1p5", choices=["zhida-fast-1p5", "zhida-thinking-1p5", "zhida-agent"])
    p.set_defaults(fn=cmd_zhida)

    p = sub.add_parser("quota")
    p.set_defaults(fn=cmd_quota)

    p = sub.add_parser("auth-status")
    p.set_defaults(fn=cmd_auth_status)

    p = sub.add_parser("set-secret")
    p.set_defaults(fn=cmd_set_secret)

    args = ap.parse_args()
    try:
        args.fn(args)
    except SystemExit:
        raise
    except Exception as e:
        emit({"ok": False, "error_code": type(e).__name__, "message": str(e)[:300]}, 1)


if __name__ == "__main__":
    main()
