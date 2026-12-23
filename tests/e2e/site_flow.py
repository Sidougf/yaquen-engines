"""End-to-end: built site + real API in one process, driven by Chromium. Run: python tests/e2e/site_flow.py

Serves sites/_build/<engine> on :8701 and the API on :8702 (in-memory store, outbox mailer), then walks the trial
for the PDF site (Arabic) and the Office site (French) and the PII site (English).
"""

import functools
import http.server
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from pdf_fixtures import broken_visual_pdf  # noqa: E402

from api.main import create_app  # noqa: E402
from yq_platform.config import Config  # noqa: E402
from yq_platform.mail import OutboxMailer  # noqa: E402
from yq_platform.store import MemoryStore  # noqa: E402

SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sites" / "_build" / "_shots"


def main() -> None:
    cfg_path = ROOT / "sites" / "config.json"
    original = cfg_path.read_text()
    cfg = json.loads(original)
    cfg["api_url"] = "http://127.0.0.1:8702"
    cfg_path.write_text(json.dumps(cfg))
    try:
        subprocess.run([sys.executable, str(ROOT / "tools" / "build_sites.py")], check=True)
    finally:
        cfg_path.write_text(original)
    out = OutboxMailer()
    conf = Config(env="test", max_upload_bytes=10 * 1024 * 1024, allowed_origins=("http://127.0.0.1:8701",),
                  token_secret=b"e" * 40, licence_public_key="", licence_signing_key="", gas_url="", gas_secret="",
                  resend_api_key="", sender_email="", paddle_webhook_secret="", paddle_api_key="",
                  paddle_api_base="https://sandbox-api.paddle.com", pii_upstream_url="")
    server = uvicorn.Server(uvicorn.Config(create_app(conf, MemoryStore(), out), host="127.0.0.1", port=8702, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    from playwright.sync_api import sync_playwright

    tmp = SHOTS
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "in.pdf").write_bytes(broken_visual_pdf())
    import docx

    d = docx.Document()
    d.add_paragraph("نص مترجم")
    d.save(tmp / "in.docx")
    time.sleep(1)

    def serve(engine: str) -> http.server.ThreadingHTTPServer:
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "sites" / "_build" / engine))
        h.log_message = lambda *a, **k: None  # type: ignore[method-assign]
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 8701), h)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    def code() -> str:
        return next(w for w in out.sent[-1][2].split() if w.isdigit() and len(w) == 6)

    with sync_playwright() as p:
        import os

        exe = os.environ.get("CHROMIUM_PATH")
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        for engine, path, upload, check in (("pdf", "/", "in.pdf", "accessible.pdf"), ("office", "/fr/", "in.docx", "rtl-in.docx"),
                                            ("pii", "/en/", None, None)):
            srv = serve(engine)
            pg = b.new_page()
            errors: list[str] = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:8701{path}")
            pg.fill("#email", f"tester-{engine}@example.com")
            pg.click("#step-email button")
            pg.wait_for_selector("#step-code:not(.hidden)")
            pg.fill("#code", code())
            pg.click("#step-code button")
            pg.wait_for_selector("#step-use:not(.hidden)")
            if upload:
                pg.set_input_files("#file", str(tmp / upload))
                with pg.expect_download() as dl:
                    pg.click("#step-use button")
                name = dl.value.suggested_filename
                data = Path(dl.value.path()).read_bytes()
                assert name.endswith(check.split("-")[-1]) or name == check, name
                assert len(data) > 1000, len(data)
            else:
                pg.fill("#text", "Call +213 661 234 567 or mail a@b.dz")
                pg.click("#step-use button")
                pg.wait_for_selector("#result:not(.hidden)")
                assert pg.inner_text("#result") == "Call [PHONE_1] or mail [EMAIL_1]", pg.inner_text("#result")
                with pg.expect_download() as dl:
                    pg.click("#getkey")
                keyfile = tmp / "key.txt"
                keyfile.write_bytes(Path(dl.value.path()).read_bytes())
                pg.fill("#answer", "I called [PHONE_1].")
                pg.click("#restore button[type=submit]")
                pg.wait_for_selector("#restored:not(.hidden)")
                assert pg.inner_text("#restored") == "I called +213 661 234 567."
                # a document, then a later visit with only the key file
                pg.fill("#text", "")
                (tmp / "in.txt").write_text("mail c@d.dz")
                pg.set_input_files("#file", str(tmp / "in.txt"))
                with pg.expect_download() as dl:
                    pg.click("#step-use button")
                assert Path(dl.value.path()).read_text() == "mail [EMAIL_1]"
                pg.reload()
                pg.set_input_files("#keyfile", str(keyfile))
                pg.fill("#answer", "Write to [EMAIL_1]")
                pg.click("#restore button[type=submit]")
                pg.wait_for_selector("#restored:not(.hidden)")
                assert pg.inner_text("#restored") == "Write to a@b.dz"
            pg.wait_for_function("document.getElementById('status').textContent.length > 0")
            status = pg.inner_text("#status")
            pg.screenshot(path=str(tmp / f"{engine}.png"), full_page=True)
            assert not errors, errors
            print(f"{engine}{path}: OK, status: {status}")
            srv.shutdown()
            srv.server_close()
            pg.close()
        b.close()
    server.should_exit = True


if __name__ == "__main__":
    main()
