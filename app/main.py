"""
AutoProspector — Main FastAPI application.
Automatic business prospecting, AI outreach, and website delivery.
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import os
import json

from app.config import settings
from app.database import init_db, get_db, update_lead_status, LEAD_STATUSES
from app.discovery.google_maps import discover, BUSINESS_CATEGORIES
from app.discovery.website_scorer import score_and_enrich_leads
from app.outreach.email_sender import send_outreach_batch, check_inbox_for_replies
from app.payments.stripe_handler import create_payment_link, handle_checkout_completed, verify_webhook
from app.whatsapp.bridge import handle_incoming_whatsapp, is_whatsapp_ready, send_whatsapp_outreach
from app.ai.website_builder import build_and_deliver

scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()

    # Schedule automated tasks
    scheduler.add_job(check_inbox_for_replies, "interval", minutes=5, id="check_inbox")
    scheduler.add_job(score_and_enrich_leads, "interval", hours=1, id="score_leads", kwargs={"limit": 20})
    scheduler.start()

    yield
    scheduler.shutdown()


app = FastAPI(title="AutoProspector", lifespan=lifespan)

# Static files and templates
base_dir = os.path.dirname(__file__)
app.mount("/static", StaticFiles(directory=os.path.join(base_dir, "dashboard", "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(base_dir, "dashboard", "templates"))
templates.env.filters["from_json"] = lambda s: json.loads(s) if s else []

# Serve generated sites
sites_dir = os.path.join(os.path.dirname(base_dir), "generated_sites")
os.makedirs(sites_dir, exist_ok=True)


# ── Auth middleware (simple password) ──────────────────────────

def check_auth(request: Request):
    token = request.cookies.get("auth_token")
    if token != settings.admin_password:
        raise HTTPException(status_code=401)


# ── Dashboard routes ───────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def login_page(request: Request):
    token = request.cookies.get("auth_token")
    if token == settings.admin_password:
        return RedirectResponse("/dashboard")
    return templates.TemplateResponse(request=request, name="login.html")


@app.post("/login")
async def login(password: str = Form(...)):
    if password != settings.admin_password:
        return RedirectResponse("/?error=1", status_code=303)
    response = RedirectResponse("/dashboard", status_code=303)
    response.set_cookie("auth_token", password, max_age=86400 * 7)
    return response


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    check_auth(request)
    db = await get_db()
    try:
        # Pipeline stats
        stats = {}
        for status in LEAD_STATUSES:
            cursor = await db.execute("SELECT COUNT(*) as c FROM leads WHERE status = ?", [status])
            row = await cursor.fetchone()
            stats[status] = row["c"]

        # Revenue
        cursor = await db.execute("SELECT SUM(amount_brl) as total FROM leads WHERE status IN ('paid', 'building', 'delivered')")
        rev = await cursor.fetchone()
        revenue = rev["total"] or 0

        # Recent leads
        cursor = await db.execute(
            "SELECT * FROM leads ORDER BY updated_at DESC LIMIT 20"
        )
        leads = [dict(r) for r in await cursor.fetchall()]

        # WhatsApp status
        wa_ready = await is_whatsapp_ready()

    finally:
        await db.close()

    return templates.TemplateResponse(request=request, name="dashboard.html", context={
        "stats": stats,
        "revenue": revenue,
        "leads": leads,
        "statuses": LEAD_STATUSES,
        "categories": BUSINESS_CATEGORIES,
        "wa_ready": wa_ready,
        "settings": settings,
    })


@app.get("/lead/{lead_id}", response_class=HTMLResponse)
async def lead_detail(request: Request, lead_id: int):
    check_auth(request)
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = dict(await cursor.fetchone())
        cursor = await db.execute(
            "SELECT * FROM conversations WHERE lead_id = ? ORDER BY created_at",
            [lead_id],
        )
        conversations = [dict(r) for r in await cursor.fetchall()]
    finally:
        await db.close()

    return templates.TemplateResponse(request=request, name="lead_detail.html", context={
        "lead": lead,
        "conversations": conversations,
        "statuses": LEAD_STATUSES,
    })


# ── API routes ─────────────────────────────────────────────────

@app.post("/api/discover")
async def api_discover(request: Request, category: str = Form(...), city: str = Form("")):
    check_auth(request)
    city = city or settings.default_city
    try:
        result = await discover(category, city)
    except ValueError as e:
        return RedirectResponse(f"/dashboard?msg={e}", status_code=303)
    except Exception as e:
        return RedirectResponse(f"/dashboard?msg=Erro na busca: {e}", status_code=303)
    return RedirectResponse(f"/dashboard?msg=Discovered {result['saved']} leads in {category}", status_code=303)


@app.post("/api/score")
async def api_score(request: Request):
    check_auth(request)
    try:
        result = await score_and_enrich_leads(limit=50)
    except Exception as e:
        return RedirectResponse(f"/dashboard?msg=Erro ao avaliar: {e}", status_code=303)
    return RedirectResponse(f"/dashboard?msg=Scored {result['scored']} leads", status_code=303)


@app.post("/api/outreach")
async def api_outreach(request: Request):
    check_auth(request)
    try:
        result = await send_outreach_batch()
    except Exception as e:
        return RedirectResponse(f"/dashboard?msg=Erro no outreach: {e}", status_code=303)
    return RedirectResponse(f"/dashboard?msg=Sent {result['sent']} emails", status_code=303)


@app.post("/api/check-inbox")
async def api_check_inbox(request: Request):
    check_auth(request)
    try:
        result = await check_inbox_for_replies()
    except Exception as e:
        return RedirectResponse(f"/dashboard?msg=Erro ao checar inbox: {e}", status_code=303)
    return RedirectResponse(f"/dashboard?msg=Checked inbox: {result['replies']} replies, {result.get('auto_replied', 0)} auto-replied", status_code=303)


@app.post("/api/payment-link/{lead_id}")
async def api_payment_link(request: Request, lead_id: int):
    check_auth(request)
    try:
        url = await create_payment_link(lead_id)
    except Exception as e:
        return RedirectResponse(f"/lead/{lead_id}?msg=Erro: {e}", status_code=303)
    return RedirectResponse(f"/lead/{lead_id}?msg=Payment link created", status_code=303)


@app.post("/api/build/{lead_id}")
async def api_build(request: Request, lead_id: int):
    check_auth(request)
    try:
        await build_and_deliver(lead_id)
    except Exception as e:
        return RedirectResponse(f"/lead/{lead_id}?msg=Erro ao gerar site: {e}", status_code=303)
    return RedirectResponse(f"/lead/{lead_id}?msg=Website built and delivered", status_code=303)


@app.post("/api/update-status/{lead_id}")
async def api_update_status(request: Request, lead_id: int, status: str = Form(...)):
    check_auth(request)
    await update_lead_status(lead_id, status)
    return RedirectResponse(f"/lead/{lead_id}", status_code=303)


@app.post("/api/whatsapp/send/{lead_id}")
async def api_wa_send(request: Request, lead_id: int):
    check_auth(request)
    result = await send_whatsapp_outreach(lead_id)
    msg = "WhatsApp sent" if result.get("ok") else f"Error: {result.get('error', 'unknown')}"
    return RedirectResponse(f"/lead/{lead_id}?msg={msg}", status_code=303)


# ── WhatsApp webhook (from Node.js bridge) ─────────────────────

@app.post("/api/whatsapp/incoming")
async def whatsapp_incoming(request: Request):
    data = await request.json()
    await handle_incoming_whatsapp(data)
    return {"ok": True}


# ── Stripe webhook ─────────────────────────────────────────────

@app.post("/api/stripe/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    event = await verify_webhook(payload, sig)

    if not event:
        raise HTTPException(status_code=400, detail="Invalid webhook")

    if event["type"] == "checkout.session.completed":
        await handle_checkout_completed(event["data"]["object"])

    return {"received": True}


# ── Mockup page ────────────────────────────────────────────────

@app.get("/mockup/{lead_id}", response_class=HTMLResponse)
async def mockup_page(lead_id: int):
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead:
            raise HTTPException(status_code=404)
    finally:
        await db.close()

    lead_dict = dict(lead)

    # Scrape images from the original website
    from app.discovery.image_scraper import scrape_images
    images = await scrape_images(lead_dict.get("website", ""), lead_id, sites_dir)
    lead_dict["_scraped_images"] = images

    from app.ai.website_builder import build_website
    result = await build_website(lead_dict)
    return HTMLResponse(content=result["html"])


# ── Serve generated sites ─────────────────────────────────────

@app.get("/sites/{filename}")
async def serve_site(filename: str):
    filepath = os.path.join(sites_dir, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404)
    return FileResponse(filepath, media_type="text/html")


@app.get("/sites/images/{lead_id}/{filename}")
async def serve_site_image(lead_id: int, filename: str):
    filepath = os.path.join(sites_dir, "images", str(lead_id), filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404)
    return FileResponse(filepath)


# ── Payment success/cancel pages ──────────────────────────────

@app.get("/payment/success")
async def payment_success(lead_id: int = Query(0)):
    return HTMLResponse(f"""
    <html><body style="font-family: sans-serif; text-align: center; padding: 80px 20px;">
    <h1 style="color: #22c55e;">✅ Pagamento confirmado!</h1>
    <p>Seu site está sendo preparado. Você receberá um email com as credenciais de acesso em breve.</p>
    </body></html>
    """)


@app.get("/payment/cancel")
async def payment_cancel(lead_id: int = Query(0)):
    return HTMLResponse(f"""
    <html><body style="font-family: sans-serif; text-align: center; padding: 80px 20px;">
    <h1>Pagamento cancelado</h1>
    <p>Se tiver alguma dúvida, entre em contato conosco.</p>
    </body></html>
    """)
