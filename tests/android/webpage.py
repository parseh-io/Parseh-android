# SPDX-License-Identifier: GPL-3.0-or-later
"""What the page of the app in front really holds, asked of the page itself.

Android's accessibility tree sometimes gives a drawn page only in part (27 and 28 December 2026: five of the upgrade
cell's stops on build 12, two of them with a screenshot of the whole page). An emulator image is a userdebug build, and there the WebView
opens its DevTools socket for any app, the production build too: nothing in the APK is changed for it. On a device
without that socket `nodes()` returns None and the caller reads Android's tree.
"""
import http.client
import json
import subprocess
from urllib.error import URLError
from urllib.request import urlopen

APP = "io.parseh.app"

# Every visible thing with a label, in the page's order: controls, elements with text of their own, and small blocks
# read whole ("1 book" may be two elements). Boxes are CSS pixels, cut to the window as Android's are.
READ = r"""(() => {
  const w = innerWidth, h = innerHeight, out = [], flat = s => (s || '').replace(/\s+/g, ' ').trim();
  const lines = s => (s || '').split('\n').map(flat).filter(Boolean).join('\n');
  for (const e of document.body ? document.body.querySelectorAll('*') : []) {
    if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|OPTION)$/.test(e.tagName) || !e.getClientRects().length) continue;
    const st = getComputedStyle(e);
    if (st.visibility !== 'visible' || e.closest('[hidden],[inert]')) continue;
    const typed = e.tagName !== 'INPUT' || !/^(checkbox|radio|button|submit|reset|file|range|color|image)$/.test(e.type);
    const field = /^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName) && typed || e.isContentEditable;
    const control = field || /^(A|BUTTON|SUMMARY|LABEL|INPUT)$/.test(e.tagName) || /^(button|link|radio|tab|menuitem|option)$/.test(e.getAttribute('role') || '');
    const own = flat([...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join(' '));
    const whole = lines(e.innerText);
    let text = field || /^(button|submit|reset)$/.test(e.type || '') && e.tagName === 'INPUT' ? (e.value ?? e.innerText) : control ? whole : own || (whole.length < 200 ? whole : '');
    const desc = flat(e.getAttribute('aria-label') || (field ? e.placeholder || '' : e.getAttribute('title') || ''));
    if (!text && !desc && !field) continue;
    const r = e.getBoundingClientRect(), x = v => Math.max(0, Math.min(w, v)), y = v => Math.max(0, Math.min(h, v));
    const box = [x(r.left), y(r.top), x(r.right), y(r.bottom)];
    const hit = document.elementFromPoint((box[0] + box[2]) / 2, (box[1] + box[3]) / 2);
    out.push({text, desc, id: e.id || '', cls: field ? 'EditText' : control ? 'Button' : 'TextView', control,
              own: !!own || control, enabled: !e.disabled, box, covered: !(hit && (e.contains(hit) || hit.contains(e)))});
  }
  return {path: location.pathname, title: document.title, ready: document.readyState, hidden: document.hidden,
          width: w, height: h, scale: devicePixelRatio, nodes: out};
})()"""


class WebPage:
    def __init__(self, serial):
        self.serial = serial

    def adb(self, *args):
        return subprocess.run(["adb", "-s", self.serial, *args], capture_output=True, text=True, timeout=60).stdout.strip()

    def in_front(self):
        focus = [row for row in self.adb("shell", "dumpsys", "window", "displays").splitlines() if "mCurrentFocus=" in row]
        return any(APP + "/" in row and "MainActivity" in row for row in focus)

    def js(self, expression):
        """The value of `expression` in the app's page; None when the page cannot be asked now."""
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect
        pid = self.adb("shell", "pidof", APP)
        if not pid.isdigit():
            return None
        port = self.adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}")
        if not port.isdigit():
            return None
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as answer:
                tabs = json.load(answer)
            tab = next((t for t in tabs if t.get("url", "").startswith("http://127.0.0.1:")), None)
            if not tab:
                return None
            with connect(tab["webSocketDebuggerUrl"], open_timeout=10, ping_interval=None, close_timeout=3,
                         max_size=16 << 20) as sock:
                sock.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
                    "expression": expression, "returnByValue": True, "awaitPromise": True}}))
                while (got := json.loads(sock.recv(timeout=20))).get("id") != 1:
                    pass
            return got.get("result", {}).get("result", {}).get("value")
        except (URLError, OSError, ValueError, http.client.HTTPException, WebSocketException, TimeoutError):
            return None
        finally:
            self.adb("forward", "--remove", "tcp:" + port)

    def read(self):
        """The page in front as READ gives it; None when another window is in front or the page cannot be asked."""
        if not self.in_front():
            return None
        page = self.js(READ)
        return page if page and page["ready"] == "complete" and not page["hidden"] else None
