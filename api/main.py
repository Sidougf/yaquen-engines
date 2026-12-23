"""HTTP API for the four engines. One process, engines loaded on first use.

Access to an engine call: a licence key (header X-Licence-Key) that covers the engine, or a trial session
(header X-Session, from /v1/auth/verify) with places left. Documents are processed in memory and never logged or stored.
"""


import base64
import hashlib
import json
import logging
import secrets
from datetime import datetime
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from yq_platform import __version__, accounts, billing, licence, logsafe, tokens
from yq_platform.config import Config, load
from yq_platform.limits import check_length_header, read_capped
from yq_platform.mail import BrevoMailer, Mailer, OutboxMailer
from yq_platform.store import GasStore, MemoryStore, Store, TrialOver

log = logging.getLogger("yq.app")
TRIAL_PDF_PAGES = 30

DOCX_MT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEDIA = {
    "docx": DOCX_MT,
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
}


class Ctx:
    def __init__(self, cfg: Config, store: Store, mailer: Mailer) -> None:
        self.cfg = cfg
        self.store = store
        self.mailer = mailer


def _err(status: int, code: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, **extra})


def create_app(cfg: Config | None = None, store: Store | None = None, mailer: Mailer | None = None) -> FastAPI:
    cfg = cfg or load()
    if store is None:
        store = GasStore(cfg.gas_url, cfg.gas_secret) if cfg.gas_url else MemoryStore()
    if mailer is None:
        mailer = BrevoMailer(cfg.brevo_api_key, cfg.sender_email) if cfg.brevo_api_key else OutboxMailer()
    ctx = Ctx(cfg, store, mailer)
    logsafe.setup()
    app = FastAPI(title="Yaquen RTL engines", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx
    if cfg.allowed_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=list(cfg.allowed_origins), allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-Session", "X-Licence-Key", "X-Device"], expose_headers=["X-Yq-Report"],
        )
    app.add_middleware(logsafe.RequestLog)

    @app.exception_handler(HTTPException)
    async def http_error(_req: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, dict) else {"error": "http_" + str(exc.status_code)}
        return JSONResponse(detail, status_code=exc.status_code, headers={"Cache-Control": "no-store"})

    @app.exception_handler(Exception)
    async def any_error(_req: Request, _exc: Exception) -> JSONResponse:
        log.error("internal_error")  # never the exception text: it can quote the document
        return JSONResponse({"error": "internal"}, status_code=500)

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse(
            {"ok": True, "service": "yaquen-engines", "version": __version__}, headers={"Cache-Control": "no-store"},
        )

    # ── accounts ────────────────────────────────────────────────────────────────────────────────────────────────
    class StartBody(BaseModel):
        email: str = Field(max_length=254)
        lang: str = "en"

    class VerifyBody(BaseModel):
        challenge: str = Field(max_length=2000)
        code: str = Field(max_length=12)
        device: str = Field(max_length=64)

    @app.post("/v1/auth/start")
    def auth_start(body: StartBody) -> dict[str, str]:
        try:
            ch = accounts.start(cfg.token_secret, ctx.mailer, body.email, body.lang)
        except accounts.AuthError as e:
            raise _err(400, str(e)) from None
        return {"challenge": ch}

    @app.post("/v1/auth/verify")
    def auth_verify(body: VerifyBody) -> dict[str, str]:
        try:
            return {"session": accounts.finish(cfg.token_secret, body.challenge, body.code, body.device)}
        except accounts.AuthError as e:
            raise _err(400, str(e)) from None

    # ── access: licence or trial ────────────────────────────────────────────────────────────────────────────────
    def access(engine: str, session: str | None, key: str | None, doc_hash: str) -> dict[str, Any]:
        if key:
            if not cfg.licence_public_key:
                raise _err(503, "licences_not_configured")
            try:
                lic = licence.verify(cfg.licence_public_key, key)
            except licence.LicenceError as e:
                raise _err(401, "licence_" + str(e)) from None
            if not lic.covers(engine):
                raise _err(403, "licence_other_engine")
            if ctx.store.revoked(lic.lid):
                raise _err(403, "licence_revoked")
            return {"mode": "licence", "plan": lic.plan}
        if not session:
            raise _err(401, "session_or_licence_required")
        try:
            s = accounts.session(cfg.token_secret, session)
        except accounts.AuthError as e:
            raise _err(401, "session_" + str(e)) from None
        try:
            t = ctx.store.take(engine, s.subject, s.device, doc_hash)
        except TrialOver as e:
            raise _err(402, "trial_over", used=e.used, max=e.max) from None
        ticket = tokens.sign(cfg.token_secret, "give", {"e": engine, "s": s.subject, "id": secrets.token_hex(8)}, 1800)
        return {"mode": "trial", "used": t.used, "max": t.max, "left": t.left, "counted": t.counted, "ticket": ticket}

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
    def give_back(body: GiveBody) -> dict[str, bool]:
        try:
            t = tokens.verify(cfg.token_secret, "give", body.ticket)
        except tokens.TokenError as e:
            raise _err(400, str(e)) from None
        return {"ok": ctx.store.give_back(t["e"], t["s"], t["id"])}

    Sess = Annotated[str | None, Header(alias="X-Session")]
    Key = Annotated[str | None, Header(alias="X-Licence-Key")]
    Len = Annotated[str | None, Header(alias="Content-Length")]

    # ── Office Mirror ───────────────────────────────────────────────────────────────────────────────────────────
    @app.post("/v1/office/mirror")
    async def office_mirror(
        file: Annotated[UploadFile, File()],
        scope: Annotated[str, Form()] = "auto",
        lang: Annotated[str, Form()] = "ar-SA",
        x_session: Sess = None, x_licence_key: Key = None, content_length: Len = None,
    ) -> Response:
        from engines import office

        check_length_header(content_length, cfg.max_upload_bytes)
        data = await read_capped(file, cfg.max_upload_bytes)
        if scope not in ("auto", "all") or lang not in ("ar-SA", "ar-DZ", "ar-MA", "ar-TN", "ar-EG", "fa-IR", "ur-PK", "he-IL"):
            raise _err(400, "bad_option")
        try:
            kind = office.detect(data)
        except office.OfficeError as e:
            raise _err(415, str(e)) from None
        acc = access("office", x_session, x_licence_key, hashlib.sha256(data).hexdigest())
        try:
            out, kind, stats = office.mirror(data, scope, lang)
        except office.OfficeError as e:
            raise _err(422, str(e)) from None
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

        acc = access("pii", x_session, x_licence_key, "")
        m = mask(body.text, set(body.kinds) if body.kinds else None)
        return {"text": m.text, "counts": m.counts(), "vault": seal(cfg.token_secret, m.mapping), "access": acc}

    @app.post("/v1/pii/unmask")
    def pii_unmask(body: UnmaskBody) -> dict[str, str]:
        from engines.pii import open_vault, unmask
        from engines.pii.shield import VaultError

        try:
            mapping = open_vault(cfg.token_secret, body.vault)
        except VaultError as e:
            raise _err(400, "vault_" + str(e)) from None
        return {"text": unmask(body.text, mapping)}

    @app.post("/v1/pii/mask-file")
    async def pii_mask_file(
        file: Annotated[UploadFile, File()], x_session: Sess = None, x_licence_key: Key = None,
        content_length: Len = None,
    ) -> Response:
        from engines.office import detect
        from engines.office.ooxml import OfficeError
        from engines.pii import mask, seal
        from engines.pii.documents import extract_text, mask_docx

        check_length_header(content_length, cfg.max_upload_bytes)
        data = await read_capped(file, cfg.max_upload_bytes)
        acc = access("pii", x_session, x_licence_key, hashlib.sha256(data).hexdigest())
        if data[:5] == b"%PDF-":
            kind = "pdf"
        else:
            try:
                kind = detect(data)
            except OfficeError:
                kind = "txt"
        if kind == "docx":
            out, m = mask_docx(data)
            return file_response(out, DOCX_MT, "masked.docx",
                                 {"access": acc, "counts": m.counts(), "vault": seal(cfg.token_secret, m.mapping)})
        try:
            text = data.decode("utf-8") if kind == "txt" else extract_text(data, kind)
        except (UnicodeDecodeError, ValueError):
            raise _err(415, "unsupported_type") from None
        m = mask(text)
        return file_response(m.text.encode("utf-8"), "text/plain; charset=utf-8", "masked.txt",
                             {"access": acc, "counts": m.counts(), "vault": seal(cfg.token_secret, m.mapping)})

    @app.post("/v1/pii/gateway")
    async def pii_gateway(request: Request, x_licence_key: Key = None, authorization: Annotated[str | None, Header()] = None) -> JSONResponse:
        from engines.pii.gateway import forward

        if not cfg.pii_upstream_url:
            raise _err(503, "gateway_not_configured")
        access("pii", None, x_licence_key, "")  # gateway mode needs a licence
        raw = await request.body()
        if len(raw) > cfg.max_upload_bytes:
            raise _err(413, "too_large", max_bytes=cfg.max_upload_bytes)
        try:
            payload = json.loads(raw)
            reply, counts = forward(payload, cfg.pii_upstream_url, authorization)
        except (ValueError, KeyError):
            raise _err(400, "bad_request") from None
        return JSONResponse(reply, headers={"X-Yq-Masked": json.dumps(counts)})

    # ── PDF-RTL Access ──────────────────────────────────────────────────────────────────────────────────────────
    @app.post("/v1/pdf/remediate")
    async def pdf_remediate(
        file: Annotated[UploadFile, File()],
        output: Annotated[str, Form()] = "pdf",
        title: Annotated[str, Form()] = "",
        alt: Annotated[str, Form()] = "{}",
        x_session: Sess = None, x_licence_key: Key = None, content_length: Len = None,
    ) -> Response:
        from engines.pdf import PdfError, remediate
        from engines.pdf.check import quick, verapdf
        from engines.pdf.exports import to_docx, to_epub

        check_length_header(content_length, cfg.max_upload_bytes)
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
        if not x_licence_key:
            import io

            import pikepdf

            try:
                pages = len(pikepdf.open(io.BytesIO(data)).pages)
            except pikepdf.PdfError:
                raise _err(422, "not_a_pdf") from None
            if pages > TRIAL_PDF_PAGES:
                raise _err(413, "trial_too_many_pages", max_pages=TRIAL_PDF_PAGES)
        acc = access("pdf", x_session, x_licence_key, hashlib.sha256(data).hexdigest())
        try:
            out, rep, blocks = remediate(data, title or None, alt_map)
        except PdfError as e:
            raise _err(422, str(e)) from None
        report: dict[str, Any] = {"access": acc, "report": rep.__dict__}
        if output == "pdf":
            chk = verapdf(out, quick(out))
            report["checks"] = chk.__dict__
            return file_response(out, MEDIA["pdf"], "accessible.pdf", report)
        if output == "docx":
            return file_response(to_docx(blocks, rep.title, rep.lang), MEDIA["docx"], "accessible.docx", report)
        return file_response(to_epub(blocks, rep.title, rep.lang), MEDIA["epub"], "accessible.epub", report)

    @app.post("/v1/pdf/check")
    async def pdf_check(file: Annotated[UploadFile, File()], content_length: Len = None) -> dict[str, Any]:
        from engines.pdf.check import quick, verapdf

        check_length_header(content_length, cfg.max_upload_bytes)
        data = await read_capped(file, cfg.max_upload_bytes)
        if data[:5] != b"%PDF-":
            raise _err(415, "not_a_pdf")
        try:
            return verapdf(data, quick(data)).__dict__
        except Exception:
            raise _err(422, "unreadable_pdf") from None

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
        acc = access("receipt", x_session, x_licence_key, "")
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
        if acc["mode"] == "trial":
            items.append(Text("TRIAL", 18, "center"))
        direction = {"rtl": uax9.RTL, "ltr": uax9.LTR, "auto": uax9.AUTO}[body.direction]
        if body.output == "cp864":
            lines = [i.text if isinstance(i, Text) else f"{i.label}  {i.value}" for i in items if isinstance(i, (Text, Pair))]
            return Response(codepage.document(lines, direction), media_type="application/octet-stream")
        try:
            bm = render(Receipt(items, body.width, direction, body.digits, lang=body.lang))
        except ValueError as e:
            raise _err(400, str(e)) from None
        if body.output == "png":
            return Response(to_png(bm), media_type="image/png", headers={"Cache-Control": "no-store"})
        if body.output == "zpl":
            return Response(zpl.label(bm), media_type="application/octet-stream")
        return Response(escpos.document(bm), media_type="application/octet-stream")

    # ── licences and billing ────────────────────────────────────────────────────────────────────────────────────
    class ActivateBody(BaseModel):
        key: str = Field(max_length=4000)
        device: str = Field(max_length=64)

    @app.get("/v1/licence/public-key")
    def licence_public_key() -> dict[str, str]:
        """The public key SDKs embed for offline checks (public by design)."""
        if not cfg.licence_public_key:
            raise _err(503, "licences_not_configured")
        return {"alg": "Ed25519", "key": cfg.licence_public_key}

    @app.post("/v1/licence/activate")
    def licence_activate(body: ActivateBody) -> dict[str, Any]:
        """Bind a licence to one device for offline use (the SDK keeps the returned token)."""
        if not (cfg.licence_public_key and cfg.licence_signing_key):
            raise _err(503, "licences_not_configured")
        try:
            lic = licence.verify(cfg.licence_public_key, body.key)
        except licence.LicenceError as e:
            raise _err(401, "licence_" + str(e)) from None
        if ctx.store.revoked(lic.lid):
            raise _err(403, "licence_revoked")
        dev = tokens.keyed_hash(cfg.token_secret, "device", body.device)
        bound = licence.issue(cfg.licence_signing_key, {"lid": lic.lid, "eng": lic.engine, "plan": lic.plan,
                                                        "sub": lic.sub, "iat": lic.iat, "exp": lic.exp, "dev": dev})
        return {"token": bound, "device": dev, "exp": lic.exp}

    @app.post("/v1/billing/paddle-webhook")
    async def paddle_webhook(request: Request, paddle_signature: Annotated[str | None, Header()] = None) -> dict[str, bool]:
        raw = await request.body()
        if not cfg.paddle_webhook_secret or not cfg.licence_signing_key:
            raise _err(503, "billing_not_configured")
        try:
            billing.verify_signature(cfg.paddle_webhook_secret, paddle_signature or "", raw)
            event = json.loads(raw)
            billing.handle(
                event, ctx.store, ctx.mailer, cfg.licence_signing_key, cfg.token_secret,
                lambda cid: billing.customer_email(cfg.paddle_api_base, cfg.paddle_api_key, cid),
            )
        except billing.WebhookError as e:
            raise _err(400, str(e)) from None
        return {"ok": True}

    return app


def app_factory() -> FastAPI:
    return create_app()
