"""HTTP API for the four engines. One process, engines loaded on first use.

Access to an engine call: a licence key (header X-Licence-Key) that covers the engine, or a trial session
(header X-Session, from /v1/auth/verify) with places left. Documents are processed in memory and never logged or stored.
Uploaded files are opened only inside a separate process with a memory and time limit (yq_platform/sandbox.py), and a
use is counted only when the engine delivers.
"""


import base64
import hashlib
import json
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from yq_platform import __version__, accounts, billing, licence, logsafe, sandbox, tokens
from yq_platform.config import ENGINES, Config, load
from yq_platform.limits import BodyCap, LocalLimiter, client_ip, read_capped
from yq_platform.mail import Mailer, OutboxMailer, ResendMailer
from yq_platform.store import GasStore, MemoryStore, PlanOver, Revoked, Store, StoreError, TrialOver

log = logging.getLogger("yq.app")
TRIAL_PDF_PAGES = 30
HOUR, DAY = 3600, 86400
# Email codes. The first two and the daily cap live in the store, so a restart does not reset them.
MAILS_PER_INBOX_H, MAILS_PER_DAY, MAILS_PER_IP_H = 3, 80, 10  # the free mail plan sends 100 a day; 20 stay for licences
TRIES_PER_CODE, TRIES_PER_INBOX_H, TRIES_PER_IP_H = 5, 10, 30
CHECKS_PER_IP_H, OPEN_CALLS_PER_IP_H = 10, 120
TRIALS_PER_IP_D = 12  # new addresses do not give one network endless trials; a shared office or campus still fits
FAILS_TRIAL_H, FAILS_LICENCE_H = 20, 200
INLINE_TEXT = 20_000  # longer texts are masked in the limited process
STATUS = {"trial_too_many_pages": 413, "not_a_zip": 415, "not_ooxml": 415, "unknown_office_type": 415, "unsupported_type": 415}

DOCX_MT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEDIA = {
    "docx": DOCX_MT,
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
}


@dataclass(frozen=True)
class Who:
    """Who is calling an engine: a licence or a trial session. Checked before the file is read."""

    engine: str
    lic: licence.Licence | None = None
    trial: accounts.Session | None = None
    net: str = ""  # caller's address, for engines whose trial is also capped per network

    @property
    def fail_key(self) -> str:
        return "fail:" + (self.lic.lid if self.lic else self.trial.subject if self.trial else "")


class Ctx:
    def __init__(self, cfg: Config, store: Store, mailer: Mailer) -> None:
        self.cfg = cfg
        self.store = store
        self.mailer = mailer


def _err(status: int, code: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, **extra})


def _slow_down(wait: int) -> HTTPException:
    return HTTPException(status_code=429, detail={"error": "too_many_requests", "retry_after": wait}, headers={"Retry-After": str(wait)})


def create_app(cfg: Config | None = None, store: Store | None = None, mailer: Mailer | None = None) -> FastAPI:
    cfg = cfg or load()
    # In prod, load() has already refused a missing GAS_URL or RESEND_API_KEY: the stand-ins are for dev, test, onprem.
    if store is None:
        store = GasStore(cfg.gas_url, cfg.gas_secret) if cfg.gas_url else MemoryStore()
    if mailer is None:
        mailer = ResendMailer(cfg.resend_api_key, cfg.sender_email) if cfg.resend_api_key else OutboxMailer()
    ctx = Ctx(cfg, store, mailer)
    logsafe.setup()
    app = FastAPI(title="Yaquen RTL engines", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx
    local = LocalLimiter()
    app.add_middleware(BodyCap, max_upload=cfg.max_upload_bytes)
    if cfg.allowed_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=list(cfg.allowed_origins), allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-Session", "X-Licence-Key", "X-Device"], expose_headers=["X-Yq-Report", "Retry-After"],
        )
    app.add_middleware(logsafe.RequestLog)

    @app.exception_handler(HTTPException)
    async def http_error(_req: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, dict) else {"error": "http_" + str(exc.status_code)}
        return JSONResponse(detail, status_code=exc.status_code, headers={**(exc.headers or {}), "Cache-Control": "no-store"})

    @app.exception_handler(StoreError)
    async def store_down(_req: Request, _exc: StoreError) -> JSONResponse:
        log.error("store_unavailable")
        return JSONResponse({"error": "store_unavailable"}, status_code=503, headers={"Cache-Control": "no-store"})

    @app.exception_handler(Exception)
    async def any_error(_req: Request, _exc: Exception) -> JSONResponse:
        log.error("internal_error")  # never the exception text: it can quote the document
        return JSONResponse({"error": "internal"}, status_code=500)

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse(
            {"ok": True, "service": "yaquen-engines", "version": __version__}, headers={"Cache-Control": "no-store"},
        )

    def limit_ip(request: Request, what: str, max_: int) -> None:
        wait = local.hit(f"{what}:{client_ip(request, cfg.client_ip_header)}", max_, HOUR)
        if wait:
            raise _slow_down(wait)

    # ── accounts ────────────────────────────────────────────────────────────────────────────────────────────────
    class StartBody(BaseModel):
        email: str = Field(max_length=254)
        lang: str = "en"

    class VerifyBody(BaseModel):
        challenge: str = Field(max_length=2000)
        code: str = Field(max_length=12)
        device: str = Field(max_length=64)

    @app.post("/v1/auth/start")
    def auth_start(body: StartBody, request: Request) -> dict[str, str]:
        if cfg.env == "onprem":
            raise _err(503, "trial_not_available")
        limit_ip(request, "start", MAILS_PER_IP_H)
        try:
            inbox = tokens.keyed_hash(cfg.token_secret, "email", accounts.mailbox(body.email))
        except accounts.AuthError as e:
            raise _err(400, str(e)) from None
        wait = ctx.store.hit([(f"mail:{inbox}", MAILS_PER_INBOX_H, HOUR), ("mail:all", MAILS_PER_DAY, DAY)])
        if wait:
            raise _slow_down(wait)
        try:
            return {"challenge": accounts.start(cfg.token_secret, ctx.mailer, body.email, body.lang)}
        except (OSError, RuntimeError):
            log.error("mail_failed")
            raise _err(503, "mail_failed") from None

    @app.post("/v1/auth/verify")
    def auth_verify(body: VerifyBody, request: Request) -> dict[str, str]:
        limit_ip(request, "verify", TRIES_PER_IP_H)
        try:
            cid, inbox = accounts.challenge_info(cfg.token_secret, body.challenge)
            # Every try counts before the code is compared, so parallel guesses cannot slip through.
            wait = ctx.store.hit([(f"try:{cid}", TRIES_PER_CODE, HOUR), (f"tries:{inbox}", TRIES_PER_INBOX_H, HOUR)])
            if wait:
                raise _slow_down(wait)
            return {"session": accounts.finish(cfg.token_secret, body.challenge, body.code, body.device)}
        except accounts.AuthError as e:
            raise _err(400, str(e)) from None

    # ── access: licence or trial ────────────────────────────────────────────────────────────────────────────────
    def read_licence(key: str) -> licence.Licence:
        if not cfg.licence_public_key:
            raise _err(503, "licences_not_configured")
        try:
            return licence.verify(cfg.licence_public_key, key)
        except licence.LicenceError as e:
            raise _err(401, "licence_" + str(e)) from None

    def admit(engine: str, session: str | None, key: str | None, request: Request | None = None) -> Who:
        """Checks the signature of the licence or session. Costs nothing and calls nobody."""
        if key:
            lic = read_licence(key)
            if not lic.covers(engine):
                raise _err(403, "licence_other_engine")
            who = Who(engine, lic=lic)
        elif session:
            try:
                who = Who(engine, trial=accounts.session(cfg.token_secret, session),
                          net=f"trial:{engine}:{client_ip(request, cfg.client_ip_header)}" if request else "")
            except accounts.AuthError as e:
                raise _err(401, "session_" + str(e)) from None
        else:
            raise _err(401, "session_or_licence_required")
        wait = local.full(who.fail_key, FAILS_LICENCE_H if who.lic else FAILS_TRIAL_H)
        if not wait and who.net:
            wait = local.full(who.net, TRIALS_PER_IP_D)
        if wait:
            raise _slow_down(wait)
        return who

    def charge(who: Who, units: int) -> int:
        """Counts ``units`` on a licence's plan (0: only checks that it is not revoked). Returns the units left, -1 if unlimited."""
        lic = who.lic
        assert lic is not None  # noqa: S101
        max_ = billing.quota(who.engine, lic.plan, lic.qty)
        if max_ is None:  # a hand-made licence (engine "*", or a plan this engine does not sell) is not counted
            max_ = 0
        if cfg.env == "onprem" and max_:
            raise _err(403, "licence_not_for_onprem")  # counted plans are for the hosted service
        try:
            used = ctx.store.charge(lic.lid, billing.revocation_keys(lic), units, max_)
        except Revoked:
            raise _err(403, "licence_revoked") from None
        except PlanOver as e:
            raise _err(402, "plan_used_up", used=e.used, max=e.max) from None
        return max_ - used if max_ else -1

    def metered(who: Who, doc_hash: str, work: Callable[[], Any], units: Callable[[Any], int] | None = None) -> tuple[Any, dict[str, Any]]:
        """Runs ``work`` and counts one use. A failure costs the user nothing. ``units`` counts from the result."""
        use = secrets.token_hex(8)
        first = 0 if units else 1
        taken = None
        left = 0
        if who.lic:
            left = charge(who, first)
        else:
            assert who.trial is not None  # noqa: S101
            try:
                taken = ctx.store.take(who.engine, who.trial.subject, who.trial.device, doc_hash, use)
            except TrialOver as e:
                raise _err(402, "trial_over", used=e.used, max=e.max) from None
        try:
            result = work()
        except BaseException as e:
            local.hit(who.fail_key, 10**9, HOUR)
            try:
                if who.lic and first:
                    charge_back(who.lic)
                elif taken and taken.counted and who.trial:
                    ctx.store.void(who.engine, who.trial.subject, use)
            except StoreError:
                log.error("refund_failed")
            if isinstance(e, sandbox.JobError):
                raise _err(STATUS.get(e.code, 422), e.code, **({"max_pages": TRIAL_PDF_PAGES} if e.code == "trial_too_many_pages" else {})) from None
            if isinstance(e, sandbox.Busy):
                raise _err(503, "busy") from None
            raise
        if who.lic:
            if units:
                left = charge(who, units(result))
            return result, {"mode": "licence", "plan": who.lic.plan, "left": left}
        assert taken is not None and who.trial is not None  # noqa: S101
        if who.net and taken.counted:
            local.hit(who.net, 10**9, DAY)
        ticket = tokens.sign(cfg.token_secret, "give", {"e": who.engine, "s": who.trial.subject, "id": use}, 1800)
        return result, {"mode": "trial", "used": taken.used, "max": taken.max, "left": taken.left, "counted": taken.counted, "ticket": ticket}

    def charge_back(lic: licence.Licence) -> None:
        ctx.store.charge(lic.lid, [], -1, 0)

    def file_response(data: bytes, media: str, name: str, report: dict[str, Any]) -> Response:
        rep = base64.urlsafe_b64encode(json.dumps(report, ensure_ascii=False).encode()).decode()
        return Response(
            data, media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Yq-Report": rep,
                     "Cache-Control": "no-store"},
        )

    class GiveBody(BaseModel):
        ticket: str = Field(max_length=2000)

    @app.post("/v1/trial/give-back")
    def give_back(body: GiveBody, request: Request) -> dict[str, bool]:
        limit_ip(request, "open", OPEN_CALLS_PER_IP_H)
        try:
            t = tokens.verify(cfg.token_secret, "give", body.ticket)
        except tokens.TokenError as e:
            raise _err(400, str(e)) from None
        return {"ok": ctx.store.give_back(t["e"], t["s"], t["id"])}

    Sess = Annotated[str | None, Header(alias="X-Session")]
    Key = Annotated[str | None, Header(alias="X-Licence-Key")]

    # ── Office Mirror ───────────────────────────────────────────────────────────────────────────────────────────
    @app.post("/v1/office/mirror")
    async def office_mirror(
        request: Request,
        file: Annotated[UploadFile, File()],
        scope: Annotated[str, Form()] = "auto",
        lang: Annotated[str, Form()] = "auto",
        x_session: Sess = None, x_licence_key: Key = None,
    ) -> Response:
        from api.jobs import office_mirror as job

        who = admit("office", x_session, x_licence_key, request)
        data = await read_capped(file, cfg.max_upload_bytes)
        if scope not in ("auto", "all") or lang not in ("auto", "ar-SA", "ar-DZ", "ar-MA", "ar-TN", "ar-EG", "fa-IR", "ur-PK", "he-IL"):
            raise _err(400, "bad_option")
        (out, kind, stats), acc = await run_in_threadpool(
            metered, who, hashlib.sha256(data).hexdigest(), lambda: sandbox.run(job, data, scope, lang))
        return file_response(out, MEDIA[kind], f"mirrored.{kind}", {"access": acc, "stats": stats})

    # ── PII Shield ──────────────────────────────────────────────────────────────────────────────────────────────
    class MaskBody(BaseModel):
        text: str = Field(max_length=2_000_000)
        kinds: list[str] | None = None

    class UnmaskBody(BaseModel):
        text: str = Field(max_length=2_000_000)
        vault: str = Field(max_length=4_000_000)

    @app.post("/v1/pii/mask")
    def pii_mask(body: MaskBody, x_session: Sess = None, x_licence_key: Key = None) -> dict[str, Any]:
        from engines.pii import mask, seal

        who = admit("pii", x_session, x_licence_key)
        kinds = set(body.kinds) if body.kinds else None

        def work() -> Any:
            if len(body.text) <= INLINE_TEXT:
                return mask(body.text, kinds)
            from api.jobs import pii_mask_text

            return sandbox.run(pii_mask_text, body.text, kinds)

        m, acc = metered(who, "", work)
        return {"text": m.text, "counts": m.counts(), "vault": seal(cfg.token_secret, m.mapping), "access": acc}

    @app.post("/v1/pii/unmask")
    def pii_unmask(body: UnmaskBody, request: Request) -> dict[str, str]:
        """Open to anyone who holds the vault: only the person who masked the text has it."""
        from engines.pii import open_vault, unmask
        from engines.pii.shield import VaultError

        limit_ip(request, "open", OPEN_CALLS_PER_IP_H)

        try:
            mapping = open_vault(cfg.token_secret, body.vault)
        except VaultError as e:
            raise _err(400, "vault_" + str(e)) from None
        return {"text": unmask(body.text, mapping)}

    @app.post("/v1/pii/mask-file")
    async def pii_mask_file(
        file: Annotated[UploadFile, File()], x_session: Sess = None, x_licence_key: Key = None,
    ) -> dict[str, Any]:
        """JSON, not a bare file: the vault can be larger than any proxy allows in a header."""
        from api.jobs import pii_mask_file as job
        from engines.pii import seal

        who = admit("pii", x_session, x_licence_key)
        data = await read_capped(file, cfg.max_upload_bytes)
        (out, ext, m), acc = await run_in_threadpool(
            metered, who, hashlib.sha256(data).hexdigest(), lambda: sandbox.run(job, data))
        return {"file": base64.b64encode(out).decode(), "name": f"masked.{ext}",
                "media": DOCX_MT if ext == "docx" else "text/plain; charset=utf-8",
                "counts": m.counts(), "vault": seal(cfg.token_secret, m.mapping), "access": acc}

    @app.post("/v1/pii/gateway")
    async def pii_gateway(request: Request, x_licence_key: Key = None, authorization: Annotated[str | None, Header()] = None) -> JSONResponse:
        from engines.pii.gateway import forward

        if not cfg.pii_upstream_url:
            raise _err(503, "gateway_not_configured")
        who = admit("pii", None, x_licence_key)  # gateway mode needs a licence
        raw = await request.body()
        if len(raw) > cfg.max_upload_bytes:
            raise _err(413, "too_large", max_bytes=cfg.max_upload_bytes)
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
                raise ValueError
        except ValueError:
            raise _err(400, "bad_request") from None
        try:
            (reply, counts), _acc = await run_in_threadpool(
                metered, who, "", lambda: forward(payload, cfg.pii_upstream_url, authorization))
        except (OSError, ValueError):
            raise _err(502, "provider_failed") from None
        return JSONResponse(reply, headers={"X-Yq-Masked": json.dumps(counts)})

    # ── PDF-RTL Access ──────────────────────────────────────────────────────────────────────────────────────────
    @app.post("/v1/pdf/remediate")
    async def pdf_remediate(
        request: Request,
        file: Annotated[UploadFile, File()],
        output: Annotated[str, Form()] = "pdf",
        title: Annotated[str, Form()] = "",
        alt: Annotated[str, Form()] = "{}",
        x_session: Sess = None, x_licence_key: Key = None,
    ) -> Response:
        from api.jobs import pdf_remediate as job
        from engines.pdf.check import verapdf

        who = admit("pdf", x_session, x_licence_key, request)
        data = await read_capped(file, cfg.max_upload_bytes)
        if output not in ("pdf", "docx", "epub") or len(title) > 300:
            raise _err(400, "bad_option")
        try:
            alt_map = json.loads(alt)
            if not isinstance(alt_map, dict) or not all(isinstance(v, str) for v in alt_map.values()):
                raise ValueError
        except ValueError:
            raise _err(400, "bad_alt") from None
        if data[:5] != b"%PDF-":
            raise _err(415, "not_a_pdf")
        max_pages = 0 if who.lic else TRIAL_PDF_PAGES
        (out, rep, checks), acc = await run_in_threadpool(
            metered, who, hashlib.sha256(data).hexdigest(),
            lambda: sandbox.run(job, data, output, title or None, alt_map, max_pages),
            lambda r: r[1]["pages"])  # plans are sold in pages
        report: dict[str, Any] = {"access": acc, "report": rep}
        if checks is not None:
            report["checks"] = (await run_in_threadpool(verapdf, out, checks)).__dict__
        return file_response(out, MEDIA[output], f"accessible.{output}", report)

    @app.post("/v1/pdf/check")
    async def pdf_check(request: Request, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
        from api.jobs import pdf_check as job
        from engines.pdf.check import verapdf

        limit_ip(request, "check", CHECKS_PER_IP_H)

        data = await read_capped(file, cfg.max_upload_bytes)
        if data[:5] != b"%PDF-":
            raise _err(415, "not_a_pdf")
        try:
            checks = await run_in_threadpool(sandbox.run, job, data)
        except sandbox.JobError as e:
            raise _err(422, e.code) from None
        except sandbox.Busy:
            raise _err(503, "busy") from None
        return (await run_in_threadpool(verapdf, data, checks)).__dict__

    # ── RTL Receipt ─────────────────────────────────────────────────────────────────────────────────────────────
    class ReceiptItem(BaseModel):
        type: str
        text: str | None = Field(default=None, max_length=500)
        label: str | None = Field(default=None, max_length=200)
        value: str | None = Field(default=None, max_length=200)
        size: int = Field(default=24, ge=10, le=72)
        align: str = "start"
        bold: bool = False
        data: str | None = Field(default=None, max_length=1000)
        dots: int = Field(default=24, ge=1, le=400)

    class Zatca(BaseModel):
        seller: str = Field(max_length=200)
        vat_number: str = Field(max_length=15)
        timestamp: datetime
        total: str
        vat_total: str

    class ReceiptBody(BaseModel):
        items: list[ReceiptItem] = Field(max_length=200)
        width: int = Field(default=576, ge=200, le=1280)
        direction: str = "rtl"
        digits: str = "keep"
        output: str = "escpos"
        zatca: Zatca | None = None
        lang: str = "ar"

    @app.post("/v1/receipt/render")
    def receipt_render(body: ReceiptBody, x_session: Sess = None, x_licence_key: Key = None) -> Response:
        from engines.bidi import uax9
        from engines.receipt import QR, Feed, Pair, Receipt, Rule, Text, codepage, escpos, render, zatca, zpl
        from engines.receipt.raster import to_png

        if body.direction not in ("rtl", "ltr", "auto") or body.digits not in ("keep", "latin", "arabic", "persian"):
            raise _err(400, "bad_option")
        if body.output not in ("escpos", "zpl", "png", "cp864"):
            raise _err(400, "bad_option")
        who = admit("receipt", x_session, x_licence_key)
        items: list[Any] = []
        for it in body.items:
            if it.type == "text" and it.text is not None and it.align in ("start", "center", "end"):
                items.append(Text(it.text, it.size, it.align, it.bold))  # type: ignore[arg-type]
            elif it.type == "pair" and it.label is not None and it.value is not None:
                items.append(Pair(it.label, it.value, it.size, it.bold))
            elif it.type == "rule":
                items.append(Rule())
            elif it.type == "feed":
                items.append(Feed(it.dots))
            elif it.type == "qr" and it.data:
                items.append(QR(it.data))
            else:
                raise _err(400, "bad_item")
        if body.zatca:
            try:
                items.append(QR(zatca.tlv_base64(body.zatca.seller, body.zatca.vat_number, body.zatca.timestamp,
                                                 body.zatca.total, body.zatca.vat_total)))
            except zatca.ZatcaError as e:
                raise _err(400, "zatca_" + str(e)) from None
        if who.trial:
            items.append(Text("TRIAL", 18, "center"))
        direction = {"rtl": uax9.RTL, "ltr": uax9.LTR, "auto": uax9.AUTO}[body.direction]
        if body.output == "cp864":
            lines = [i.text if isinstance(i, Text) else f"{i.label}  {i.value}" for i in items if isinstance(i, (Text, Pair))]
            data, _acc = metered(who, "", lambda: codepage.document(lines, direction))
            return Response(data, media_type="application/octet-stream")
        try:
            bm, _acc = metered(who, "", lambda: render(Receipt(items, body.width, direction, body.digits, lang=body.lang)))
        except ValueError as e:
            raise _err(400, str(e) if str(e) in ("qr_too_wide", "receipt_too_long") else "bad_receipt") from None
        if body.output == "png":
            return Response(to_png(bm), media_type="image/png", headers={"Cache-Control": "no-store"})
        if body.output == "zpl":
            return Response(zpl.label(bm), media_type="application/octet-stream")
        return Response(escpos.document(bm), media_type="application/octet-stream")

    # ── licences and billing ────────────────────────────────────────────────────────────────────────────────────
    class ActivateBody(BaseModel):
        key: str = Field(max_length=4000)
        device: str = Field(max_length=64, pattern=r"^[A-Za-z0-9_-]{16,64}$")

    @app.get("/v1/licence/public-key")
    def licence_public_key() -> dict[str, str]:
        """The public key SDKs embed for offline checks (public by design)."""
        if not cfg.licence_public_key:
            raise _err(503, "licences_not_configured")
        return {"alg": "Ed25519", "key": cfg.licence_public_key}

    @app.post("/v1/licence/activate")
    def licence_activate(body: ActivateBody, request: Request) -> dict[str, Any]:
        """Bind a licence to one device for offline use (the SDK keeps the returned token)."""
        limit_ip(request, "open", OPEN_CALLS_PER_IP_H)
        if not cfg.licence_signing_key:
            raise _err(503, "licences_not_configured")
        lic = read_licence(body.key)
        if lic.dev:
            raise _err(400, "licence_already_bound")
        dev = tokens.keyed_hash(cfg.token_secret, "device", body.device)
        max_ = billing.device_limit(lic.plan, lic.qty)
        try:
            ok = ctx.store.activate(lic.lid, billing.revocation_keys(lic), dev, max_)
        except Revoked:
            raise _err(403, "licence_revoked") from None
        if not ok:
            raise _err(403, "too_many_devices", max=max_)
        payload: dict[str, Any] = {"lid": lic.lid, "eng": lic.engine, "plan": lic.plan, "qty": lic.qty, "sub": lic.sub,
                                   "iat": lic.iat, "exp": lic.exp, "dev": dev}
        if lic.ref:
            payload["ref"] = lic.ref
        return {"token": licence.issue(cfg.licence_signing_key, payload), "device": dev, "exp": lic.exp}

    @app.post("/v1/billing/paddle-webhook")
    async def paddle_webhook(request: Request, paddle_signature: Annotated[str | None, Header()] = None) -> dict[str, bool]:
        raw = await request.body()
        if not cfg.paddle_webhook_secret or not cfg.licence_signing_key:
            raise _err(503, "billing_not_configured")
        try:
            billing.verify_signature(cfg.paddle_webhook_secret, paddle_signature or "", raw)
            event = json.loads(raw)
            await run_in_threadpool(
                billing.handle, event, ctx.store, ctx.mailer, cfg.licence_signing_key, cfg.token_secret,
                lambda cid: billing.customer_email(cfg.paddle_api_base, cfg.paddle_api_key, cid),
            )
        except billing.WebhookError as e:
            log.error("webhook_refused %s", e)  # one of our own codes
            raise _err(400, str(e)) from None
        except billing.RetryLater as e:
            log.error("webhook_retry %s", e)
            raise _err(503, "try_again") from None
        return {"ok": True}

    closed = tuple(f"/v1/{e}/" for e in ENGINES if e not in cfg.engines)
    if closed:
        app.router.routes[:] = [r for r in app.router.routes if not getattr(r, "path", "").startswith(closed)]
    return app


def app_factory() -> FastAPI:
    app = create_app()
    sandbox.warm()
    return app
