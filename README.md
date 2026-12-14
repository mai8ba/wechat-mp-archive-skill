<div align="center">

<img src="assets/icon.png" width="120" alt="麦爸 AI 提效">

# 微信公众号文章归档 · 命令行版

**把公众号文章和评论批量备份到本地——不用开网页，命令行搞定。**

</div>

## 这是啥

原项目 [`wallechfox/wechat-mp-archive`](https://github.com/wallechfox/wechat-mp-archive) 是个网页工具：要 `python app.py` 再开浏览器操作。这个仓库把它改成了**命令行版**——直接调它背后真正干活的那些函数，扔掉网页界面。

- ✅ 全程命令行（也能出个编号菜单一步步问答）
- ✅ 只有微信读书扫码那一步需要看一张二维码图片
- ✅ 文章 + 评论批量导出 Markdown / HTML / TXT / PDF
- ✅ 正文图片自动下载到本地，断网也能完整阅读
- ✅ 首次运行自动装依赖，开箱即用

这是一个 [WorkBuddy](https://www.workbuddy.cn/) Skill，也可以当普通命令行工具直接用。

## 三种模式

| 模式 | 数据源 | 登录 | 能拿评论 |
|---|---|---|---|
| 1 · 我的号 | 公众号后台 | 弹浏览器扫码 | ✅ 完整（含回复/点赞） |
| 2 · 别人的号 | 微信读书 | 一张二维码图片扫码 | ❌ 仅正文 |
| 3 · 链接下载 | 文章直链 | 免登录 | ❌ 仅正文 |

> 评论只有自己的号能抓（微信官方限制）。模式2/3 只能拿正文。

## 快速开始

需要 Python 3.10+。首次运行会自动建虚拟环境并装依赖（走清华镜像）。

```bash
# 自检（依赖、浏览器、凭证）
python scripts/cli.py doctor

# 方式一：交互式菜单（自己敲）
python scripts/cli.py

# 方式二：子命令（脚本/AI 调用，结果在最后一行 RESULT 开头的 JSON 里）
python scripts/cli.py qr weread                          # 生成微信读书二维码，拿 uuid 和图片路径
python scripts/cli.py login weread <uuid>                # 微信扫码后等登录，自动存 Cookie
python scripts/cli.py list --mode 2 --keyword "公众号名"  # 拉文章列表（带编号）
python scripts/cli.py export --mode 2 --select 1,3,5 --formats markdown,pdf

# 自己的号（含评论）
python scripts/cli.py login mp                           # 弹浏览器扫码
python scripts/cli.py list --mode 1
python scripts/cli.py export --mode 1 --select all --comments

# 直接贴链接（免登录）
python scripts/cli.py download --urls "https://mp.weixin.qq.com/s/xxx" --formats markdown,txt
```

Run `python scripts/cli.py <命令> --help` 看每个子命令的参数。

## 输出

默认落在 `~/.wechat-mp-archive/output/`：

```
output/
├── 公众号名_2026-12-14/          # 模式1/2
│   ├── 2026-09-20_文章标题.md
│   ├── 2026-09-20_文章标题.pdf
│   └── 2026-09-20_文章标题/images/
├── 读者导出_2026-12-14/          # 模式3
└── xxx公众号文章链接.txt          # 模式2 自动导出的短链清单
```

凭证存在 `~/.wechat-mp-archive/config.json`，**不会写进本仓库**。

## 安装成 WorkBuddy Skill

把这个仓库的 `SKILL.md`、`scripts/`、`references/`、`assets/` 放到 `~/.workbuddy/skills/wechat-mp-archive/`，然后在对话里说"导出某某公众号"即可。

## 目录结构

```
├── SKILL.md                  # WorkBuddy Skill 说明书
├── README.md
├── references/modes.md       # 三种模式详解 + 常见问题排查
├── assets/                   # 图标 + 作者二维码
└── scripts/
    ├── cli.py                # 命令行入口（菜单 + 子命令）
    └── wechat_mp/
        ├── app.py            # 核心引擎（来自上游项目）
        └── requirements.txt
```

## 遇到风控 / 环境异常怎么办

微信对高频直连会回一个「环境异常，完成验证后即可继续访问」的页面。这不是封号，只影响脚本直连原文这一条路。

1. 先停手别硬刷（越刷越久）；
2. 跑一次 `python scripts/cli.py verify`，会弹一个浏览器窗口，**你在窗口里点「去验证」完成滑块**（一般 10 秒内）；
3. 继续 `export`，抓取会自动按「微信读书正文 → 短链直连 → 受控浏览器」三级回退，日志会写明用了哪条通路。

验证凭据存在 `~/.wechat-mp-archive/chrome-profile/`，同一台机器复用；删掉就要重新验证一次。

## 已知限制

- 导出是逐篇串行（每篇间隔 2.5~5 秒随机、补链接 1.2~2.8 秒随机），为的是防微信风控。别改小。
- 微信读书 Cookie（`wr_skey`）约 30 分钟过期：报 `-2012 登录超时` 就重新 `qr weread` + `login weread`；导出会第一篇发现就中止，不会空转。
- 微信读书列表是索引快照，部分已删文章取不到正文，重试无效。
- 公众号后台 token 时效短，报 `ret≠0` 就重新扫码登录。
- PDF 转换需要本机装 Chrome / Edge。

## 免责声明

仅供个人学习、本地备份使用。请遵守微信公众平台协议与相关法律法规，勿用于商业或非法用途。本项目不破解协议、不绕过风控。

## License

[MIT](LICENSE) · 作者：麦爸
