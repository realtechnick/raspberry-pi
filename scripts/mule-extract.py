#!/usr/bin/env python3
"""mule-extract.py - read RENDERED page content from the musePi browser mule.

Talks to the running mule browser (~/launch-mule.sh) over its local DevTools
port (127.0.0.1:9222) using a dependency-free WebSocket client (stdlib only).
Opens its own tab, waits for the page to render, extracts, closes the tab.
Does NOT start or stop the browser - that discipline stays with the caller.

Usage:
  python3 ~/mule-extract.py <url>                 # rendered visible text
  python3 ~/mule-extract.py <url> --mode items    # product cards: name + price (JSON)
  python3 ~/mule-extract.py <url> --expr '<js>'   # custom JS, returns its value

Lives on the Pi as ~/mule-extract.py; this is the repo copy (keep in sync).
Built 2026-11-13 at the Shopping Research chat's request (Boss's direction).
"""
import argparse, base64, json, os, re, socket, struct, sys, time, urllib.request

CDP = 'http://127.0.0.1:9222'

def http_json(method, path):
    req = urllib.request.Request(CDP + path, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

class WS:
    """Minimal RFC 6455 client - enough for CDP on localhost."""
    def __init__(self, url):
        m = re.match(r'ws://([^:/]+):(\d+)(/.*)', url)
        host, port, path = m.group(1), int(m.group(2)), m.group(3)
        self.sock = socket.create_connection((host, port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            chunk = self.sock.recv(4096)
            if not chunk: raise RuntimeError('WS handshake closed early')
            buf += chunk
        status = buf.split(b'\r\n')[0]
        if b'101' not in status: raise RuntimeError('WS handshake failed: ' + status.decode(errors='ignore'))
        self.buf = buf.split(b'\r\n\r\n', 1)[1]
    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk: raise RuntimeError('WS connection closed')
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out
    def _send_frame(self, op, data):
        mask = os.urandom(4)
        header = bytearray([0x80 | op])
        ln = len(data)
        if ln < 126: header.append(0x80 | ln)
        elif ln < 65536: header.append(0x80 | 126); header += struct.pack('>H', ln)
        else: header.append(0x80 | 127); header += struct.pack('>Q', ln)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + mask + masked)
    def send_text(self, text):
        self._send_frame(0x1, text.encode())
    def recv_msg(self):
        payload = b''
        while True:
            h = self._read(2)
            fin, op = h[0] & 0x80, h[0] & 0x0F
            masked, ln = h[1] & 0x80, h[1] & 0x7F
            if ln == 126: ln = struct.unpack('>H', self._read(2))[0]
            elif ln == 127: ln = struct.unpack('>Q', self._read(8))[0]
            if masked: self._read(4)
            data = self._read(ln) if ln else b''
            if op == 0x9:  # ping -> pong, keep going
                self._send_frame(0xA, data); continue
            if op == 0x8: raise RuntimeError('WS close frame from browser')
            payload += data
            if fin: return payload.decode(errors='replace')

def evaluate(ws, expr, timeout=60):
    ws.sock.settimeout(timeout)
    ws.send_text(json.dumps({'id': 1, 'method': 'Runtime.evaluate',
                             'params': {'expression': expr, 'returnByValue': True}}))
    while True:
        msg = json.loads(ws.recv_msg())
        if msg.get('id') == 1:
            result = msg.get('result', {})
            res = result.get('result', {})
            if 'exceptionDetails' in result or res.get('subtype') == 'error':
                raise RuntimeError('JS exception: ' + json.dumps(result)[:400])
            return res.get('value')

TEXT_EXPR = "document.body ? document.body.innerText : ''"
STABLE_EXPR = "document.readyState + '|' + (document.body ? document.body.innerText.length : 0)"
ITEMS_EXPR = r"""(() => {
  const priceRe = /\$\s?[\d,]+\.\d{2}/;
  const linkSel = 'a[href*="/dp/"], a[href*="/ip/"], a[href*="/p/"], a[href*="/product/"]';
  const seen = new Map();
  for (const a of document.querySelectorAll(linkSel)) {
    let name = (a.getAttribute('aria-label') || a.textContent || '').replace(/\s+/g, ' ').trim();
    let card = a;
    for (let i = 0; i < 6 && card; i++) {
      if (priceRe.test(card.textContent || '')) break;
      card = card.parentElement;
    }
    if (!card) continue;
    const m = (card.textContent || '').replace(/\s+/g, ' ').match(priceRe);
    if (!m) continue;
    if (!name || name.length < 8) {
      const h = card.querySelector('h1, h2, h3, h4');
      if (h) name = h.textContent.replace(/\s+/g, ' ').trim();
    }
    if (!name || name.length < 8) continue;
    const key = name.split(' $')[0].slice(0, 80);
    name = name.split(' $')[0].trim();
    if (name.startsWith('View - ')) continue;
    const cardText = (card.textContent || '').replace(/\s+/g, ' ');
    const was = cardText.match(/Was\s?(\$[\d,]+\.\d{2})/);
    const rec = {name: name.slice(0, 140), price: m[0]};
    if (was) { rec.was_price = was[1]; rec.on_sale = true; }
    if (!seen.has(key)) seen.set(key, rec);
    if (seen.size >= 40) break;
  }
  return JSON.stringify([...seen.values()]);
})()"""


SEARCH_EXPR = r"""(() => {
  const term = __TERM__;
  const input = document.querySelector('input[type="search"], input[name="searchTerm"], input[id*="search" i], input[placeholder*="Search" i]');
  if (!input) return 'NO_INPUT';
  input.focus();
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  setter.call(input, term);
  input.dispatchEvent(new Event('input', {bubbles: true}));
  input.dispatchEvent(new Event('change', {bubbles: true}));
  const form = input.closest('form');
  const btn = form ? form.querySelector('button[type="submit"], button[aria-label*="Search" i]') : null;
  if (btn) btn.click();
  else if (form) form.requestSubmit();
  else input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true}));
  return 'SEARCHED';
})()"""

def wait_rendered(ws, max_wait):
    deadline = time.time() + max_wait
    last, stable = None, 0
    while time.time() < deadline:
        try: state = evaluate(ws, STABLE_EXPR, timeout=15)
        except Exception: state = None
        if state and state == last and state.startswith('complete|'):
            stable += 1
            if stable >= 2: return True
        else:
            stable = 0
        last = state
        time.sleep(1.5)
    return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('url')
    ap.add_argument('--mode', choices=['text', 'items'], default='text')
    ap.add_argument('--expr', default=None)
    ap.add_argument('--max-wait', type=int, default=30)
    ap.add_argument('--warm', default=None, help='visit this URL first (e.g. site homepage) before the target')
    ap.add_argument('--site-search', default=None, help='type this term into the landing page search box and submit, like a human')
    args = ap.parse_args()
    target = http_json('PUT', '/json/new?about:blank')
    tab_id = target['id']
    try:
        ws = WS(target['webSocketDebuggerUrl'])
        def nav(u):
            try: evaluate(ws, 'location.href = ' + json.dumps(u), timeout=15)
            except Exception: pass
            wait_rendered(ws, args.max_wait)
        if args.warm: nav(args.warm)
        if args.site_search:
            nav(args.url)
            evaluate(ws, SEARCH_EXPR.replace('__TERM__', json.dumps(args.site_search)))
            wait_rendered(ws, args.max_wait)
        else:
            nav(args.url)
        try: print('FINAL URL:', evaluate(ws, 'location.href', timeout=10), file=sys.stderr)
        except Exception: pass
        expr = args.expr or (ITEMS_EXPR if args.mode == 'items' else TEXT_EXPR)
        value = evaluate(ws, expr)
        if args.mode == 'items' and not args.expr:
            items = json.loads(value) if value else []
            print(json.dumps(items, indent=2))
        else:
            print(value if value is not None else '')
    finally:
        try: http_json('GET', '/json/close/' + tab_id)
        except Exception: pass

if __name__ == '__main__':
    main()
