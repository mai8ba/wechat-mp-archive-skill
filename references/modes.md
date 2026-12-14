# 三种模式详解与排查

## 模式对照表

| | 模式1 我的号 | 模式2 别人的号 | 模式3 链接下载 |
|---|---|---|---|
| 数据源 | 公众号后台「发表记录」/「原创」列表 + 评论接口 | 微信读书 weread.qq.com 整号索引 | mp.weixin.qq.com/s/xxx 直链 |
| 登录 | 弹浏览器扫码（后台 token/fingerprint/Cookie） | 一张二维码图片扫码（纯 HTTP Cookie） | 免登录 |
| 能拿正文 | ✅ | ✅ | ✅ |
| 能拿评论 | ✅ 完整（含回复/点赞/精选） | ❌ 微信读书不提供 | ❌（除非配合抓包凭证） |
| 短链清单 | — | ✅ 自动存 `文章链接.txt` | — |
| 典型场景 | 备份自己的号、要评论 | 归档竞品/喜欢的号 | 零散几篇文章 |

## 输出目录结构

根目录：`~/.wechat-mp-archive/output/`

```
output/
├── 公众号名_2026-12-14/                # 模式1/2，每篇一个子文件夹（subdir）
│   ├── 2026-09-20_文章标题.md
│   ├── 2026-09-20_文章标题.html
│   ├── 2026-09-20_文章标题.txt
│   ├── 2026-09-20_文章标题.pdf
│   └── 2026-09-20_文章标题/
│       └── images/                     # 本地化图片
├── 读者导出_2026-12-14/                # 模式3
│   └── 2026-09-20_文章标题/…
└── 261014某某公众号文章链接.txt         # 模式2 自动导出的短链清单
```
`--layout flat` 时文章文件直接放根目录，图片放 `文章标题_files/`。

Markdown 结构：标题 + 发布时间/原文链接 + 正文（图片/表格/列表/引用本地化）+ `## 评论（N 条）`（仅模式1）。

## 凭证存储

`~/.wechat-mp-archive/config.json`，字段：
- `weread_cookie` — 模式2（`wr_vid` / `wr_skey` / `wr_rt`）
- `token` / `fingerprint` / `mp_cookie` — 模式1
- `keyword` / `output_dir` / `article_source` 等设置项

`config clear` 只清凭证，不动其他设置。评论映射缓存 `comment_map_cache.json` 会加速重复导出。

## 常见问题排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `doctor` 报 ok:false | 缺依赖或没浏览器 | 重跑 `setup`；装 Chrome/Edge |
| 模式1 报 `ret≠0` / 评论报错 | 后台 token 过期（时效短） | 重新 `login mp` |
| 模式2 登录失败 | 二维码过期或 Cookie 失效 | 重新 `qr weread` + `login weread` |
| 某篇报「页面无 js_content（62 字节）」 | 微信读书只有索引、原文已删/下架 | 已知限制，重试无效 |
| 单篇链接「未提取到正文」 | 链接失效或触发风控 | 换链接，或走模式2 整号拉 |
| 列表条目比实际多/有重复标题 | 微信读书按 `originalId` 收录累积 | 去重后仍可能残留，正常 |
| PDF 转换失败 | 没找到 Chrome/Edge | `doctor` 看 chrome 路径，装浏览器 |
| 导出很慢 | 串行限速防风控（约1篇/1.2秒） | 正常，勿改并发 |
| 列表条目数远大于预期 | 模式1「发表记录」含转载/未原创 | 想只要原创：`--source orignal` |

## 参数速查

**list**：`--mode 1|2` `--keyword 名称/链接` `--max N`（限 N 篇，0=全部）`--from/--to 日期` `--source publish|orignal` `--no-short-urls`（模式2 不补短链，更快）

**export**：`--mode` `--select all|1,3,5` `--formats markdown,html,txt,pdf` `--layout subdir|flat` `--no-images` `--comments` `--output 目录`

**download**：`--urls URL...` 其余同 export

## 输出/速度提示
- 图片本地化会把正文里的远程图下载到 `images/`（或 flat 模式的 `*_files/`），断网也能看。
- `--no-images` 关图能显著加快导出，正文保留远程图片地址。
- 模式2 默认拉完列表后在后台补文章短链（约1篇/秒），不阻塞勾选下载；补到的短链存成 txt。

## 风控：环境异常 / 登录超时（2026-12 实测）

| 现象 | 原因 | 处理 |
|---|---|---|
| 页面只有「环境异常 / 去验证」 | 高频直连 `mp.weixin.qq.com` 被要求人机验证，非封号 | 停手 → `verify` 弹窗手动过验证一次 → 继续 export |
| 日志 `页面无 js_content（约 62 字节）`、`errCode -2012` | 微信读书 `wr_skey` 约 30 分钟过期 | 重新 `qr weread` + `login weread <uuid>`；export 会第一篇就中止提示，不会空转 |
| `页面无 js_content（约 2.5MB）` | 微信读书对新文章只下发纯脚本页，正文靠 JS 加载 | 走直连/受控浏览器回退；批量前先 `verify` 预热 |
| 日志 `直连被拦（环境异常），已改用受控浏览器抓取成功` | 三级回退生效，正常 | 无需处理 |

抓取三级回退：**微信读书正文 → 短链直连 → 受控浏览器（验证过的 profile）**。
受控浏览器 profile 固定在 `~/.wechat-mp-archive/chrome-profile/`，验证凭据跟着它走；删掉就要重新验证一次。
节奏：篇间 2.5~5 秒随机、补链接 1.2~2.8 秒随机——**不要为了快改小**，重回高频会再次触发风控。
