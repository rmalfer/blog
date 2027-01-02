"""
Driver nativo do Google Chrome via Chrome DevTools Protocol (CDP).

Características:
- Zero dependências pesadas (sem Playwright, sem Selenium, sem drivers externos).
- Usa o Google Chrome real instalado no Windows com perfil persistente local
  (cookies/sessão ficam salvos em data/social/chrome_x_profile).
- Não injeta flags de WebDriver (`navigator.webdriver` permanece falso).
- Inclui ações com cadência humana (movimento suave do mouse, cliques com offset
  natural, digitação com jitter variável e rolagem incremental).
- Cliente WebSocket usa `websocket-client` quando disponível e possui fallback
  100% stdlib Python (RFC 6455) para funcionar de forma totalmente nativa.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import random
import shutil
import socket
import struct
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

DEFAULT_DEBUG_PORT = 9222


class CDPError(RuntimeError):
    """Erro retornado pelo Chrome DevTools Protocol."""


class _StdlibWebSocket:
    """Cliente WebSocket RFC 6455 minimalista usando apenas stdlib Python (localhost CDP)."""

    def __init__(self, ws_url: str, timeout: float = 30.0):
        parsed = urlparse(ws_url)
        host = parsed.hostname or '127.0.0.1'
        port = parsed.port or 80
        path = parsed.path or '/'
        if parsed.query:
            path += '?' + parsed.query

        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)

        key = base64.b64encode(os.urandom(16)).decode('ascii')
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(handshake.encode('ascii'))

        header_buf = b''
        while b'\r\n\r\n' not in header_buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Conexão fechada durante handshake WebSocket CDP.")
            header_buf += chunk

        header_part, extra = header_buf.split(b'\r\n\r\n', 1)
        status_line = header_part.split(b'\r\n', 1)[0].decode('latin1', errors='replace')
        if '101' not in status_line:
            raise ConnectionError(f"Handshake WebSocket CDP falhou: {status_line}")

        expected_accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode('ascii')).digest()
        ).decode('ascii')
        if expected_accept.encode('ascii') not in header_part:
            logger.debug("Aviso: Sec-WebSocket-Accept não validado estritamente.")

        self._buf = bytearray(extra)

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("Conexão WebSocket CDP encerrada inesperadamente.")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def send(self, text: str) -> None:
        payload = text.encode('utf-8')
        mask = os.urandom(4)
        length = len(payload)

        header = bytearray([0x81])  # FIN + text frame
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack('!H', length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack('!Q', length))
        header.extend(mask)

        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _send_pong(self, payload: bytes) -> None:
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x8A, 0x80 | length]) + bytearray(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv(self) -> str:
        fragments: List[bytes] = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack('!H', self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack('!Q', self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b''
            payload = self._recv_exact(length) if length else b''
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))

            if opcode == 0x8:  # Close
                raise ConnectionError("WebSocket CDP fechado pelo Chrome.")
            if opcode == 0x9:  # Ping
                self._send_pong(payload)
                continue
            if opcode == 0xA:  # Pong
                continue

            fragments.append(payload)
            if fin:
                return b''.join(fragments).decode('utf-8', errors='replace')

    def settimeout(self, timeout: float) -> None:
        self.sock.settimeout(timeout)

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def find_chrome_executable() -> Path:
    """Localiza o executável nativo do Google Chrome no Windows (ou Linux/macOS)."""
    env_override = os.environ.get('CHROME_PATH', '').strip()
    if env_override and Path(env_override).exists():
        return Path(env_override)

    candidates: List[Path] = []
    if os.name == 'nt':
        local_app = os.environ.get('LOCALAPPDATA', '')
        prog_files = os.environ.get('PROGRAMFILES', r'C:\Program Files')
        prog_x86 = os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)')
        candidates.extend([
            Path(prog_files) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe',
            Path(prog_x86) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe',
            Path(local_app) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe',
        ])
    else:
        candidates.extend([
            Path('/usr/bin/google-chrome'),
            Path('/usr/bin/google-chrome-stable'),
            Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
        ])

    for name in ('chrome', 'chrome.exe', 'google-chrome', 'google-chrome-stable'):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    for cand in candidates:
        if cand and cand.exists():
            return cand

    raise FileNotFoundError(
        "Google Chrome não encontrado. Instale o Chrome ou defina a variável de ambiente CHROME_PATH."
    )


def _http_json(url: str, timeout: float = 4.0) -> Any:
    req = Request(url, headers={'User-Agent': 'UmFuturoProximo-CDP/1.0'})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def is_debug_port_alive(port: int = DEFAULT_DEBUG_PORT) -> bool:
    try:
        data = _http_json(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        return isinstance(data, dict) and bool(data.get('Browser'))
    except Exception:
        return False


class NativeChromeCDP:
    """Controlador nativo de uma aba do Google Chrome real via CDP."""

    def __init__(
        self,
        profile_dir: Path,
        port: int = DEFAULT_DEBUG_PORT,
        chrome_path: Optional[Path] = None,
    ):
        self.profile_dir = Path(profile_dir).resolve()
        self.port = int(port)
        self.chrome_path = Path(chrome_path) if chrome_path else find_chrome_executable()
        self.process: Optional[subprocess.Popen] = None
        self._ws: Any = None
        self._msg_id = 0
        self._mouse_x = 320.0
        self._mouse_y = 260.0
        self._attached_existing = False

    def launch_or_attach(self, start_url: str = 'https://x.com/home', wait_seconds: float = 20.0) -> None:
        """Conecta a um Chrome já aberto na porta CDP ou inicia o Chrome nativo com perfil persistente."""
        if is_debug_port_alive(self.port):
            logger.info("🔗 Conectando ao Google Chrome já aberto na porta CDP %d...", self.port)
            self._attached_existing = True
        else:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                str(self.chrome_path),
                f"--remote-debugging-port={self.port}",
                "--remote-allow-origins=*",
                f"--user-data-dir={self.profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "--start-maximized",
                start_url,
            ]
            logger.info("🌐 Abrindo Google Chrome nativo (perfil persistente: %s)...", self.profile_dir)
            creation_flags = 0
            if os.name == 'nt':
                creation_flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )

            deadline = time.time() + wait_seconds
            while time.time() < deadline:
                if is_debug_port_alive(self.port):
                    break
                time.sleep(0.4)
            else:
                raise TimeoutError(
                    f"O Google Chrome não respondeu na porta CDP {self.port} em {wait_seconds:.0f}s. "
                    "Feche eventuais janelas travadas usando o mesmo perfil ou tente outra porta (--port)."
                )

        self._attach_best_page_target(preferred_domain='x.com')
        self.send('Page.enable')
        self.send('Runtime.enable')
        self.send('DOM.enable')
        self.send('Page.bringToFront')

    def _attach_best_page_target(self, preferred_domain: str = 'x.com') -> None:
        targets = _http_json(f"http://127.0.0.1:{self.port}/json/list", timeout=5.0)
        pages = [
            t for t in targets
            if t.get('type') == 'page'
            and t.get('webSocketDebuggerUrl')
            and not str(t.get('url', '')).startswith('devtools://')
        ]
        if not pages:
            # Cria nova aba via endpoint CDP
            new_tab = _http_json(f"http://127.0.0.1:{self.port}/json/new?https://x.com/home", timeout=5.0)
            pages = [new_tab]

        chosen = None
        for p in pages:
            if preferred_domain in str(p.get('url', '')).lower():
                chosen = p
                break
        if chosen is None:
            chosen = pages[0]

        ws_url = chosen['webSocketDebuggerUrl']
        logger.debug("WebSocket CDP conectado à aba: %s", chosen.get('url'))

        try:
            import websocket  # type: ignore
            self._ws = websocket.create_connection(ws_url, timeout=30, suppress_origin=True)
        except Exception as err:
            logger.debug("Fallback para WebSocket stdlib (%s)", err)
            self._ws = _StdlibWebSocket(ws_url, timeout=30.0)

    def close_connection(self, close_browser: bool = False) -> None:
        """Encerra a conexão CDP. Por padrão mantém o Chrome aberto para o usuário."""
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
            self._ws = None
        if close_browser and self.process is not None and not self._attached_existing:
            try:
                self.process.terminate()
            except Exception:
                pass

    def ensure_connected(self) -> None:
        """Verifica se o WebSocket CDP está vivo; se caiu (ex.: WinError 10053 / ociosidade), reconecta."""
        if self._ws is not None:
            try:
                self._raw_send('Runtime.evaluate', {'expression': '1', 'returnByValue': True}, timeout=5.0)
                return
            except Exception as err:
                logger.info("🔄 Conexão CDP caiu (%s). Reconectando ao Chrome...", err)
                try:
                    self._ws.close()
                except Exception:
                    pass
                self._ws = None
        self.launch_or_attach(start_url='https://x.com/home')

    def _raw_send(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 30.0) -> Dict[str, Any]:
        if self._ws is None:
            raise CDPError("Conexão CDP não inicializada.")
        self._msg_id += 1
        req_id = self._msg_id
        payload = {'id': req_id, 'method': method}
        if params:
            payload['params'] = params

        self._ws.settimeout(timeout)
        self._ws.send(json.dumps(payload))

        deadline = time.time() + timeout
        while time.time() < deadline:
            raw = self._ws.recv()
            msg = json.loads(raw)
            if msg.get('id') == req_id:
                if 'error' in msg:
                    err = msg['error']
                    raise CDPError(f"{method} falhou: {err.get('message', err)}")
                return msg.get('result') or {}
            # Eventos assíncronos são ignorados enquanto aguardamos a resposta do comando.
        raise TimeoutError(f"Timeout aguardando resposta CDP para {method}")

    def send(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 30.0) -> Dict[str, Any]:
        try:
            return self._raw_send(method, params=params, timeout=timeout)
        except (OSError, ConnectionError, Exception) as err:
            # Não faz retry em erros lógicos do próprio protocolo CDP
            if isinstance(err, CDPError):
                raise
            err_name = type(err).__name__.lower()
            err_msg = str(err).lower()
            is_conn_drop = (
                isinstance(err, (OSError, ConnectionError))
                or 'websocket' in err_name
                or '10053' in err_msg
                or '10054' in err_msg
                or 'closed' in err_msg
                or 'broken pipe' in err_msg
            )
            if not is_conn_drop:
                raise
            logger.warning("🔄 Conexão CDP interrompida em %s (%s). Reconectando automaticamente...", method, err)
            try:
                if self._ws is not None:
                    self._ws.close()
            except Exception:
                pass
            self._ws = None
            self.launch_or_attach(start_url='https://x.com/home')
            return self._raw_send(method, params=params, timeout=timeout)

    def eval_js(self, expression: str, await_promise: bool = True, timeout: float = 30.0) -> Any:
        res = self.send(
            'Runtime.evaluate',
            {
                'expression': expression,
                'returnByValue': True,
                'awaitPromise': await_promise,
                'userGesture': True,
            },
            timeout=timeout,
        )
        if 'exceptionDetails' in res:
            details = res['exceptionDetails']
            text = (details.get('exception') or {}).get('description') or details.get('text') or str(details)
            raise CDPError(f"Erro JS no Chrome: {text}")
        remote = res.get('result') or {}
        return remote.get('value')

    def current_url(self) -> str:
        return str(self.eval_js('window.location.href', await_promise=False) or '')

    def navigate(self, url: str, wait_ready: float = 15.0) -> None:
        logger.debug("Navegando para: %s", url)
        self.send('Page.navigate', {'url': url})
        time.sleep(random.uniform(1.0, 1.8))
        deadline = time.time() + wait_ready
        while time.time() < deadline:
            try:
                state = self.eval_js('document.readyState', await_promise=False)
                if state in ('interactive', 'complete'):
                    break
            except Exception:
                pass
            time.sleep(0.35)
        time.sleep(random.uniform(0.9, 1.7))

    def wait_for_selector(self, selector: str, timeout: float = 20.0, poll: float = 0.4) -> bool:
        sel_json = json.dumps(selector)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                found = self.eval_js(
                    f"""(() => {{
                        const el = document.querySelector({sel_json});
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0;
                    }})()""",
                    await_promise=False,
                )
                if found:
                    return True
            except Exception:
                pass
            time.sleep(poll)
        return False

    def get_element_box(self, selector: str) -> Optional[Dict[str, float]]:
        sel_json = json.dumps(selector)
        return self.eval_js(
            f"""(() => {{
                const el = document.querySelector({sel_json});
                if (!el) return null;
                el.scrollIntoView({{ behavior: 'smooth', block: 'center', inline: 'center' }});
                const r = el.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) return null;
                return {{ x: r.left, y: r.top, width: r.width, height: r.height }};
            }})()""",
            await_promise=False,
        )

    def human_move_mouse(self, target_x: float, target_y: float) -> None:
        start_x, start_y = self._mouse_x, self._mouse_y
        dist = math.hypot(target_x - start_x, target_y - start_y)
        steps = max(6, min(20, int(dist / 45) + random.randint(4, 8)))

        # Pequena curvatura de Bézier para evitar linha reta mecânica
        ctrl_x = (start_x + target_x) / 2.0 + random.uniform(-35, 35)
        ctrl_y = (start_y + target_y) / 2.0 + random.uniform(-25, 25)

        for i in range(1, steps + 1):
            t = i / steps
            # ease-out suave
            eased = 1 - (1 - t) ** 2
            x = (1 - eased) ** 2 * start_x + 2 * (1 - eased) * eased * ctrl_x + eased ** 2 * target_x
            y = (1 - eased) ** 2 * start_y + 2 * (1 - eased) * eased * ctrl_y + eased ** 2 * target_y
            x += random.uniform(-1.2, 1.2)
            y += random.uniform(-1.2, 1.2)
            self.send('Input.dispatchMouseEvent', {
                'type': 'mouseMoved',
                'x': round(x, 1),
                'y': round(y, 1),
            })
            time.sleep(random.uniform(0.010, 0.028))

        self._mouse_x = target_x
        self._mouse_y = target_y

    def human_click_point(self, x: float, y: float) -> None:
        self.human_move_mouse(x, y)
        time.sleep(random.uniform(0.05, 0.14))
        self.send('Input.dispatchMouseEvent', {
            'type': 'mousePressed',
            'x': round(x, 1),
            'y': round(y, 1),
            'button': 'left',
            'clickCount': 1,
        })
        time.sleep(random.uniform(0.045, 0.125))
        self.send('Input.dispatchMouseEvent', {
            'type': 'mouseReleased',
            'x': round(x, 1),
            'y': round(y, 1),
            'button': 'left',
            'clickCount': 1,
        })

    def human_click_selector(self, selector: str, timeout: float = 15.0) -> bool:
        if not self.wait_for_selector(selector, timeout=timeout):
            return False
        box = self.get_element_box(selector)
        if not box:
            return False
        time.sleep(random.uniform(0.25, 0.55))
        # Re-lê coordenadas após scrollIntoView suave
        box = self.get_element_box(selector) or box
        target_x = box['x'] + box['width'] * random.uniform(0.28, 0.72)
        target_y = box['y'] + box['height'] * random.uniform(0.30, 0.70)
        self.human_click_point(target_x, target_y)
        return True

    def press_enter(self) -> None:
        self.send('Input.dispatchKeyEvent', {
            'type': 'keyDown',
            'key': 'Enter',
            'code': 'Enter',
            'windowsVirtualKeyCode': 13,
            'nativeVirtualKeyCode': 13,
        })
        time.sleep(random.uniform(0.025, 0.06))
        self.send('Input.dispatchKeyEvent', {
            'type': 'keyUp',
            'key': 'Enter',
            'code': 'Enter',
            'windowsVirtualKeyCode': 13,
            'nativeVirtualKeyCode': 13,
        })

    def clear_focused_editor(self) -> None:
        """Seleciona tudo (Ctrl+A) e apaga (Backspace) no editor focado."""
        self.send('Input.dispatchKeyEvent', {
            'type': 'keyDown',
            'key': 'a',
            'code': 'KeyA',
            'modifiers': 2,  # Ctrl
            'windowsVirtualKeyCode': 65,
        })
        self.send('Input.dispatchKeyEvent', {
            'type': 'keyUp',
            'key': 'a',
            'code': 'KeyA',
            'modifiers': 2,
            'windowsVirtualKeyCode': 65,
        })
        time.sleep(random.uniform(0.08, 0.16))
        self.send('Input.dispatchKeyEvent', {
            'type': 'keyDown',
            'key': 'Backspace',
            'code': 'Backspace',
            'windowsVirtualKeyCode': 8,
        })
        self.send('Input.dispatchKeyEvent', {
            'type': 'keyUp',
            'key': 'Backspace',
            'code': 'Backspace',
            'windowsVirtualKeyCode': 8,
        })

    def human_type(self, text: str) -> None:
        """
        Digita texto com ritmo humano variável (compatível com acentos, emojis e Draft.js/Lexical do X).
        URLs longas são coladas de uma vez como um humano faria (Ctrl+V), enquanto o restante é digitado.
        """
        # Quebra mantendo URLs intactas (humano cola URL em vez de digitar letra por letra)
        import re
        tokens = re.split(r'(https?://\S+)', text)

        for token in tokens:
            if not token:
                continue
            if token.startswith('http://') or token.startswith('https://'):
                time.sleep(random.uniform(0.20, 0.48))
                self.send('Input.insertText', {'text': token})
                time.sleep(random.uniform(0.30, 0.65))
                continue

            for ch in token:
                if ch == '\n':
                    time.sleep(random.uniform(0.12, 0.30))
                    self.press_enter()
                    time.sleep(random.uniform(0.15, 0.38))
                    continue

                self.send('Input.insertText', {'text': ch})

                if ch in '.!?:;':
                    time.sleep(random.uniform(0.11, 0.28))
                elif ch == ',':
                    time.sleep(random.uniform(0.08, 0.19))
                elif ch == ' ':
                    if random.random() < 0.08:
                        time.sleep(random.uniform(0.22, 0.55))
                    else:
                        time.sleep(random.uniform(0.04, 0.11))
                else:
                    time.sleep(random.uniform(0.028, 0.098))

    def human_scroll(self, delta_y: int = 750) -> None:
        """Rola a página em incrementos suaves (evita bloqueio do compositor em mouseWheel CDP)."""
        steps = random.randint(3, 5)
        per_step = delta_y / steps
        for _ in range(steps):
            dy = round(per_step * random.uniform(0.85, 1.15))
            self.eval_js(
                f"window.scrollBy({{ top: {dy}, left: 0, behavior: 'smooth' }})",
                await_promise=False,
                timeout=10.0,
            )
            time.sleep(random.uniform(0.14, 0.28))

    def upload_file_to_input(self, selector: str, file_path: Path) -> bool:
        """Anexa arquivo (MP4/JPG/PNG) diretamente ao input[type=file] nativo via CDP."""
        resolved = Path(file_path).resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Arquivo de mídia não encontrado: {resolved}")

        doc = self.send('DOM.getDocument', {'depth': -1, 'pierce': True})
        root_id = (doc.get('root') or {}).get('nodeId')
        if not root_id:
            return False

        res = self.send('DOM.querySelector', {'nodeId': root_id, 'selector': selector})
        node_id = res.get('nodeId')
        if not node_id:
            return False

        self.send('DOM.setFileInputFiles', {
            'nodeId': node_id,
            'files': [str(resolved)],
        })
        return True
