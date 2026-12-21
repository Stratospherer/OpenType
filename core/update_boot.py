# coding: utf-8
"""
装更新（Windows）。客户端每次启动最先跑这里（core/client/__init__.py 一开头），只用标准库，不碰日志系统

- update/pending.json：后台点了「重启并更新」。等旧进程退出 → 验更新包 → 备份要换的文件 → 换上新的 →
  记 update/applied.json（state = trial，试用中）→ 再起一个新进程跑新版本，这个进程守着它最多 40 秒：
  新版本走到「托盘、胶囊、后台都起来了」那一步会调 mark_ok()（state = ok）；
  要是它半路退出了（新代码起不来），就把备份放回去、用旧版本重新启动（state = rolled_back）
- 守的进程没等到结果就走了、新版本后来才崩：下次双击启动时看到「试用中、已经启动过一次、又没在运行」，一样退回旧版本
- 只换 ALLOW 里的目录和文件；用户的数据（.env、settings.json、热词、历史、录音）和程序本体（exe、dll、模型）永远不碰
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

BASE = Path(os.environ.get('OPENTYPE_HOME') or Path(__file__).resolve().parents[1])
DIR = BASE / 'update'
WATCH = 40            # 换完以后守着新版本最多这么多秒

ALLOW_DIRS = ('core/', 'dashboard/', 'LLM/', 'assets/', 'docs/')
ALLOW_FILES = {'config_client.py', 'config_server.py', 'start_client.py', 'start_server.py', 'opentype_mac.py', 'OpenType-mac.spec',
               'README.md', 'README.en.md', 'LICENSE', 'hot-rule.txt.example'}
DENY = {'.env', 'settings.json', 'hot.txt', 'hot-rule.txt', 'hot-server.txt', 'hot-fix.txt', 'hot-clean.json',
        'dashboard/history.jsonl', 'dashboard/data.js', 'dashboard/apps.json', 'dashboard/server.json', 'dashboard/welcomed'}
DENY_DIRS = ('dashboard/icons/', 'logs/', 'update/', 'models/', 'internal/')
DENY_EXT = ('.exe', '.dll', '.pyd', '.so', '.dylib', '.gguf', '.onnx', '.bin')
MUTEX = os.environ.get('OPENTYPE_MUTEX') or 'Local\\CapsWriterVoiceInput'      # 和 core/client/instance.py 的单实例锁同名（测试时换个名字）


def safe_rel(p) -> str:
    """更新包里的一个路径能不能动：只认程序目录里的相对路径、在允许的目录里、不是用户数据也不是二进制；不能动就抛 ValueError"""
    p = str(p).replace('\\', '/')
    parts = p.split('/')
    if not p or p.startswith('/') or ':' in p or any(x in ('', '.', '..') for x in parts) or '__pycache__' in parts:
        raise ValueError(f'更新包里有不该有的路径：{p}')
    if p in DENY or p.startswith(DENY_DIRS) or p.lower().endswith(DENY_EXT):
        raise ValueError(f'更新包想改不能改的文件：{p}')
    if not (p in ALLOW_FILES or p.startswith(ALLOW_DIRS)):
        raise ValueError(f'更新包里有程序目录以外的文件：{p}')
    return p


def verify(zip_path, want=None) -> dict:
    """验更新包：zip 没坏、有 manifest.json、版本对得上（want 给了的话）、每个文件 sha256 对、路径都安全。返回 manifest"""
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(f'更新包坏了（{bad}）')
        man = json.loads(z.read('manifest.json').decode('utf-8'))
        if want and str(man.get('version')) != str(want):
            raise ValueError(f'更新包的版本是 {man.get("version")}，不是 {want}')
        files = man.get('files')
        if not isinstance(files, dict) or not files:
            raise ValueError('更新包里没有文件')
        for rel, sha in files.items():
            safe_rel(rel)
            if hashlib.sha256(z.read('files/' + rel)).hexdigest() != sha:
                raise ValueError(f'更新包里的文件对不上：{rel}')
        for rel in man.get('delete') or []:
            safe_rel(rel)
    return man


def run() -> None:
    """启动时调一次：有等着装的更新就装（装完重新启动，这个进程不会返回）；上次装的没起来就退回旧版本"""
    if sys.platform != 'win32' or os.environ.get('OPENTYPE_NO_UPDATE_BOOT'):
        return
    try:
        pend = _read(DIR / 'pending.json')
        if pend:
            _apply_pending(pend)
        ap = _read(DIR / 'applied.json')
        if ap and ap.get('state') == 'trial':
            if ap.get('booted') and not _instance_running():
                _rollback(ap, '新版本未能正常启动')
                _spawn()
                os._exit(0)
            ap['booted'] = True
            _write(DIR / 'applied.json', ap)
    except Exception as e:                     # 装更新这一步无论出什么事，都照常启动现在这个版本
        _log(f'出错，照常启动: {e!r}')


def mark_ok() -> None:
    """新版本起来了（托盘、胶囊、后台都在了）：试用成功"""
    try:
        ap = _read(DIR / 'applied.json')
        if ap and ap.get('state') == 'trial':
            ap.update(state='ok', ok_ts=time.time())
            _write(DIR / 'applied.json', ap)
            _log(f'{ap.get("from")} → {ap.get("version")} 更新好了')
    except Exception as e:
        _log(f'记录更新成功失败: {e!r}')


def _apply_pending(pend: dict) -> None:
    _wait_pid(pend.get('pid'), 20)
    (DIR / 'pending.json').unlink()             # 先删：换到一半崩了也不会每次启动都再装一遍
    z = Path(pend.get('zip') or '')
    ap = {'state': 'applying', 'version': pend.get('version'), 'from': pend.get('from'), 'ts': time.time(),
          'changed': [], 'added': [], 'deleted': []}
    try:
        man = verify(z, pend.get('version'))
        back = DIR / 'backup'
        if back.exists():
            shutil.rmtree(back)
        files = list(man['files'])
        gone = [r for r in man.get('delete') or [] if r not in man['files'] and (BASE / r).exists()]   # 又要换又要删的：以换为准
        for rel in files + gone:                 # 先把要换、要删的都备份好，再动手
            dst = BASE / rel
            if dst.is_file():
                (back / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, back / rel)
                (ap['changed'] if rel in man['files'] else ap['deleted']).append(rel)
            elif rel in man['files']:
                ap['added'].append(rel)
        _write(DIR / 'applied.json', ap)
        with zipfile.ZipFile(z) as zf:
            for rel in files:
                dst = BASE / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name(dst.name + '.new')
                tmp.write_bytes(zf.read('files/' + rel))
                os.replace(tmp, dst)
        for rel in gone:
            (BASE / rel).unlink()
        ap.update(state='trial', booted=False)
        _write(DIR / 'applied.json', ap)
        _log(f'换上了 {ap["version"]}（改 {len(ap["changed"])}、加 {len(ap["added"])}、删 {len(ap["deleted"])} 个文件）')
    except Exception as e:
        _log(f'装更新失败: {e!r}')
        if ap['changed'] or ap['added'] or ap['deleted']:
            _rollback(ap, f'安装更新时出错：{e}')
        else:
            ap.update(state='failed', error=str(e))
            _write(DIR / 'applied.json', ap)
        return                                   # 照常启动旧版本
    try:
        z.unlink()
    except OSError:
        pass
    child = _spawn()
    deadline = time.time() + WATCH
    while time.time() < deadline:
        time.sleep(0.5)
        if (_read(DIR / 'applied.json') or {}).get('state') == 'ok':
            break
        if child.poll() is not None:           # 新版本自己退出了，还没走到 mark_ok：起不来
            cur = _read(DIR / 'applied.json') or ap
            if cur.get('state') == 'trial':
                _rollback(cur, f'新版本启动后异常退出（退出码 {child.returncode}）')
                _spawn()
            break
    os._exit(0)


def _rollback(ap: dict, why: str) -> None:
    back = DIR / 'backup'
    for rel in ap.get('changed', []) + ap.get('deleted', []):
        src = back / rel
        if src.is_file():
            (BASE / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, BASE / rel)
    for rel in ap.get('added', []):
        try:
            (BASE / rel).unlink()
        except OSError:
            pass
    ap.update(state='rolled_back', error=why, back_ts=time.time())
    _write(DIR / 'applied.json', ap)
    _log(f'退回 {ap.get("from")}：{why}')


def _spawn():
    cmd = sys.argv if getattr(sys, 'frozen', False) else [sys.executable] + sys.argv
    env = {k: v for k, v in os.environ.items() if k not in ('OPENTYPE_UPDATE_PID',)}
    return subprocess.Popen(cmd, env=env)


def _wait_pid(pid, timeout: float) -> None:
    """等旧进程退出（它在点「重启并更新」后自己退出，一般一两秒）"""
    try:
        pid = int(pid or os.environ.get('OPENTYPE_UPDATE_PID') or 0)
    except ValueError:
        return
    if not pid or pid == os.getpid():
        return
    import ctypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
    if h:
        k32.WaitForSingleObject(ctypes.c_void_p(h), int(timeout * 1000))
        k32.CloseHandle(ctypes.c_void_p(h))


def _instance_running() -> bool:
    """有没有一个 OpenType 正开着（单实例锁在）：开着就说明新版本好好的，别退回"""
    import ctypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenMutexW.restype = ctypes.c_void_p
    h = k32.OpenMutexW(0x00100000, False, MUTEX)
    if h:
        k32.CloseHandle(ctypes.c_void_p(h))
        return True
    return False


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, p)


def _log(msg: str) -> None:
    try:
        (BASE / 'logs').mkdir(exist_ok=True)
        with open(BASE / 'logs' / 'update.log', 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')
    except OSError:
        pass
