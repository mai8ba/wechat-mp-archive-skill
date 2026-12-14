#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
微信公众号文章归档 —— 命令行入口（无网页界面）

这个脚本直接调用 app.py 里真正干活的那些函数，把原来的网页操作
改成命令行。两种用法：

  1) 人直接在终端用（交互式菜单）：
       python cli.py            # 或 python cli.py menu

  2) WorkBuddy / 脚本自动化用（子命令，结果在最后一行 "RESULT " 开头的 JSON 里）：
       python cli.py setup                       # 首次：建虚拟环境+装依赖（幂等）
       python cli.py doctor                      # 自检：依赖/浏览器/凭证/环境
       python cli.py qr weread [--show]          # 生成微信读书登录二维码图片
       python cli.py login weread <uuid>         # 等扫码，成功后把 Cookie 存好
       python cli.py login mp                    # 公众号后台扫码（会弹浏览器）
       python cli.py list --mode 2 --keyword 名字   # 拉文章列表（带编号）
       python cli.py export --mode 2 --select 1,3,5 --formats md,pdf
       python cli.py download --urls URL1 URL2 --formats md
       python cli.py config show                 # 看当前凭证/设置
       python cli.py config set keyword=名字      # 改设置
       python cli.py config clear                # 清空凭证

设计要点：
  - 凭证和输出都放在 ~/.wechat-mp-archive/，不写进 skill 目录（避免打包时泄露）。
  - 微信读书扫码只需一张二维码图片，用 qr 命令拿到路径后展示给人扫即可。
  - list 结果缓存在 state/articles.json，export 按编号取，支持"先列表→勾选→导出"。
"""

import json
import os
import subprocess
import sys
import time
import base64
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS.parent
CORE_DIR = SCRIPTS / "wechat_mp"
REQUIREMENTS = CORE_DIR / "requirements.txt"

DATA_DIR = Path.home() / ".wechat-mp-archive"
STATE_DIR = DATA_DIR / "state"
OUTPUT_ROOT = DATA_DIR / "output"
STATE_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
ARTICLES_CACHE = STATE_DIR / "articles.json"


def _venv_python() -> Path:
    if os.name == "nt":
        return SKILL_DIR / ".venv" / "Scripts" / "python.exe"
    return SKILL_DIR / ".venv" / "bin" / "python"


def _maybe_reexec():
    """若 skill 内已有虚拟环境，自动切过去执行自己。setup 命令不重入。"""
    argv = sys.argv[1:]
    if argv and argv[0] == "setup":
        return
    vp = _venv_python()
    if vp.exists():
        # 用 sys.prefix 判断当前是否已在虚拟环境内（venv python 是符号链接，
        # 不能用 resolve() 比路径）。base_prefix != prefix 说明已在某个 venv 里。
        in_venv = getattr(sys, "prefix", "") != getattr(sys, "base_prefix", "")
        if not in_venv:
            os.execv(str(vp), [str(vp), str(Path(__file__).resolve())] + argv)


def _run(cmd, **kw):
    return subprocess.run(cmd, **kw)


def cmd_setup(argv):
    """创建虚拟环境并安装依赖。可重复运行。"""
    vp = _venv_python()
    if not vp.exists():
        print("[setup] 创建虚拟环境 ...")
        _run([sys.executable, "-m", "venv", str(SKILL_DIR / ".venv")], check=True)
    print("[setup] 安装依赖（flask / requests / playwright，走清华镜像加速）...")
    try:
        _run([str(vp), "-m", "pip", "install", "--disable-pip-version-check",
              "-i", "https://pypi.tuna.tsinghua.edu.cn/simple",
              "-r", str(REQUIREMENTS)], check=True)
    except Exception:
        # 镜像不可用时回退默认源
        print("[setup] 镜像失败，回退默认源 ...")
        _run([str(vp), "-m", "pip", "install", "--disable-pip-version-check",
              "-r", str(REQUIREMENTS)], check=True)
    print("[setup] 完成。")
    print("RESULT " + json.dumps({"ok": True, "venv": str(vp)}, ensure_ascii=False))


# ------------------------ app 之后才 import（setup 不需要依赖） ------------------------
_maybe_reexec()

# setup 必须在 import app 之前执行：此时系统 python 可能还没有 flask/requests
if len(sys.argv) > 1 and sys.argv[1] == "setup":
    cmd_setup(sys.argv[2:])
    sys.exit(0)

try:
    sys.path.insert(0, str(CORE_DIR))
    import app as core
except ModuleNotFoundError as e:
    # 缺依赖就自动装一次（幂等），装完重新执行自己；用户无需手动敲 setup
    print(f"[首次运行] 缺少 {e.name}，正在自动安装依赖 ...", file=sys.stderr)
    try:
        cmd_setup([])
    except Exception as setup_err:
        print(f"[自动安装失败] {setup_err}。请手动运行： python {Path(__file__).name} setup",
              file=sys.stderr)
        sys.exit(2)
    os.execv(str(_venv_python()),
             [str(_venv_python()), str(Path(__file__).resolve())] + sys.argv[1:])

# 把凭证/缓存/输出重定向到用户主目录，不污染 skill 目录
core.CONFIG_FILE = DATA_DIR / "config.json"
core.COMMENT_MAP_CACHE = DATA_DIR / "comment_map_cache.json"
core.OUTPUT_ROOT = OUTPUT_ROOT
core.load_config()


def result(obj):
    """给自动化调用的结果行：统一以 RESULT 开头，方便解析。"""
    print("RESULT " + json.dumps(obj, ensure_ascii=False), flush=True)


def new_task(cfg):
    tid = core.new_task_id()
    core.TASKS[tid] = {"status": "running", "log": [], "result": None,
                       "error": None, "cfg": cfg, "stop": False}
    return tid


# ------------------------------- 依赖 / 环境自检 -------------------------------

def cmd_doctor(argv):
    import importlib.util
    deps = {m: bool(importlib.util.find_spec(m)) for m in ("flask", "requests", "playwright")}
    chrome = core.find_chromium_executable()
    cfg = dict(core.CONFIG)
    masked = {}
    for k in ("weread_cookie", "mp_cookie", "token", "fingerprint"):
        v = cfg.get(k, "")
        masked[k] = ("已设置(" + str(v)[:6] + "…)") if v else "未设置"
    ok = all(deps.values()) and bool(chrome)
    result({"ok": ok, "deps": deps, "chrome": chrome, "credentials": masked,
            "config_file": str(core.CONFIG_FILE), "output_root": str(OUTPUT_ROOT),
            "hint": "" if ok else "缺依赖请运行 setup；PDF/公众号扫码需要本机安装 Chrome 或 Edge"})


# ------------------------------- 扫码登录 -------------------------------

def cmd_qr(argv):
    """生成微信读书登录二维码图片。--show 时用系统默认看图程序弹出。"""
    import requests
    show = "--show" in argv
    sess = requests.Session()
    sess.trust_env = False
    qr = core._weread_qr_data(sess)
    uuid = qr.get("uuid", "")
    if not uuid:
        result({"ok": False, "error": "未取到二维码 uuid"})
        return
    b64 = (qr.get("qrcode") or {}).get("qrcodebase64", "")
    img_path = DATA_DIR / f"weread_qr_{uuid[:8]}.jpg"
    if b64:
        img_path.write_bytes(base64.b64decode(b64))
    else:
        img_path.write_bytes(
            requests.get(f"https://open.weixin.qq.com/connect/qrcode/{uuid}", timeout=15).content)
    if show:
        try:
            if sys.platform == "darwin":
                _run(["open", str(img_path)])
            elif os.name == "nt":
                os.startfile(str(img_path))
            else:
                _run(["xdg-open", str(img_path)])
        except Exception:
            pass
    result({"ok": True, "uuid": uuid, "qr_path": str(img_path),
            "hint": "用微信扫这张二维码并在手机上确认，然后运行： login weread <uuid>"})


def cmd_verify(argv):
    """打开受控浏览器窗口，等人工过一次微信「环境异常」验证；之后抓取都走这个 profile。"""
    import argparse
    p = argparse.ArgumentParser(prog="verify")
    p.add_argument("--url", default="")
    ns = p.parse_args(argv)
    url = ns.url.strip()
    if not url and ARTICLES_CACHE.exists():
        try:
            cached = json.loads(ARTICLES_CACHE.read_text(encoding="utf-8"))
            url = next((a.get("url") for a in (cached.get("articles") or []) if a.get("url")), "")
        except Exception:
            url = ""
    if not url:
        result({"ok": False, "error": "没有可用的文章链接：先运行 list 拿到文章的 url，或用 --url 指定"})
        return
    print(f"[验证] 打开浏览器窗口：{url[:70]} …", flush=True)
    print("[验证] 若出现「环境异常」，请点绿色「去验证」并完成滑块；成功后窗口会自己关闭。", flush=True)
    try:
        html = core.browser_fetch_html(url, headless=False,
                                       goto_timeout_ms=120000, wait_ms=480000)
    except Exception as e:
        result({"ok": False, "error": f"打开浏览器失败：{e}"})
        return
    ok = bool(core.extract_content_html(html))
    result({"ok": ok,
            "hint": "验证通过：之后 export 会自动用受控浏览器兜底" if ok
                    else "还没拿到正文：请在窗口里完成验证后重跑 verify，或直接重跑 export"})


def cmd_login_weread(argv):
    """同步轮询扫码结果，成功后把 Cookie 写入 config。"""
    import requests
    if not argv:
        result({"ok": False, "error": "缺少 uuid，先运行 qr weread 拿到 uuid"})
        return
    uuid = argv[0]
    sess = requests.Session()
    sess.trust_env = False
    poll_url = f"https://long.open.weixin.qq.com/connect/l/qrconnect?f=json&uuid={uuid}"
    start = time.time()
    last_state = ""
    while time.time() - start < 300:
        try:
            res = sess.get(poll_url, headers={"User-Agent": core.UA}, timeout=28).json()
            code = res.get("wx_errcode", res.get("errcode"))
            if code == 405:
                info = core._weread_exchange_token(sess, res.get("wx_code"))
                vid = info.get("vid")
                if not vid or not info.get("accessToken"):
                    result({"ok": False, "error": f"换取凭据失败：{info}"})
                    return
                skey = info.get("skey") or info.get("accessToken", "")
                refresh = info.get("refreshToken", "")
                cookie = f"wr_vid={vid}; wr_skey={skey}; wr_rt={refresh}"
                user = (info.get("user") or {}).get("name", vid)
                core.CONFIG["weread_cookie"] = cookie
                core.save_config()
                result({"ok": True, "user": user, "cookie": cookie,
                        "hint": "微信读书登录成功，凭证已保存"})
                return
            elif code == 404:
                state = "已扫码，请在手机上点确认"
            elif code in (402, 403):
                result({"ok": False, "error": "二维码已过期，请重新运行 qr weread"})
                return
            else:
                state = "等待扫码 ..."
            if state != last_state:
                print("[登录] " + state, flush=True)
                last_state = state
        except Exception:
            time.sleep(1)
    result({"ok": False, "error": "扫码超时（5 分钟），请重新运行 qr weread"})


def cmd_login_mp(argv):
    """公众号后台扫码登录：会弹出系统浏览器，扫码后提取凭证。"""
    print("[登录] 正在启动浏览器，请用微信扫码登录公众号后台 ...", flush=True)
    core.start_mp_login()
    deadline = time.time() + 210
    prev = ""
    while time.time() < deadline:
        st = core._get_login("mp")
        s = st.get("status")
        if s != prev:
            print(f"[登录] {s}: {st.get('message','')}", flush=True)
            prev = s
        if s == "success":
            core.CONFIG.update({
                "token": st.get("token", ""),
                "fingerprint": st.get("fingerprint", ""),
                "mp_cookie": st.get("cookie", ""),
            })
            core.CONFIG["keyword"] = st.get("nick_name") or core.CONFIG.get("keyword", "")
            core.save_config()
            result({"ok": True, "token": st.get("token", ""),
                    "nick_name": st.get("nick_name", ""),
                    "hint": "公众号后台登录成功，凭证已保存"})
            return
        if s in ("failed", "expired"):
            result({"ok": False, "error": st.get("message", "登录失败")})
            return
        time.sleep(1)
    result({"ok": False, "error": "扫码超时，请重试"})


# ------------------------------- 拉列表 -------------------------------

def _fmt_articles(articles):
    rows = []
    for i, a in enumerate(articles, 1):
        t = a.get("time") or a.get("create_time") or ""
        if isinstance(t, (int, float)) and t:
            try:
                t = time.strftime("%Y-%m-%d", time.localtime(int(t)))
            except Exception:
                t = str(t)
        rows.append({
            "no": i,
            "title": a.get("title", ""),
            "date": str(t)[:10],
            "comments": a.get("comment_num", a.get("comment_total", 0)) or 0,
            "uid": a.get("uid", a.get("review_id", a.get("url", ""))),
        })
    return rows


def _parse_int_list(text):
    out = []
    for part in str(text).replace("，", ",").split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return out


def cmd_list(argv):
    import argparse
    p = argparse.ArgumentParser(prog="list")
    p.add_argument("--mode", default="", choices=["", "1", "2"])
    p.add_argument("--keyword", default="")
    p.add_argument("--max", type=int, default=0)
    p.add_argument("--from", dest="date_from", default="")
    p.add_argument("--to", dest="date_to", default="")
    p.add_argument("--source", default="", choices=["", "publish", "orignal"])
    p.add_argument("--no-short-urls", action="store_true")
    ns = p.parse_args(argv)

    cfg = dict(core.CONFIG)
    mode = ns.mode or core.resolve_mode(cfg)
    if ns.keyword:
        cfg["keyword"] = ns.keyword
    if ns.max:
        cfg["max_articles"] = ns.max
    if ns.date_from:
        cfg["date_from"] = ns.date_from
    if ns.date_to:
        cfg["date_to"] = ns.date_to
    if ns.source:
        cfg["article_source"] = ns.source
    cfg["fetch_short_urls"] = (mode != "1") and not ns.no_short_urls
    cfg["mode"] = mode

    tid = new_task(cfg)
    core.fetch_articles_worker(tid)
    task = core.TASKS[tid]
    if task["status"] == "error":
        result({"ok": False, "error": task.get("error", "拉取失败"), "mode": mode})
        return
    res = task.get("result") or {}
    articles = res.get("articles") or []
    ARTICLES_CACHE.write_text(
        json.dumps({"mode": mode, "articles": articles, "cfg": cfg}, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    rows = _fmt_articles(articles)
    print("\n拉取完成，共 %d 篇：\n" % len(rows))
    for r in rows:
        print(f"  {r['no']:>3}. [{r['date']}] {r['title'][:50]} （评论 {r['comments']}）")
    print("")
    result({"ok": True, "mode": mode, "count": len(rows), "articles": rows,
            "hint": "用 export --select 1,3,5 选择要导出的编号"})


# ------------------------------- 导出 -------------------------------

def _build_export_cfg(base, argv, need_cache=True):
    import argparse
    p = argparse.ArgumentParser(prog="export/download")
    p.add_argument("--mode", default="")
    p.add_argument("--select", default="all")
    p.add_argument("--formats", default="markdown")
    p.add_argument("--layout", default="subdir", choices=["subdir", "flat"])
    p.add_argument("--images", action="store_true", default=True)
    p.add_argument("--no-images", action="store_true")
    p.add_argument("--comments", action="store_true")
    p.add_argument("--output", default="")
    p.add_argument("--urls", nargs="*", default=[])
    ns = p.parse_args(argv)
    cfg = dict(base)
    cfg["export_formats"] = [f.strip() for f in ns.formats.replace("，", ",").split(",") if f.strip()]
    cfg["layout"] = ns.layout
    cfg["download_images"] = (not ns.no_images) and ns.images
    cfg["fetch_comments"] = ns.comments
    if ns.output:
        cfg["output_dir"] = ns.output
    return cfg, ns


def cmd_export(argv):
    if not ARTICLES_CACHE.exists():
        result({"ok": False, "error": "没有文章列表缓存，先运行 list"})
        return
    cached = json.loads(ARTICLES_CACHE.read_text(encoding="utf-8"))
    cfg, ns = _build_export_cfg(cached.get("cfg", {}), argv)
    # 凭证始终取当前配置里的最新值（缓存里的可能是旧票，会导致 -2012 登录超时）
    for _k in ("weread_cookie", "mp_cookie", "token", "fingerprint"):
        if core.CONFIG.get(_k):
            cfg[_k] = core.CONFIG[_k]
    mode = ns.mode or cached.get("mode") or core.resolve_mode(cfg)
    cfg["mode"] = mode
    articles = cached.get("articles") or []
    if ns.select.strip().lower() not in ("all", "全部", ""):
        idxs = _parse_int_list(ns.select)
        articles = [articles[i - 1] for i in idxs if 1 <= i <= len(articles)]
    cfg["articles"] = articles
    print(f"[导出] 共 {len(articles)} 篇，格式 {cfg['export_formats']} ...", flush=True)
    tid = new_task(cfg)
    core.export_worker(tid)
    task = core.TASKS[tid]
    if task["status"] == "error":
        result({"ok": False, "error": task.get("error", "导出失败")})
        return
    r = task.get("result") or {}
    result({"ok": task["status"] == "done", "mode": mode,
            "exported": r.get("ok"), "total": r.get("total"),
            "formats": r.get("formats"), "dir": r.get("dir"),
            "comments": r.get("comments")})


def cmd_download(argv):
    cfg, ns = _build_export_cfg({}, argv)
    urls = [u.strip() for u in ns.urls if u.strip()]
    if not urls:
        result({"ok": False, "error": "缺少 --urls，例：download --urls https://mp.weixin.qq.com/s/xxx"})
        return
    cfg["article_urls"] = urls
    cfg["mode"] = "3"
    print(f"[下载] 共 {len(urls)} 个链接 ...", flush=True)
    tid = new_task(cfg)
    core.reader_export_worker(tid)
    task = core.TASKS[tid]
    if task["status"] == "error":
        result({"ok": False, "error": task.get("error", "下载失败")})
        return
    r = task.get("result") or {}
    result({"ok": task["status"] == "done", "exported": r.get("ok"),
            "total": r.get("total"), "formats": r.get("formats"),
            "dir": r.get("dir"), "comments": r.get("comments")})


# ------------------------------- 配置 -------------------------------

def cmd_config(argv):
    action = argv[0] if argv else "show"
    if action == "show":
        cfg = dict(core.CONFIG)
        masked = {}
        for k, v in cfg.items():
            if k in ("weread_cookie", "mp_cookie", "token", "fingerprint"):
                masked[k] = (str(v)[:8] + "…") if v else ""
            else:
                masked[k] = v
        result({"ok": True, "config": masked, "file": str(core.CONFIG_FILE)})
    elif action == "set":
        okc = 0
        for kv in argv[1:]:
            if "=" in kv:
                k, v = kv.split("=", 1)
                core.CONFIG[k.strip()] = v.strip()
                okc += 1
        core.save_config()
        result({"ok": True, "updated": okc})
    elif action == "clear":
        for k in ("weread_cookie", "mp_cookie", "token", "fingerprint"):
            core.CONFIG.pop(k, None)
        core.save_config()
        result({"ok": True, "hint": "凭证已清空"})
    else:
        result({"ok": False, "error": "用法：config show | set k=v | clear"})


# ------------------------------- 交互菜单 -------------------------------

def _ask(prompt, default=""):
    try:
        s = input(prompt).strip()
    except EOFError:
        s = ""
    return s or default


def cmd_menu(argv):
    while True:
        print("\n" + "=" * 44)
        print("  微信公众号文章归档  ·  命令行版")
        print("=" * 44)
        print("  1) 微信读书扫码登录（抓别人的号，仅正文）")
        print("  2) 公众号后台扫码登录（抓自己的号，含评论，需弹浏览器）")
        print("  3) 拉取文章列表")
        print("  4) 从列表勾选导出")
        print("  5) 粘贴链接直接下载（免登录）")
        print("  6) 查看/修改配置")
        print("  7) 浏览器验证（导出被“环境异常”拦住时用）")
        print("  0) 退出")
        choice = _ask("\n请选择 [0-7]: ")
        if choice == "0":
            print("再见。")
            break
        elif choice == "1":
            cmd_qr(["--show"])
            uuid = _ask("扫完并在手机确认后，把上面 uuid 贴回这里（可直接回车用检测到的值）: ")
            if uuid:
                cmd_login_weread([uuid])
        elif choice == "2":
            cmd_login_mp([])
        elif choice == "3":
            mode = _ask("模式（1=自己的号 / 2=别人的号，默认2）: ", "2")
            kw = _ask("公众号名称或链接（模式2需要；模式1可留空）: ")
            args = ["--mode", mode]
            if kw:
                args += ["--keyword", kw]
            cmd_list(args)
        elif choice == "4":
            sel = _ask("要导出哪些编号？（如 1,3,5 或 all，默认 all）: ", "all")
            fmts = _ask("格式（md,html,txt,pdf，可多选，默认 md）: ", "markdown")
            cmt = _ask("导出评论？（仅自己的号有效，y/n，默认 n）: ", "n")
            args = ["--select", sel, "--formats", fmts]
            if cmt.lower() == "y":
                args.append("--comments")
            cmd_export(args)
        elif choice == "5":
            urls_raw = _ask("粘贴文章链接（多个用空格分隔）: ")
            fmts = _ask("格式（默认 md）: ", "markdown")
            cmd_download(["--urls"] + urls_raw.split() + ["--formats", fmts])
        elif choice == "6":
            cmd_config(["show"])
            kv = _ask("要改配置吗？（如 keyword=名字，直接回车跳过）: ")
            if "=" in kv:
                cmd_config(["set", kv])
        elif choice == "7":
            print("\n导出报「环境异常」时用：会打开一个浏览器窗口，你在窗口里点「去验证」完成一次即可。")
            cmd_verify([])
        else:
            print("无效选择。")


# ------------------------------- 分发 -------------------------------

def main():
    argv = sys.argv[1:]
    if not argv or argv[0] == "menu":
        cmd_menu(argv[1:] if argv else [])
        return
    cmd = argv[0]
    rest = argv[1:]
    handlers = {
        "setup": cmd_setup,
        "doctor": cmd_doctor,
        "qr": cmd_qr,
        "verify": cmd_verify,
        "login": lambda a: (cmd_login_weread(a[1:]) if a and a[0] == "weread"
                            else cmd_login_mp(a[1:]) if a and a[0] == "mp"
                            else result({"ok": False, "error": "用法：login weread <uuid> | login mp"})),
        "list": cmd_list,
        "export": cmd_export,
        "download": cmd_download,
        "config": cmd_config,
    }
    fn = handlers.get(cmd)
    if not fn:
        print("未知命令：" + cmd)
        print("可用：menu | setup | doctor | qr | verify | login | list | export | download | config")
        sys.exit(1)
    fn(rest)


if __name__ == "__main__":
    main()
