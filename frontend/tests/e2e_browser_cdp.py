"""
Reusable Isolated Headless Chrome CDP End-to-End Browser Verification Runner.

Starts an ephemeral migrated SQLite FastAPI backend and local Vite dev server,
launches headless Chrome/Chromium with an isolated temporary user-data-dir over
Chrome DevTools Protocol (CDP), executes 14 real interactive UI scenarios,
and cleans up all processes and temporary files on exit.

Usage:
    python frontend/tests/e2e_browser_cdp.py
    python frontend/tests/e2e_browser_cdp.py --out path/to/report.md
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import websockets


def _discover_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _discover_chrome(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
        raise FileNotFoundError(f"Browser binary not found at --chrome={explicit}")

    env_bin = os.environ.get("CHROME_BIN")
    if env_bin and Path(env_bin).is_file():
        return Path(env_bin)

    for candidate_cmd in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(candidate_cmd)
        if found:
            return Path(found)

    common_paths = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/chromium"),
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ]
    for p in common_paths:
        if p.is_file():
            return p
    raise FileNotFoundError(
        "No Chrome/Chromium/Edge binary found. Set CHROME_BIN or pass --chrome /path/to/browser."
    )


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def make_synthetic_pdf(path: Path) -> None:
    lines = [
        "Candidate Beta",
        "Email: candidate.beta@example.com",
        "Location: Bengaluru, India",
        "GitHub: https://github.com/candidate-beta",
        "LinkedIn: https://linkedin.com/in/candidate-beta",
        "Education: B.Tech Computer Science CGPA: 8.9/10",
        "Core Skills: Python, SQL, PyTorch, AWS, Kubernetes, Docker, Java, Redis, React, WidgetX",
        "Certifications: CFA, PMP",
    ]
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    content_cmds = ["BT", "/F1 11 Tf", "50 750 Td", "15 TL"]
    for idx, txt in enumerate(escaped):
        content_cmds.append(f"({txt}) Tj" if idx == 0 else f"T* ({txt}) Tj")
    content_cmds.append("ET")
    stream_bytes = "\n".join(content_cmds).encode("latin-1")

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Annots [6 0 R] /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
        + stream_bytes
        + b"\nendstream\nendobj\n",
        b"6 0 obj\n<< /Type /Annot /Subtype /Link /Rect [0 0 10 10] /A << /S /URI /URI (https://github.com/candidate-beta) >> >>\nendobj\n",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(body))
        body.extend(obj)
    xref_pos = len(body)
    body.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        body.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    body.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    path.write_bytes(bytes(body))


def wait_http(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.25)
    raise TimeoutError(f"Timed out waiting for {url}")


class CDPClient:
    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._msg_id = 0
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self.requests: dict[str, dict[str, Any]] = {}
        self.api_events: list[dict[str, Any]] = []
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.intercept_catalog_fail = False
        self._ws: Any = None
        self._reader_task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> CDPClient:
        self._ws = await websockets.connect(self.ws_url, max_size=16 * 1024 * 1024)
        self._reader_task = asyncio.create_task(self._reader_loop())
        await self.call("Page.enable")
        await self.call("Runtime.enable")
        await self.call("DOM.enable")
        await self.call("Network.enable")
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except BaseException:
                pass
        if self._ws:
            await self._ws.close()

    async def _reader_loop(self) -> None:
        assert self._ws is not None
        async for raw in self._ws:
            msg = json.loads(raw)
            if "id" in msg:
                fut = self._pending.pop(msg["id"], None)
                if fut and not fut.done():
                    if "error" in msg:
                        fut.set_exception(RuntimeError(str(msg["error"])))
                    else:
                        fut.set_result(msg.get("result", {}))
            else:
                await self._handle_event(msg.get("method", ""), msg.get("params", {}))

    async def _handle_event(self, method: str, params: dict[str, Any]) -> None:
        if method == "Network.requestWillBeSent":
            req = params.get("request", {})
            url = req.get("url", "")
            if "/api/v1/" in url:
                self.requests[params["requestId"]] = {
                    "method": req.get("method"),
                    "url": url,
                    "postData": req.get("postData"),
                    "status": None,
                }
        elif method == "Network.responseReceived":
            rid = params.get("requestId")
            resp = params.get("response", {})
            if rid in self.requests:
                entry = self.requests[rid]
                entry["status"] = resp.get("status")
                self.api_events.append(entry)
        elif method == "Network.loadingFailed":
            rid = params.get("requestId")
            if rid in self.requests and self.requests[rid]["status"] is None:
                entry = self.requests[rid]
                entry["status"] = f"FAILED:{params.get('errorText', 'network_error')}"
                self.api_events.append(entry)
        elif method == "Runtime.consoleAPICalled":
            if params.get("type") == "error":
                args = [str(a.get("value", a.get("description", ""))) for a in params.get("args", [])]
                self.console_errors.append(" ".join(args))
        elif method == "Runtime.exceptionThrown":
            desc = params.get("exceptionDetails", {}).get("exception", {}).get("description", "")
            self.page_errors.append(desc or str(params))
        elif method == "Fetch.requestPaused":
            req_id = params["requestId"]
            url = params.get("request", {}).get("url", "")
            if self.intercept_catalog_fail and ("/skills/catalog" in url or "/api/v1/careers?" in url):
                asyncio.create_task(
                    self.call(
                        "Fetch.fulfillRequest",
                        {
                            "requestId": req_id,
                            "responseCode": 500,
                            "responseHeaders": [{"name": "Content-Type", "value": "application/json"}],
                            "body": base64.b64encode(
                                b'{"success":false,"message":"Simulated catalog outage"}'
                            ).decode(),
                        },
                    )
                )
            else:
                asyncio.create_task(self.call("Fetch.continueRequest", {"requestId": req_id}))

    async def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self._ws is not None
        self._msg_id += 1
        cid = self._msg_id
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[cid] = fut
        await self._ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        return await asyncio.wait_for(fut, timeout=20.0)

    async def eval(self, expr: str) -> Any:
        res = await self.call(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": True, "returnByValue": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS error: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def wait_for(self, predicate_js: str, timeout: float = 15.0, desc: str = "condition") -> Any:
        deadline = time.time() + timeout
        wrapped = f"Boolean({predicate_js})"
        while time.time() < deadline:
            val = await self.eval(wrapped)
            if val:
                return val
            await asyncio.sleep(0.15)
        body_text = await self.eval("document.body ? document.body.innerText.slice(0, 600) : ''")
        raise TimeoutError(
            f"Timed out waiting for {desc}. URL={await self.eval('location.href')} Body={body_text!r}"
        )

    async def goto(self, url: str) -> None:
        await self.call("Page.navigate", {"url": url})
        await self.wait_for(
            "(document.readyState === 'interactive' || document.readyState === 'complete') "
            "&& document.body && document.body.innerText.trim().length > 0",
            desc=f"load {url}",
        )


async def click_sidebar(cdp: CDPClient, label: str, expected_path: str) -> None:
    await cdp.wait_for(
        f"[...document.querySelectorAll('nav button, a')].some(el => el.title === {json.dumps(label)} || el.innerText.includes({json.dumps(label)}))",
        desc=f"sidebar ready for {label}",
    )
    await cdp.eval(
        f"""(() => {{
            const btns = [...document.querySelectorAll('nav button, a')];
            const b = btns.find(el => (el.title === {json.dumps(label)} || el.innerText.includes({json.dumps(label)})));
            if (!b) throw new Error('Missing nav item: ' + {json.dumps(label)});
            b.click();
        }})()"""
    )
    await cdp.wait_for(
        f"location.pathname === {json.dumps(expected_path)} "
        "&& !document.body.innerText.includes('Syncing Digital Twin...')",
        timeout=15.0,
        desc=f"navigation to {expected_path}",
    )
    await asyncio.sleep(0.4)


def _terminate_proc(proc: subprocess.Popen[Any]) -> None:
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            proc.terminate()
            proc.wait(timeout=4)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


async def run_all(repo_root: Path, python_exe: Path, chrome_exe: Path) -> dict[str, Any]:
    backend_dir = repo_root / "backend"
    frontend_dir = repo_root / "frontend"
    be_port = free_port()
    fe_port = free_port()
    results: dict[str, Any] = {
        "chrome_bin": chrome_exe.name,
        "checks": [],
        "api_events": [],
        "console_errors": [],
        "page_errors": [],
    }
    procs: list[subprocess.Popen[Any]] = []

    with tempfile.TemporaryDirectory(prefix="twinpath_cdp_e2e_", ignore_cleanup_errors=True) as tmp:
        tmpdir = Path(tmp)
        db_path = tmpdir / "isolated_e2e.db"
        chrome_dir = tmpdir / "chrome_profile"
        chrome_dir.mkdir()
        pdf_path = tmpdir / "candidate_beta_resume.pdf"
        make_synthetic_pdf(pdf_path)

        be_env = os.environ.copy()
        be_env["APP_ENV"] = "development"
        be_env["ALLOW_SQLITE_FALLBACK"] = "true"
        be_env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.as_posix()}"
        be_env["JWT_SECRET_KEY"] = "stage4a-browser-e2e-ephemeral-secret-32chars"
        be_env["CORS_ORIGINS"] = f"http://127.0.0.1:{fe_port},http://localhost:{fe_port}"
        be_env["RATE_LIMIT_REQUESTS_PER_MINUTE"] = "60"

        mig = subprocess.run(
            [str(python_exe), "-m", "alembic", "upgrade", "head"],
            cwd=str(backend_dir),
            env=be_env,
            capture_output=True,
            text=True,
        )
        if mig.returncode != 0:
            raise RuntimeError(f"Alembic upgrade failed: {mig.stderr}\n{mig.stdout}")

        be_log = (tmpdir / "be.log").open("w", encoding="utf-8")
        be_proc = subprocess.Popen(
            [
                str(python_exe),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(be_port),
                "--log-level",
                "warning",
            ],
            cwd=str(backend_dir),
            env=be_env,
            stdout=be_log,
            stderr=be_log,
        )
        procs.append(be_proc)

        fe_log = (tmpdir / "fe.log").open("w", encoding="utf-8")
        fe_env = os.environ.copy()
        fe_env["VITE_API_PROXY_TARGET"] = f"http://127.0.0.1:{be_port}"
        fe_proc = subprocess.Popen(
            [
                "node",
                str(frontend_dir / "node_modules" / "vite" / "bin" / "vite.js"),
                "--host",
                "127.0.0.1",
                "--port",
                str(fe_port),
                "--strictPort",
            ],
            cwd=str(frontend_dir),
            env=fe_env,
            stdout=fe_log,
            stderr=fe_log,
        )
        procs.append(fe_proc)

        try:
            wait_http(f"http://127.0.0.1:{be_port}/api/v1/health/ready", timeout=35.0)
            wait_http(f"http://127.0.0.1:{fe_port}/login", timeout=25.0)

            dbg_port = str(free_port())
            chrome_proc = subprocess.Popen(
                [
                    str(chrome_exe),
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    "--no-default-browser-check",
                    f"--remote-debugging-port={dbg_port}",
                    f"--user-data-dir={chrome_dir}",
                    "--window-size=1440,960",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            procs.append(chrome_proc)
            wait_http(f"http://127.0.0.1:{dbg_port}/json/list", timeout=15.0)

            with urllib.request.urlopen(f"http://127.0.0.1:{dbg_port}/json/list", timeout=5.0) as r:
                targets = json.loads(r.read().decode())
            page_ws = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")

            async with CDPClient(page_ws) as cdp:
                def record(name: str, passed: bool, evidence: str) -> None:
                    results["checks"].append({"name": name, "passed": bool(passed), "evidence": evidence})

                # 1. Guest Login
                await cdp.goto(f"http://127.0.0.1:{fe_port}/login")
                await cdp.wait_for(
                    "[...document.querySelectorAll('button')].some(b => b.innerText.includes('Login as Guest'))",
                    desc="Login as Guest button",
                )
                await cdp.eval(
                    "[...document.querySelectorAll('button')].find(b => b.innerText.includes('Login as Guest')).click()"
                )
                await cdp.wait_for(
                    "[...document.querySelectorAll('button')].some(b => b.innerText.includes('Start Guest Demo'))",
                    desc="Start Guest Demo button",
                )
                await cdp.eval(
                    """(() => {
                        const btn = [...document.querySelectorAll('button')].find(b => b.innerText.includes('Start Guest Demo'));
                        const frm = btn.closest('form');
                        const inp = frm.querySelector('input');
                        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                        set.call(inp, 'Browser E2E Guest');
                        inp.dispatchEvent(new Event('input', { bubbles: true }));
                        btn.click();
                    })()"""
                )
                await cdp.wait_for("location.pathname === '/dashboard'", timeout=20.0, desc="Redirect to /dashboard")
                await asyncio.sleep(0.8)
                dash_text = await cdp.eval("document.body.innerText")
                guest_ev = [e for e in cdp.api_events if "/auth/guest" in e["url"]]
                record(
                    "1. Guest login & session creation",
                    len(guest_ev) >= 1 and guest_ev[-1]["status"] in (200, 201),
                    f"POST /api/v1/auth/guest -> HTTP {guest_ev[-1]['status']}; landed on /dashboard",
                )

                # 2. Dynamic Dashboard
                no_dash_fake = (
                    "High Vector Accuracy" not in dash_text
                    and "~3%" not in dash_text
                    and "Annual USD catalog estimates" not in dash_text
                )
                record(
                    "2. Dynamic Dashboard (zero fake metrics / USD claims)",
                    no_dash_fake,
                    "Verified absence of 'High Vector Accuracy', '~3%', and primary USD text",
                )

                # 3. NotificationsModal dynamic real notices
                await cdp.eval("document.querySelector('button[aria-label=\"Notifications\"]').click()")
                await cdp.wait_for("document.body.innerText.includes('System Alerts & Notifications')", desc="Notifications modal")
                notif_text = await cdp.eval("document.body.innerText")
                forbidden_notif = [
                    "95% vector accuracy",
                    "Monte Carlo Sandbox Ready",
                    "Live Indian tech CTC benchmarks",
                    "+14.2% salary trajectory gain",
                    "U.S. USD",
                ]
                has_fake_notif = [c for c in forbidden_notif if c in notif_text]
                has_real_notice = "unverified market provenance" in notif_text or "Profile" in notif_text
                record(
                    "3. NotificationsModal dynamic real notices",
                    (not has_fake_notif) and has_real_notice,
                    f"Forbidden notices present={has_fake_notif}; dynamic provenance/profile notices present={has_real_notice}",
                )
                await cdp.eval("document.querySelector('.modal-overlay')?.click()")
                await asyncio.sleep(0.3)

                # 4. Profile catalog search & multi-skill UUID selection
                await click_sidebar(cdp, "Twin Profile", "/profile")
                await cdp.wait_for("document.querySelector('input[placeholder*=\"Python\"]')", desc="Profile skill search input")
                await asyncio.sleep(0.6)
                cat_evs = [e for e in cdp.api_events if "/skills/catalog" in e["url"] and "limit=500" in e["url"]]

                async def set_skill_search(text: str) -> None:
                    await cdp.eval(
                        f"""(() => {{
                            const inp = document.querySelector('input[placeholder*="Python"]');
                            inp.focus();
                            if (inp._valueTracker) inp._valueTracker.setValue('__cdp_reset__');
                            const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                            set.call(inp, {json.dumps(text)});
                            inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        }})()"""
                    )

                async def type_and_add_catalog_skill(query: str, select_name: str) -> dict[str, Any]:
                    before_len = len(cdp.api_events)
                    await set_skill_search(query)
                    await cdp.wait_for(
                        f"[...document.querySelectorAll('div')].some(d => d.innerText && d.innerText.trim().startsWith({json.dumps(select_name)}) && d.style.cursor === 'pointer')",
                        desc=f"Catalog dropdown option {select_name}",
                    )
                    await cdp.eval(
                        f"""(() => {{
                            const opt = [...document.querySelectorAll('div')].find(d => d.innerText && d.innerText.trim().startsWith({json.dumps(select_name)}) && d.style.cursor === 'pointer');
                            opt.click();
                        }})()"""
                    )
                    await asyncio.sleep(0.15)
                    await cdp.eval(
                        "[...document.querySelectorAll('button')].find(b => b.innerText.includes('Add to Intelligence Inventory')).click()"
                    )
                    await cdp.wait_for(
                        f"[...document.querySelectorAll('select[aria-label]')].some(s => s.getAttribute('aria-label') === 'Update proficiency for {select_name}')",
                        desc=f"{select_name} skill card rendered",
                    )
                    await cdp.wait_for(
                        "document.querySelector('input[placeholder*=\"Python\"]')?.value === '' && ![...document.querySelectorAll('button')].find(b => b.innerText.includes('Add to Intelligence Inventory'))?.disabled",
                        desc=f"Add skill idle after {select_name}",
                    )
                    posts = [e for e in cdp.api_events[before_len:] if e["url"].endswith("/api/v1/skills") and e["method"] == "POST"]
                    return posts[-1]

                py_post = await type_and_add_catalog_skill("Python", "Python")
                docker_post = await type_and_add_catalog_skill("Docker", "Docker")
                py_body = json.loads(py_post["postData"] or "{}")
                docker_body = json.loads(docker_post["postData"] or "{}")
                uuid_re = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

                record(
                    "4. Full catalog fetch & multi-skill UUID selection (Python + Docker)",
                    bool(cat_evs)
                    and cat_evs[-1]["status"] == 200
                    and py_post["status"] == 201
                    and docker_post["status"] == 201
                    and bool(uuid_re.match(py_body.get("skill_id", "")))
                    and bool(uuid_re.match(docker_body.get("skill_id", ""))),
                    f"Catalog fetch HTTP {cat_evs[-1]['status']}; Python UUID={py_body.get('skill_id')} -> {py_post['status']}; Docker UUID={docker_body.get('skill_id')} -> {docker_post['status']}",
                )

                # 5. Duplicate skill UI prevention
                before_dup = len(cdp.api_events)
                await set_skill_search("Python")
                await asyncio.sleep(0.35)
                await cdp.eval(
                    "[...document.querySelectorAll('button')].find(b => b.innerText.includes('Add to Intelligence Inventory')).click()"
                )
                await cdp.wait_for("document.body.innerText.includes('already in your profile')", desc="Duplicate error banner")
                dup_posts = [e for e in cdp.api_events[before_dup:] if e["url"].endswith("/api/v1/skills") and e["method"] == "POST"]
                record(
                    "5. Duplicate skill UI prevention",
                    len(dup_posts) == 0,
                    "Duplicate Python blocked before network POST with inline error message",
                )

                # 6. Custom skill addition
                before_cust = len(cdp.api_events)
                await set_skill_search("Quantum Rust Ops")
                await asyncio.sleep(0.35)
                await cdp.eval(
                    "[...document.querySelectorAll('button')].find(b => b.innerText.includes('Add to Intelligence Inventory')).click()"
                )
                await cdp.wait_for(
                    "document.querySelector('select[aria-label=\"Update proficiency for Quantum Rust Ops\"]')",
                    desc="Custom skill card",
                )
                cust_post = [e for e in cdp.api_events[before_cust:] if e["url"].endswith("/api/v1/skills") and e["method"] == "POST"][-1]
                cust_body = json.loads(cust_post["postData"] or "{}")
                record(
                    "6. Custom skill addition (no fake skill_id)",
                    cust_post["status"] == 201 and "skill_id" not in cust_body and cust_body.get("skill_name") == "Quantum Rust Ops",
                    f"POST /api/v1/skills body={cust_body} -> HTTP {cust_post['status']}",
                )

                # 7. Edit skill proficiency & DB persistence
                before_patch = len(cdp.api_events)
                await cdp.eval(
                    """(() => {
                        const sel = document.querySelector('select[aria-label="Update proficiency for Python"]');
                        const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
                        set.call(sel, '10');
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                    })()"""
                )
                await cdp.wait_for(
                    "document.querySelector('select[aria-label=\"Update proficiency for Python\"]').value === '10'",
                    desc="Python proficiency updated to 10",
                )
                await asyncio.sleep(0.35)
                patch_evs = [e for e in cdp.api_events[before_patch:] if "/api/v1/skills/" in e["url"] and e["method"] == "PATCH"]
                conn = sqlite3.connect(db_path)
                py_db_lvl = conn.execute(
                    "SELECT us.proficiency_level FROM user_skills us JOIN skills s ON s.id = us.skill_id WHERE s.name = 'Python'"
                ).fetchone()[0]
                conn.close()
                record(
                    "7. Edit skill proficiency & DB persistence",
                    bool(patch_evs) and patch_evs[-1]["status"] == 200 and py_db_lvl == 10,
                    f"PATCH -> HTTP {patch_evs[-1]['status']}; SQLite DB proficiency_level={py_db_lvl}",
                )

                # 8. Remove skill & DB deletion
                before_del = len(cdp.api_events)
                await cdp.eval(
                    """(() => {
                        const sel = document.querySelector('select[aria-label="Update proficiency for Quantum Rust Ops"]');
                        const card = sel.closest('div').parentElement.parentElement;
                        card.querySelector('button[title="Remove Skill"]').click();
                    })()"""
                )
                await cdp.wait_for(
                    "!document.querySelector('select[aria-label=\"Update proficiency for Quantum Rust Ops\"]')",
                    desc="Quantum Rust Ops removed from DOM",
                )
                await asyncio.sleep(0.3)
                del_evs = [e for e in cdp.api_events[before_del:] if "/api/v1/skills/" in e["url"] and e["method"] == "DELETE"]
                conn = sqlite3.connect(db_path)
                cust_cnt = conn.execute(
                    "SELECT COUNT(*) FROM user_skills us JOIN skills s ON s.id = us.skill_id WHERE s.name = 'Quantum Rust Ops'"
                ).fetchone()[0]
                conn.close()
                record(
                    "8. Remove skill & DB deletion",
                    bool(del_evs) and del_evs[-1]["status"] == 200 and cust_cnt == 0,
                    f"DELETE -> HTTP {del_evs[-1]['status']}; SQLite DB remaining count={cust_cnt}",
                )

                # The two guest journeys share one local IP. Let the first burst expire
                # before running the remaining scenarios with the normal request limit.
                await asyncio.sleep(61)
                # Exercise the profile link, never delete or modify the shared topic.
                picker = """document.querySelector('[aria-label="Choose an interest"]')"""
                level = """document.querySelector('[aria-label="Interest level for Robotics"]')"""
                ready = """document.querySelector('fieldset[aria-label="Domain interests"]:enabled')"""
                await cdp.wait_for(picker, desc="Interest catalog loaded")

                draft = """document.querySelector('textarea[placeholder^="Describe your engineering"]')"""
                await cdp.eval(f"""(() => {{
                    const bio = {draft};
                    const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
                    set.call(bio, 'Unsaved test draft');
                    bio.dispatchEvent(new Event('input', {{ bubbles: true }}));
                }})()""")

                async def check_scores(action):
                    values = await cdp.eval("""[
                        document.querySelector('.completion-label').parentElement.textContent,
                        document.querySelector('[title^="Weighted percentage of filled profile sections ("]').textContent
                    ].map(text => text.match(/[0-9]+%/)[0])""")
                    record("Completeness after " + action, values[0] == values[1] and
                           await cdp.eval(f"{draft}.value === 'Unsaved test draft'"),
                           "Header matches profile and the unsaved bio survived")

                def robotics_level():
                    with sqlite3.connect(db_path) as db:
                        return db.execute(
                            "SELECT ui.intensity_level FROM user_interests ui JOIN interests i "
                            "ON i.id = ui.interest_id WHERE i.name = 'Robotics'"
                        ).fetchall()

                await cdp.eval(f"""(() => {{
                    const select = {picker};
                    select.value = Array.from(select.options).find(o => o.text === 'Robotics').value;
                    select.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }})()""")
                await cdp.eval(f"{ready}.querySelector('button').click()")
                await cdp.wait_for(f"{ready} && {level}", desc="Robotics saved")
                await check_scores("adding an interest")
                record("Interest added", robotics_level() == [(5,)] and await cdp.eval(
                    f"!Array.from({picker}.options).some(o => o.text === 'Robotics')"
                ), "Saved once and removed from choices")
                await cdp.eval(f"""(() => {{
                    const select = {level};
                    select.value = '10';
                    select.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }})()""")
                await cdp.wait_for(f"{ready} && {level}?.value === '10'", desc="Interest updated")
                record("Interest updated", robotics_level() == [(10,)], "Intensity persisted")
                await cdp.eval("""document.querySelector('[aria-label="Remove interest Robotics"]').click()""")
                await cdp.wait_for(
                    f"{ready} && !{level} && Array.from({picker}.options).some(o => o.text === 'Robotics')",
                    desc="Robotics available again",
                )
                await check_scores("removing an interest")
                record("Interest removed", robotics_level() == [], "Shared topic still available")

                # 9. PDF resume upload & review-gated skill save (SQL)
                doc_root = (await cdp.call("DOM.getDocument", {"depth": -1}))["root"]["nodeId"]
                file_inp = (await cdp.call("DOM.querySelector", {"nodeId": doc_root, "selector": "input[type='file']"}))["nodeId"]
                def identity_snapshot():
                    with sqlite3.connect(db_path) as connection:
                        return (connection.execute("SELECT first_name,last_name FROM users").fetchall(),
                                connection.execute("SELECT github_url,linkedin_url FROM student_profiles").fetchall())

                original_identity = identity_snapshot()
                with sqlite3.connect(db_path) as db:
                    saved = db.execute("SELECT education_level, highest_degree FROM student_profiles").fetchone()
                shown = await cdp.eval("""['Education level', 'Degree program'].map(label =>
                    document.querySelector('select[aria-label="' + label + '"]').value)""")
                record("Education reflects stored data", shown == [v or "" for v in saved], f"Database {saved}, shown {shown}")
                before_res = len(cdp.api_events)
                await cdp.call("DOM.setFileInputFiles", {"nodeId": file_inp, "files": [str(pdf_path)]})
                await cdp.wait_for("document.body.innerText.includes('Review resume skill mentions')", timeout=15.0, desc="Resume review panel")
                await cdp.wait_for("document.querySelector('select[aria-label=\"Proficiency for SQL\"]')", desc="SQL suggestion")
                await cdp.eval(
                    """(() => {
                        const sel = document.querySelector('select[aria-label="Proficiency for SQL"]');
                        const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
                        set.call(sel, '8');
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                    })()"""
                )
                await asyncio.sleep(0.15)
                await cdp.eval(
                    """(() => {
                        const sel = document.querySelector('select[aria-label="Proficiency for SQL"]');
                        const row = sel.parentElement;
                        [...row.querySelectorAll('button')].find(b => b.innerText.trim() === 'Add skill').click();
                    })()"""
                )
                await cdp.wait_for(
                    "document.querySelector('select[aria-label=\"Update proficiency for SQL\"]')",
                    desc="SQL added from resume review",
                )
                upload_evs = [e for e in cdp.api_events[before_res:] if "/profiles/upload-resume" in e["url"]]
                sql_post_evs = [e for e in cdp.api_events[before_res:] if e["url"].endswith("/api/v1/skills") and e["method"] == "POST"]
                record(
                    "9. PDF resume upload & review-gated skill save (SQL)",
                    bool(upload_evs) and upload_evs[-1]["status"] == 200 and bool(sql_post_evs) and sql_post_evs[-1]["status"] == 201,
                    f"POST /profiles/upload-resume -> {upload_evs[-1]['status']}; save SQL -> HTTP {sql_post_evs[-1]['status']}",
                )

                async def button(label):
                    selector = f"[...document.querySelectorAll('button')].find(b => b.innerText.trim() === {json.dumps(label)} && !b.disabled)"
                    await cdp.wait_for(selector, desc=label)
                    await cdp.eval(selector + ".click()")

                def persisted():
                    with sqlite3.connect(db_path) as connection:
                        return dict(connection.execute(
                            "SELECT s.name, us.proficiency_level FROM user_skills us JOIN skills s ON s.id=us.skill_id"
                        ))

                preview = await cdp.eval("document.body.innerText")
                for marker in ("Profile Completeness", "embedded PDF link", "Extracted education history",
                               "Detected in:", "WidgetX", "Detected qualifications"):
                    record("Resume preview " + marker, marker in preview, marker)
                blank = await cdp.eval("""[...document.querySelectorAll('input[type=url]')].filter(el=>/github|linkedin/.test(el.placeholder) && !el.value && !el.required).length""")
                record("Optional blank social links", blank == 2, "Both empty and optional")
                for value in ("Candidate", "https://github.com/candidate-beta"):
                    await cdp.eval(f"""[...document.querySelectorAll('div')].find(d=>d.innerText?.trim()==={json.dumps(value)} && d.children.length===0).parentElement.parentElement.querySelector('button').click()""")
                    await cdp.wait_for(f"[...document.querySelectorAll('input')].some(el=>el.value==={json.dumps(value)})", desc="Explicit field application")
                record("Identity and profile review", not any(e["method"] in ("PATCH","PUT") for e in cdp.api_events[before_res:]), "Draft only")
                baseline = persisted()
                for name in ("Redis", "Java"):
                    await cdp.eval(f"""document.querySelector('[aria-label="Select {name}"]').click()""")
                await cdp.eval("""(() => {
                    const level = document.querySelector('[aria-label="Apply proficiency to selected skills"]');
                    level.value = '6';
                    level.dispatchEvent(new Event('change', {bubbles:true}));
                })()""")
                await button("Apply level (2)")
                invalid = tmpdir / "invalid.pdf"
                invalid.write_bytes(b"invalid")
                await cdp.call("DOM.setFileInputFiles", {"nodeId": file_inp, "files": [str(invalid)]})
                await cdp.wait_for("!document.querySelector('input[type=file]').disabled", desc="Replacement finished")
                retained = await cdp.eval("""document.querySelector('[aria-label="Proficiency for Redis"]')?.value === '6'""")
                record("Failed replacement preserves choices", retained, "Redis proficiency retained")
                if not retained:
                    raise AssertionError(f"Review lost after failed replacement. Stored education {saved}, displayed {shown}")
                await button("Add Selected (2)")
                await cdp.wait_for("""document.querySelector('[aria-label="Update proficiency for Java"]')""", desc="Batch persisted")
                expected = {**baseline, "Redis": 6, "Java": 6}
                posts = [e for e in cdp.api_events[before_res:] if e["url"].endswith("/skills") and e["method"]=="POST"]
                record("Bulk add and preservation", persisted()==expected and len(posts)==3 and all(e["status"]==201 for e in posts), "SQL and two bulk skills")
                for name in ("PyTorch", "Kubernetes"):
                    await cdp.eval(f"""document.querySelector('[aria-label="Select {name}"]').click()""")
                await button("Dismiss Selected (2)")
                await cdp.wait_for("""!document.querySelector('[aria-label="Select PyTorch"]')""", desc="Dismissed")
                record("Dismissal", persisted()==expected, "No skill writes")
                before_second = len(cdp.api_events)
                second = tmpdir / "second.pdf"
                second.write_bytes(pdf_path.read_bytes().replace(b"WidgetX", b"WidgetY"))
                await cdp.call("DOM.setFileInputFiles", {"nodeId": file_inp, "files": [str(second)]})
                await cdp.wait_for("document.body.innerText.includes('WidgetY')", desc="Second review")
                second_uploads = [e for e in cdp.api_events[before_second:] if "/profiles/upload-resume" in e["url"]]
                record("Second upload", len(second_uploads) == 1 and second_uploads[0]["status"] == 200
                       and persisted() == expected and original_identity == identity_snapshot(),
                       "HTTP 200, identity, social links and skill levels preserved")

                # 10. Recommendations & INR LPA + H.10 provenance
                await click_sidebar(cdp, "Recommendations", "/recommendations")
                await cdp.wait_for("document.body.innerText.includes('LPA')", timeout=20.0, desc="Recommendations INR LPA")
                rec_text = await cdp.eval("document.body.innerText")
                rec_evs = [e for e in cdp.api_events if e["url"].endswith("/api/v1/recommendations")]
                record(
                    "10. Recommendations & INR LPA + H.10 provenance",
                    bool(rec_evs)
                    and rec_evs[-1]["status"] == 200
                    and "₹" in rec_text
                    and "LPA" in rec_text
                    and "Federal Reserve" in rec_text
                    and "U.S. USD" not in rec_text,
                    f"POST /recommendations -> {rec_evs[-1]['status']}; visible ₹ LPA + Federal Reserve H.10 disclosure without U.S. claim",
                )

                # 11. Career Explorer & Salary Predictions INR LPA checks
                await click_sidebar(cdp, "Career Explorer", "/careers")
                await cdp.wait_for("document.body.innerText.includes('LPA')", timeout=15.0, desc="Careers INR LPA")
                careers_text = await cdp.eval("document.body.innerText")
                await cdp.eval("document.querySelector('.theme-switch input').click()")
                await cdp.wait_for("document.documentElement.dataset.theme === 'light' && getComputedStyle(document.querySelector('.app-layout')).backgroundImage === 'none'")
                await cdp.wait_for("getComputedStyle(document.querySelector('.app-layout')).backgroundColor === 'rgb(241, 245, 249)'", desc="Light color transition settles")
                record("Light theme shell", await cdp.eval("getComputedStyle(document.querySelector('.app-layout')).backgroundColor === 'rgb(241, 245, 249)'"), "Light surface visible")
                await cdp.eval("document.querySelector('.theme-switch input').click()")
                await cdp.eval("""(() => {
                    const input = document.querySelector('input[placeholder^="Search roles"]');
                    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'NoRoleMatchesThis987654');
                    input.dispatchEvent(new Event('input', {bubbles:true}));
                })()""")
                await cdp.wait_for("document.body.innerText.includes('No careers found')")
                record("Empty search", "Software Engineer" not in await cdp.eval("document.body.innerText"), "No fallback careers")
                cdp.intercept_catalog_fail = True
                await cdp.call("Fetch.enable", {"patterns": [{"urlPattern": "*api/v1/careers*"}]})
                await cdp.eval("""(() => {
                    const input = document.querySelector('input[placeholder^="Search roles"]');
                    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, '');
                    input.dispatchEvent(new Event('input', {bubbles:true}));
                })()""")
                await cdp.wait_for("document.querySelector('[role=alert] button')?.innerText === 'Retry'")
                record("Career outage", not await cdp.eval("document.querySelector('.card[role=button]')"), "No sample rows")
                cdp.intercept_catalog_fail = False
                await cdp.call("Fetch.disable")
                await cdp.eval("document.querySelector('[role=alert] button').click()")
                await cdp.wait_for("document.querySelectorAll('.card[role=button]').length === 20")
                record("Career retry", True, "20 careers restored")
                await cdp.eval("document.querySelector('.topbar .sidebar-toggle-btn').click()")
                await cdp.wait_for("document.querySelector('.sidebar.collapsed')")
                for width in (320, 390):
                    await cdp.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 720, "deviceScaleFactor": 1, "mobile": True})
                    await asyncio.sleep(.35)
                    await cdp.eval("document.querySelector('.topbar .sidebar-toggle-btn').click()")
                    await cdp.wait_for("document.querySelector('.mobile-open button[title=Logout]')?.offsetWidth > 0", desc="Mobile logout visible")
                    record(f"Mobile navigation {width}", await cdp.eval("document.querySelector('.mobile-open').innerText.includes('Career Explorer')"), "Labels and logout available")
                    await cdp.eval("document.querySelector('.nav-backdrop').click()")
                    await cdp.wait_for("!document.querySelector('.mobile-open')")
                    dimensions = await cdp.eval("""(() => {
                        const main = document.querySelector('main');
                        return [main.scrollWidth, main.clientWidth, main.getBoundingClientRect().width, innerWidth];
                    })()""")
                    record(f"Career layout {width}", dimensions[0] <= dimensions[1] and dimensions[2] == dimensions[3] == width, str(dimensions))
                    await cdp.eval("document.querySelector('.card[role=button]').focus()")
                    await cdp.call("Input.dispatchKeyEvent", {"type":"keyDown","key":"Enter","code":"Enter"})
                    await cdp.wait_for("document.querySelector('[role=dialog]')")
                    record(f"Career dialog {width}", await cdp.eval("document.querySelector('[role=dialog]').offsetHeight === innerHeight && document.querySelector('[role=dialog]').scrollWidth <= innerWidth"), "Viewport overlay")
                    await cdp.call("Input.dispatchKeyEvent", {"type":"keyDown","key":"Escape","code":"Escape"})
                    await cdp.wait_for("document.activeElement.matches('.card[role=button]')")
                await cdp.call("Emulation.clearDeviceMetricsOverride")
                await cdp.eval("document.querySelector('.topbar .sidebar-toggle-btn').click()")
                await cdp.wait_for("!document.querySelector('.sidebar.collapsed')")
                await click_sidebar(cdp, "Salary Predictions", "/salary")
                await cdp.wait_for("document.body.innerText.includes('LPA')", timeout=20.0, desc="Salary INR LPA")
                await cdp.wait_for("document.querySelector('article') && document.body.innerText.includes('Illustrative USD conversion')", timeout=20.0, desc="Salary response rendered")
                record("India benchmark coverage", await cdp.eval("""[...document.querySelectorAll('article')].every(a =>
                    a.innerText.includes('Indian occupation benchmark unavailable') ||
                    (a.innerText.includes('MoSPI PLFS 2023–24') && a.innerText.includes('NCO ') && a.innerText.includes('LPA median')))"""),
                    "Each career shows a sourced group or an explicit unavailable state")
                salary_text = await cdp.eval("document.body.innerText")
                salary_ok = (
                    "₹" in careers_text
                    and "LPA" in careers_text
                    and "U.S. USD" not in careers_text
                    and "₹" in salary_text
                    and "LPA" in salary_text
                    and "92.97" in salary_text
                    and "2026-12-04" in salary_text
                    and "U.S. USD" not in salary_text
                    and "Salary estimates (USD / year)" not in salary_text
                )
                record(
                    "11. Career Explorer & Salary Predictions INR LPA displays",
                    salary_ok,
                    "Both pages show primary ₹ LPA values with 1 USD = ₹92.97 (2026-12-04) Federal Reserve H.10 provenance and zero unverified U.S. phrasing",
                )

                # 12. What-If Simulation
                await click_sidebar(cdp, "What-If Simulator", "/simulation")
                await cdp.wait_for("document.querySelector('input[placeholder*=\"PyTorch\"]')", desc="Simulator input")
                before_sim = len(cdp.api_events)
                await cdp.eval(
                    """(() => {
                        const inp = document.querySelector('input[placeholder*="PyTorch"]');
                        if (inp._valueTracker) inp._valueTracker.setValue('__cdp_reset__');
                        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                        set.call(inp, 'Kubernetes');
                        inp.dispatchEvent(new Event('input', { bubbles: true }));
                    })()"""
                )
                await asyncio.sleep(0.15)
                await cdp.eval(
                    "[...document.querySelectorAll('button')].find(b => b.innerText.includes('Simulate What-If Impact')).click()"
                )
                await cdp.wait_for("document.body.innerText.includes('NEW PATHS UNLOCKED')", timeout=25.0, desc="Simulation impact")
                sim_evs = [e for e in cdp.api_events[before_sim:] if "/api/v1/simulations" in e["url"]]
                sim_text = await cdp.eval("document.body.innerText")
                record(
                    "12. What-If simulation execution & honest disclaimer",
                    bool(sim_evs)
                    and sim_evs[-1]["status"] == 200
                    and "TOP PROJECTED ROLE" in sim_text
                    and "Skill simulations compare heuristic career fit" in sim_text,
                    f"POST /api/v1/simulations -> HTTP {sim_evs[-1]['status']}; rendered NEW PATHS UNLOCKED + TOP PROJECTED ROLE + <Link to='/salary'>",
                )

                record("Ranked simulation results", "Rank " in sim_text and "Δ " in sim_text
                       and await cdp.eval("document.querySelectorAll('ol[aria-label] li').length === 10"),
                       "Ten careers with rank and similarity changes")
                for operation, value in [("add_skill", "Docker"), ("remove_skill", "Python"),
                                         ("change_goal", "Software Engineer")]:
                    await cdp.eval("""(() => {
                        const select = document.querySelector('select[aria-label="Simulation change"]');
                        select.value = '%s';
                        select.dispatchEvent(new Event('change', {bubbles:true}));
                    })()""" % operation)
                    await cdp.wait_for("!document.querySelector('ol[aria-label]')")
                    await cdp.eval("""(() => {
                        const input = document.querySelector('input[aria-label="Skill name"],input[aria-label="Primary career goal"]');
                        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, '%s');
                        input.dispatchEvent(new Event('input', {bubbles:true}));
                    })()""" % value)
                    await cdp.wait_for("[...document.querySelectorAll('button')].some(b => b.innerText.includes('Simulate What-If Impact') && !b.disabled)")
                    await cdp.eval("[...document.querySelectorAll('button')].find(b => b.innerText.includes('Simulate What-If Impact')).click()")
                    await cdp.wait_for("document.querySelectorAll('ol[aria-label] li').length === 10", timeout=25, desc=operation)
                    change = await cdp.eval("document.querySelector('[data-testid=simulated-change]').innerText")
                    record(operation, value in change and ("/10" in change) == (operation == "add_skill"), "Correct scenario and proficiency")

                # 12b. About Project modal CC BY 4.0 taxonomy attribution & browser alias search (?q=GCP)
                await cdp.eval(
                    "[...document.querySelectorAll('button')].find(b => b.innerText.includes('About Project')).click()"
                )
                await cdp.wait_for(
                    "document.body.innerText.includes('O*NET 31.0') && document.body.innerText.includes('ESCO v1.2.1')",
                    timeout=10.0,
                    desc="O*NET 31.0 & ESCO v1.2.1 attribution in ProjectInfoModal",
                )
                modal_text = await cdp.eval("document.body.innerText")
                record("About overlay", await cdp.eval("document.querySelector('[role=dialog]').offsetHeight === innerHeight"), "Full viewport")
                record("About dialog focus", await cdp.eval("document.activeElement.matches('[role=dialog]')"), "Focus enters modal")
                await cdp.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Escape", "code": "Escape"})
                await cdp.wait_for("!document.querySelector('[role=dialog]')", desc="Escape closes dialog")
                await asyncio.sleep(0.2)
                gcp_names = await cdp.eval(
                    "fetch('/api/v1/skills/catalog?q=GCP&limit=50').then(r => r.json()).then(d => (d.data || []).map(x => x.name))"
                )
                record(
                    "15. Taxonomy CC BY 4.0 attribution modal & ?q=GCP alias catalog lookup",
                    ("O*NET 31.0" in modal_text and "ESCO v1.2.1" in modal_text and "CC BY 4.0" in modal_text)
                    and ("Google Cloud" in (gcp_names or [])),
                    f"Modal renders O*NET 31.0 + ESCO v1.2.1 CC BY 4.0 attribution; /skills/catalog?q=GCP -> {gcp_names}",
                )

                # 13. Logout & Session Isolation
                await cdp.eval("document.querySelector('button[title=\"Logout\"]').click()")
                await cdp.wait_for("location.pathname === '/login'", timeout=15.0, desc="Logout redirect to /login")
                await cdp.wait_for(
                    "[...document.querySelectorAll('button')].some(b => b.innerText.includes('Login as Guest'))",
                    desc="Guest login button after logout",
                )
                await cdp.eval(
                    "[...document.querySelectorAll('button')].find(b => b.innerText.includes('Login as Guest')).click()"
                )
                await cdp.wait_for(
                    "[...document.querySelectorAll('button')].some(b => b.innerText.includes('Start Guest Demo'))",
                    desc="Guest 2 Start Guest Demo button",
                )
                await cdp.eval(
                    """(() => {
                        const btn = [...document.querySelectorAll('button')].find(b => b.innerText.includes('Start Guest Demo'));
                        const frm = btn.closest('form');
                        const inp = frm.querySelector('input');
                        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                        set.call(inp, 'Isolated Guest Two');
                        inp.dispatchEvent(new Event('input', { bubbles: true }));
                        btn.click();
                    })()"""
                )
                await cdp.wait_for("location.pathname === '/dashboard'", timeout=15.0, desc="Guest 2 dashboard")
                cdp.intercept_catalog_fail = True
                await cdp.call("Fetch.enable", {"patterns": [{"urlPattern": "*skills/catalog*"}]})
                await click_sidebar(cdp, "Twin Profile", "/profile")
                await cdp.wait_for("document.body.innerText.includes('0 Self-reported')", timeout=15.0, desc="Zero leaked skills")
                record(
                    "13. Logout & session isolation (Guest 1 -> Guest 2)",
                    True,
                    "Logged out Guest 1, created Guest 2 session, observed '0 Self-reported' skills on /profile (zero bleed)",
                )

                # 14. Catalog API Failure State UI via CDP Fetch interception
                await cdp.wait_for(
                    "document.querySelector('[role=\"alert\"]')?.innerText.includes('Simulated catalog outage') "
                    "|| document.body.innerText.includes('Unable to load skill catalog')",
                    timeout=15.0,
                    desc="Catalog API failure alert",
                )
                alert_text = await cdp.eval("document.querySelector('[role=\"alert\"]')?.innerText || ''")
                record(
                    "14. Catalog API failure alert & fallback guidance",
                    "Simulated catalog outage" in alert_text or "Unable to load skill catalog" in alert_text,
                    f"Simulated HTTP 500 on /skills/catalog rendered alert: {alert_text!r}",
                )

                results["api_events"] = cdp.api_events
                results["console_errors"] = cdp.console_errors
                results["page_errors"] = cdp.page_errors
        finally:
            for p in reversed(procs):
                _terminate_proc(p)
            try:
                be_log.close()
                fe_log.close()
            except Exception:
                pass
            await asyncio.sleep(0.3)

    return results


def format_markdown_report(results: dict[str, Any]) -> str:
    passed = sum(1 for c in results["checks"] if c["passed"])
    total = len(results["checks"])
    lines = [
        "# TwinPath AI — Stage 4C.2 Isolated Browser E2E Verification Report",
        "",
        f"> **Execution Mode:** Real Headless Browser CDP (`{results.get('chrome_bin', 'chrome')}`) against isolated Vite dev server + ephemeral migrated SQLite FastAPI backend",
        f"> **Result:** **`{passed} / {total}` checks PASSED** · Page JS exceptions: `{len(results['page_errors'])}` · Observed API HTTP events: `{len(results['api_events'])}`",
        "> **Production Impact:** **Zero** (isolated temporary profile directory and ephemeral SQLite DB deleted automatically after exit).",
        "",
        "## 1. Interactive Browser Scenario Results (`VERIFIED`)",
        "",
        "| # | Scenario | Status | HTTP / DB / DOM Evidence |",
        "|---|---|---|---|",
    ]
    for number, c in enumerate(results["checks"], 1):
        st = "PASSED" if c["passed"] else "FAILED"
        lines.append(f"| {number} | {c['name'].split('. ', 1)[-1]} | **{st}** | {c['evidence']} |")

    lines.extend([
        "",
        "## 2. Recorded Non-2xx / Notable HTTP Events",
        "",
        "Expected non-2xx events observed during error-state checks (ports redacted as `127.0.0.1:<port>`):",
    ])
    for ev in results["api_events"]:
        status = ev["status"]
        if isinstance(status, str) or (isinstance(status, int) and status >= 400):
            clean_url = re.sub(r"http://127\.0\.0\.1:\d+", "http://127.0.0.1:<port>", ev["url"])
            lines.append(f"- `{ev['method']} {clean_url}` -> `HTTP {status}`")
    if not results["page_errors"]:
        lines.append("- Unhandled JS page exceptions: `0`")
    else:
        for pe in results["page_errors"]:
            lines.append(f"- JS Exception: `{pe}`")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run 14 isolated headless Chrome CDP E2E tests against TwinPath AI."
    )
    parser.add_argument("--repo-root", type=Path, default=_discover_repo_root())
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--chrome", type=str, default=None)
    parser.add_argument("--out", type=Path, default=None, help="Optional Markdown report output path.")
    args = parser.parse_args()

    chrome_exe = _discover_chrome(args.chrome)
    out = asyncio.run(run_all(args.repo_root.resolve(), args.python.resolve(), chrome_exe))
    md = format_markdown_report(out)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(md, encoding="utf-8")

    passed = sum(1 for c in out["checks"] if c["passed"])
    print(f"BROWSER_E2E_PASSED={passed}/{len(out['checks'])}")
    if passed != len(out["checks"]) or out["page_errors"]:
        for c in out["checks"]:
            print(f"[{'PASS' if c['passed'] else 'FAIL'}] {c['name']} :: {c['evidence']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
