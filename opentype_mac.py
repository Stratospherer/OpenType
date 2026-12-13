# coding: utf-8
"""
OpenType.app 的入口（Mac）

- 双击打开：语音输入（客户端）。识别引擎由它在后台用同一个程序带 --server 拉起
- 数据（设置、热词、听写历史、日志、.env）放在 ~/Library/Application Support/OpenType（环境变量 OPENTYPE_HOME），
  .app 本身只读；第一次打开、或者 OpenType 升级后，把 .app 里带的后台网页、LLM 角色、默认热词同步过去
- 模型很大，不复制：数据目录里的 models 是指向 .app 里 models 的链接（自己放了 models 文件夹的话就用自己的）

开发时不用它：直接 python start_client.py / start_server.py。
"""

import os
import sys
from multiprocessing import freeze_support

APP_VERSION = "2.6-mac2"  # 后台网页、LLM 改了就加一：数据目录里那份才会重新同步
HOME = os.path.join(
    os.path.expanduser("~"), "Library", "Application Support", "OpenType"
)
# 每次版本变化都覆盖的（程序的一部分）；只在没有时才放进去的（用户会改的）
SYNC_ALWAYS = (
    "dashboard/index.html",
    "dashboard/welcome.html",
    "dashboard/assets",
    "assets",
    "LLM",
)
SYNC_ONCE = ("hot.txt", "hot-rule.txt", "hot-server.txt")


def _bundle_dir() -> str:
    """打包进 .app 的只读资源在哪（Contents/Resources）；源码运行时就是源码目录"""
    if getattr(sys, "frozen", False):
        res = os.path.normpath(
            os.path.join(os.path.dirname(sys.executable), "..", "Resources")
        )
        if os.path.isdir(res):
            return res
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _copy(src, dst):
    import shutil

    if os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def _prepare_home():
    src = _bundle_dir()
    os.makedirs(os.path.join(HOME, "logs"), exist_ok=True)
    stamp = os.path.join(HOME, ".version")
    try:
        old = open(stamp, encoding="utf-8").read().strip()
    except OSError:
        old = ""
    if old != APP_VERSION:
        for rel in SYNC_ALWAYS:
            if os.path.exists(os.path.join(src, rel)):
                _copy(os.path.join(src, rel), os.path.join(HOME, rel))
        with open(stamp, "w", encoding="utf-8") as f:
            f.write(APP_VERSION)
    for rel in SYNC_ONCE:
        if not os.path.exists(os.path.join(HOME, rel)) and os.path.exists(
            os.path.join(src, rel)
        ):
            _copy(os.path.join(src, rel), os.path.join(HOME, rel))
    models = os.path.join(HOME, "models")
    bundled = os.path.join(src, "models")
    if os.path.islink(models) and not os.path.exists(models):
        os.unlink(models)  # .app 挪了地方：链接断了，重新链
    if not os.path.exists(models) and os.path.isdir(bundled):
        os.symlink(bundled, models)
    env = os.path.join(HOME, ".env")
    if not os.path.exists(env):  # 给用户留个模板：填上 DeepSeek 的 Key 就能整理
        with open(env, "w", encoding="utf-8") as f:
            f.write(
                "# DeepSeek 的 API Key（不填就直接上屏识别原文）。最方便是在新手引导最后一步或后台「设置」里粘贴（DeepSeek、豆包、元宝都行），连通了马上生效\n"
                "# 也可以把下一行开头的 # 去掉，sk-... 换成你的 Key，保存后重开 OpenType\n# DEEPSEEK_API_KEY=sk-...\n"
            )
        os.chmod(env, 0o600)


def main():
    freeze_support()  # 识别引擎的子进程（multiprocessing）从这里进来就走了
    os.environ.setdefault("OPENTYPE_HOME", HOME)
    os.environ.setdefault("LANG", "zh_CN.UTF-8")  # 从访达打开时没有 LANG
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    tty = sys.stdout is not None and getattr(sys.stdout, "isatty", lambda: False)()
    if getattr(sys, "frozen", False) and not tty:
        # 从访达打开没有控制台：程序打印的字写进 logs/console*.log（详细日志在 logs/client_latest.log）
        if True:
            os.makedirs(os.path.join(os.environ["OPENTYPE_HOME"], "logs"), exist_ok=True)
            name = "console_server.log" if "--server" in sys.argv else "console_client.log"
            out = open(os.path.join(os.environ["OPENTYPE_HOME"], "logs", name), "w", encoding="utf-8", buffering=1)
            sys.stdout = sys.stderr = out
    if "--server" in sys.argv:
        sys.argv.remove("--server")
        os.chdir(os.environ["OPENTYPE_HOME"])
        from core.server.app import CapsWriterServer

        CapsWriterServer().start()
        return
    _prepare_home()
    os.chdir(os.environ["OPENTYPE_HOME"])
    sys.path.insert(0, os.environ["OPENTYPE_HOME"])  # LLM/default.py（大模型、整理风格）从数据目录读，能改
    from core.client import CapsWriterClient

    CapsWriterClient().start()


if __name__ == "__main__":
    main()
