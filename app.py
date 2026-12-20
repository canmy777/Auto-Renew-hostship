#!/usr/bin/env python3
# HostShip 续期管理面板: 配置 / 定时 / 手动运行 / 日志, 纯标准库
import hashlib, hmac, html, json, os, secrets, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DATA = os.environ.get('DATA_DIR', '/data')
CFG_PATH = os.path.join(DATA, 'config.json')
LOG_PATH = os.path.join(DATA, 'runs.log')
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hostship_renew.py')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin123')
PORT = int(os.environ.get('PORT', '8080'))
SESSIONS = set()
RUN_LOCK = threading.Lock()
STATE = {'running': False, 'last_run': None, 'last_result': None}

DEFAULTS = {
    'HS_API_KEY': '', 'HS_SERVER_ID': '', 'HS_PANEL_URL': 'https://panel.host-ship.com',
    'RENEW_THRESHOLD': '4', 'TG_BOT_TOKEN': '', 'TG_CHAT_ID': '',
    'SCHEDULE': '07:47,19:47', 'HTTPS_PROXY': '',
}
FIELDS = [
    ('HS_API_KEY', '面板 API Key (ptlc_ 开头)', 'password'),
    ('HS_SERVER_ID', '服务器 ID', 'text'),
    ('HS_PANEL_URL', '面板地址', 'text'),
    ('RENEW_THRESHOLD', '续期阈值 (剩余天数 ≤ 此值时续期)', 'number'),
    ('TG_BOT_TOKEN', 'Telegram Bot Token (可选)', 'password'),
    ('TG_CHAT_ID', 'Telegram Chat ID (可选)', 'text'),
    ('SCHEDULE', '每天运行时间 (逗号分隔, 如 07:47,19:47)', 'text'),
    ('HTTPS_PROXY', 'HTTPS 代理 (可选, 如 http://127.0.0.1:7890)', 'text'),
]

def load_cfg():
    cfg = dict(DEFAULTS)
    try:
        with open(CFG_PATH) as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg

def save_cfg(cfg):
    os.makedirs(DATA, exist_ok=True)
    tmp = CFG_PATH + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG_PATH)

def append_log(text):
    os.makedirs(DATA, exist_ok=True)
    with open(LOG_PATH, 'a') as f:
        f.write(text)
    # 日志截断到最后 200KB
    try:
        if os.path.getsize(LOG_PATH) > 200_000:
            with open(LOG_PATH, 'rb') as f:
                f.seek(-150_000, 2)
                tail = f.read()
            with open(LOG_PATH, 'wb') as f:
                f.write(tail)
    except Exception:
        pass

def run_renew(trigger):
    if not RUN_LOCK.acquire(blocking=False):
        return False
    STATE['running'] = True
    try:
        cfg = load_cfg()
        env = dict(os.environ)
        for k in DEFAULTS:
            if cfg.get(k):
                env[k] = str(cfg[k])
        if cfg.get('HTTPS_PROXY'):
            env['https_proxy'] = cfg['HTTPS_PROXY']
            env['HTTPS_PROXY'] = cfg['HTTPS_PROXY']
        stamp = time.strftime('%Y-%m-%d %H:%M:%S')
        append_log(f'\n===== {stamp} 运行 ({trigger}) =====\n')
        p = subprocess.run([sys.executable, SCRIPT], env=env,
                           capture_output=True, text=True, timeout=300)
        out = (p.stdout or '') + (p.stderr or '')
        append_log(out)
        STATE['last_run'] = stamp
        STATE['last_result'] = '成功' if p.returncode == 0 else f'退出码 {p.returncode}'
        append_log(f'----- 结束: {STATE["last_result"]} -----\n')
        return True
    except Exception as e:
        STATE['last_result'] = f'异常: {e!r}'
        append_log(f'运行异常: {e!r}\n')
        return False
    finally:
        STATE['running'] = False
        RUN_LOCK.release()

def scheduler():
    last_fired = ''
    while True:
        now = time.strftime('%H:%M')
        today = time.strftime('%Y-%m-%d')
        times = [t.strip() for t in load_cfg().get('SCHEDULE', '').split(',') if t.strip()]
        key = f'{today} {now}'
        if now in times and last_fired != key:
            last_fired = key
            threading.Thread(target=run_renew, args=('定时',), daemon=True).start()
        time.sleep(20)

PAGE = """<!doctype html><html lang=zh><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>HostShip 续期管理</title><style>
body{font-family:system-ui,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;background:#0b1220;color:#e5e7eb}
.card{background:#111827;border:1px solid #1f2937;border-radius:12px;padding:20px;margin-bottom:16px}
h1{font-size:20px}label{display:block;margin:12px 0 4px;color:#9ca3af;font-size:14px}
input{width:100%;box-sizing:border-box;padding:10px;border-radius:8px;border:1px solid #374151;background:#0b1220;color:#e5e7eb}
button{padding:10px 18px;border:0;border-radius:8px;background:#2563eb;color:#fff;cursor:pointer;margin-top:16px}
button.alt{background:#374151}pre{white-space:pre-wrap;word-break:break-all;font-size:13px;color:#d1d5db;max-height:400px;overflow:auto}
.ok{color:#34d399}.warn{color:#fbbf24}</style></head><body>{body}</body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def authed(self):
        cookie = self.headers.get('Cookie', '')
        return any(f'session={s}' in cookie for s in SESSIONS)

    def send_html(self, body, code=200, headers=None):
        data = PAGE.replace('{body}', body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, path):
        self.send_response(302)
        self.send_header('Location', path)
        self.end_headers()

    def form(self):
        n = int(self.headers.get('Content-Length', 0))
        return {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/login':
            return self.send_html("""<div class=card><h1>HostShip 续期管理</h1>
            <form method=post action=/login><label>管理密码</label>
            <input type=password name=password autofocus>
            <button>登录</button></form></div>""")
        if not self.authed():
            return self.redirect('/login')
        if path == '/':
            cfg = load_cfg()
            rows = ''
            for key, label, typ in FIELDS:
                val = cfg.get(key, '')
                shown = '' if typ == 'password' and val else html.escape(str(val))
                ph = '已设置, 留空不修改' if typ == 'password' and val else ''
                rows += f'<label>{label}</label><input type={typ} name={key} value="{shown}" placeholder="{ph}">'
            status = '运行中…' if STATE['running'] else '空闲'
            last = STATE['last_run'] or '尚未运行'
            result = STATE['last_result'] or '-'
            try:
                with open(LOG_PATH) as f:
                    log = html.escape(f.read()[-8000:])
            except Exception:
                log = '(暂无日志)'
            return self.send_html(f"""<div class=card><h1>HostShip 续期管理</h1>
            <p>状态: <span class=ok>{status}</span> · 上次运行: {last} · 结果: {result}</p>
            <form method=post action=/run style="display:inline"><button>立即运行一次</button></form>
            <form method=post action=/logout style="display:inline"><button class=alt>退出登录</button></form></div>
            <div class=card><h1>配置</h1><form method=post action=/save>{rows}
            <button>保存配置</button></form></div>
            <div class=card><h1>运行日志</h1><pre>{log}</pre></div>""")
        self.send_html('<div class=card>404</div>', 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == '/login':
            pw = self.form().get('password', '')
            if hmac.compare_digest(pw, ADMIN_PASSWORD):
                token = secrets.token_hex(16)
                SESSIONS.add(token)
                return self.send_html('<div class=card>登录成功, <a href=/>进入管理页</a></div>',
                                      headers={'Set-Cookie': f'session={token}; Path=/; HttpOnly'})
            return self.send_html('<div class=card><p class=warn>密码错误</p><a href=/login>重试</a></div>', 403)
        if not self.authed():
            return self.redirect('/login')
        if path == '/logout':
            cookie = self.headers.get('Cookie', '')
            for s in list(SESSIONS):
                if f'session={s}' in cookie:
                    SESSIONS.discard(s)
            return self.redirect('/login')
        if path == '/save':
            data = self.form()
            cfg = load_cfg()
            for key, _, typ in FIELDS:
                val = data.get(key, '').strip()
                if typ == 'password' and not val:
                    continue
                cfg[key] = val
            save_cfg(cfg)
            return self.redirect('/')
        if path == '/run':
            threading.Thread(target=run_renew, args=('手动',), daemon=True).start()
            time.sleep(0.5)
            return self.redirect('/')
        self.send_html('<div class=card>404</div>', 404)

if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    threading.Thread(target=scheduler, daemon=True).start()
    print(f'HostShip 管理面板启动: http://0.0.0.0:{PORT}', flush=True)
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
