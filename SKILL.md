---
name: 知乎贴吧查资料第二版
description: 免登录查知乎和百度贴吧，知乎贴吧双向联动，脚本自动取数。遇到比较难、有争议或需要真实经验口碑的问题，或用户提到知乎、贴吧、知乎热榜、贴吧热议、搜知乎回答、看贴吧帖子楼层楼中楼，或发来知乎问题/回答/专栏链接、贴吧帖子链接时使用。只要查知乎就自动跑脚本顺带查贴吧，只要查贴吧就自动跑脚本顺带查知乎，交叉对比后一起回答；用户明确只看其中一边时除外。贴吧全站搜关键词、读正文、楼中楼全部纯脚本无需登录；知乎配官方密钥后纯脚本搜正文和精选评论，免密钥可看热榜。
---

# 知乎贴吧免登录查资料（双向联动）

联动铁律（优先执行，不用用户分别点名）：
- **双向自动带另一边（脚本对脚本）**：本轮只要决定查知乎（跑 `zhihu.py`），必须同一轮跑 `tieba.py search "<关键词>"` 顺带查贴吧；只要决定查贴吧（跑 `tieba.py`），必须同一轮跑 `zhihu.py search "<关键词>"`（若返回 NO_SECRET 则用 `zhihu.py hot` 或一次内置搜索兜底）顺带查知乎。把两边查到的说法合在一起回答，分别标清知乎来源链接和贴吧帖子链接。只有用户明确说“只看知乎”“只看贴吧”“别查另一边”时才单边查。
- **难题自动切过来搜**：遇到比较难、答案有分歧、需要真实使用经验/踩坑/口碑/选购/游戏攻略/事件各方反应的问题，即使用户没说“知乎”“贴吧”两个字，也主动走本技能同时搜知乎和贴吧，用社区实测经验补充回答，附原始链接。纯数学计算、代码语法、翻译改写、日常闲聊不要硬塞社区搜索。
- **贴吧和知乎地位对等**：本技能同时包含知乎脚本 `scripts/zhihu.py` 和贴吧脚本 `scripts/tieba.py`。贴吧脚本不需要知乎 Access Secret，不消耗知乎任何额度；知乎密钥缺失时也只影响知乎官方接口部分，绝不连带停用贴吧脚本。

核心规矩：不打开登录页、不扫码、不索取 Cookie、密码或 z_c0。所有读取优先通过本技能脚本完成（跟视频看片技能一样，AI 只负责判断触发、选关键词和把脚本结果用人话总结）；内置联网搜索只在脚本接口故障时兜底。回答用户时用大白话自然成段，给出原始链接，不要甩接口术语。

## 脚本定位

脚本就在本 SKILL.md 所在目录的 `scripts/` 下（`tieba.py` 和 `zhihu.py`），优先直接用该路径运行。若该路径执行报文件不存在，按顺序尝试以下固定候选路径，**禁止用 `find` 搜索 `/app/.user/skills`**（软链接不跟随会搜空）：

1. `/app/.user/skills/知乎贴吧查资料第二版/scripts/`
2. `/mnt/portal-overlay/.user/skills/知乎贴吧查资料第二版/scripts/`

运行时用 `python3` 调用，shell 超时设 `120`（贴吧脚本首次运行会自动 pip 安装 `aiotieba`，耗时约 10～60 秒，已装过则几秒内返回；若返回 `ModuleNotFoundError` 提示缺少 aiotieba，原地重跑一次同一命令即可）。

## 百度贴吧（全部免密钥、免 Cookie）

- **看帖子正文和楼层**（拿到 tid 或链接后首选）：
  `python3 <scripts>/tieba.py thread <tid或链接> --rn 20`
  默认每楼附带前 3 条楼中楼回复；`--comments 0` 不附带；`--lz` 只看楼主；`--pn 2` 翻第 2 页（链接里带 `?pn=2` 也会自动识别）。输出里的 `pid` 用于下条命令。
- **看某楼完整楼中楼**：
  `python3 <scripts>/tieba.py comments <tid> <pid> --pn 1`
- **逛某个吧 / 看最近帖子 / 精品帖**：
  `python3 <scripts>/tieba.py forum <吧名> --rn 15`（加 `--good` 只看精品）
- **在指定吧内搜关键词**：
  `python3 <scripts>/tieba.py search-in <吧名> "<关键词>" --rn 10`
- **全贴吧按关键词搜帖子（纯脚本首选）**：直接跑 `python3 <scripts>/tieba.py search "<关键词>" --rn 10`（默认按最新排，不用装依赖秒返回；不要主动加 `--hot`，它按综合热度排会翻出十几年前的老帖，只有用户明确要按热度排时才用）。拿到结果里的 tid 后，用上面的 `thread` 命令拉完整楼层和楼中楼。只有该脚本报错或超时时，才改用内置联网搜索工具 `web_search` 兜底。
- **贴吧热议榜**：
  `python3 <scripts>/tieba.py hot`
  走公共免 Key 接口（60s），限速严格，失败不要连续重试，改用内置 `web_search` 查热点即可。

## 知乎

### 1. 先看密钥状态（每个会话第一次查知乎内容前可查一次，热榜不用查）

`python3 <scripts>/zhihu.py auth-status`

### 2. 无密钥（默认就能用，不耗任何额度）

- **知乎热榜**（带问题描述、回答数，实测免登录可用）：
  `python3 <scripts>/zhihu.py hot --limit 20`
- **知乎站内搜回答/文章、读指定问题**：运行 `zhihu.py search` 或 `zhihu.py question` 若返回退出码 2、`error_code` 为 `NO_SECRET`，**不要重试、不要让用户扫码登录知乎网页**。立刻改用内置联网搜索工具 `web_search`：
  - 查主题观点：查询词带“知乎 + 具体关键词”，或组合具体疑问句。
  - 已知热榜问题标题或用户给了问题链接：直接搜问题完整标题（去掉标点噪声），从返回片段提取知乎回答观点与 `zhihu.com/question/...` 链接。
  - 如实说明当前拿的是公开搜索可见片段；需要更全的官方正文段落、赞同数和精选评论时，再按第 4 节一句话提议配置密钥，不强行打断用户当前问题。

### 3. 已配置 Access Secret（官方开放平台接口，优先于内置搜索）

- **搜知乎站内回答/专栏**：`python3 <scripts>/zhihu.py search "<关键词>" --count 10`
  返回每条内容的正文/摘要段落（`text`）、作者、赞同数、评论数、前 3 条精选评论（`top_comments`）和原文链接。查争议或经验时把高赞和反对意见一起呈现。
- **全网搜索**：`python3 <scripts>/zhihu.py search "<关键词>" --global --count 10`
- **看某个问题下的回答摘要**：`python3 <scripts>/zhihu.py question "<问题链接或ID>" --limit 20`（翻页用返回的 `paging.NextOffset` 传给 `--offset`）
- **知乎直答（AI 综合回答）**：`python3 <scripts>/zhihu.py zhida "<问题>"`（仅作补充，正式结论仍以 `search` 原始回答为准）
- **查当日剩余额度**：`python3 <scripts>/zhihu.py quota`
  若返回 `Code=30001` 或额度/频率错误，运行 `quota` 核对后停止重试，自动退回内置 `web_search` 完成本次任务。

### 4. 帮用户配置 Access Secret（只配一次，之后免登录网页）

密钥是知乎数据开放平台的官方接口凭证（Access Secret），不是 Cookie。用户需要先在浏览器打开 `https://developer.zhihu.com/profile` 登录一次开放平台并领取/复制 Access Secret（有每日免费额度，具体数额以页面实时显示为准）。

用户把密钥发来，或明确说“帮我配密钥”后：

```bash
python3 <scripts>/zhihu.py set-secret <<'EOF'
这里替换成用户给的密钥原文
EOF
```

安全红线：密钥只通过上面的 stdin 写入本地持久配置文件（`/mnt/agents/.config/zhihu-tieba-reader/config.json`，权限 0600），不要拼进 `python3 scripts/zhihu.py ...` 的命令参数，不要写进技能目录任何文件，不要打印完整密钥到回复，不要推送到 GitHub。
