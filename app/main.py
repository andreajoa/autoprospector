"""
AutoProspector — Main FastAPI application.
Automatic business prospecting, AI outreach, and website delivery.
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, Form, Query, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import os
import json

from app.config import settings
from app.database import init_db, get_db, update_lead_status, LEAD_STATUSES
from app.discovery.google_maps import discover, BUSINESS_CATEGORIES
from app.discovery.website_scorer import score_and_enrich_leads
from app.outreach.email_sender import send_email, send_outreach_batch, check_inbox_for_replies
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

    # Get reference images if any
    ref_images = []
    try:
        notes = json.loads(lead.get("notes", "{}") or "{}")
        ref_paths = notes.get("reference_images", [])
        ref_images = [os.path.basename(p) for p in ref_paths if os.path.exists(p)]
    except (json.JSONDecodeError, TypeError):
        pass

    return templates.TemplateResponse(request=request, name="lead_detail.html", context={
        "lead": lead,
        "conversations": conversations,
        "statuses": LEAD_STATUSES,
        "reference_images": ref_images,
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
    """Redirect to preview page — nothing is sent without approval."""
    check_auth(request)
    return RedirectResponse("/outreach/preview", status_code=303)


@app.get("/outreach/preview", response_class=HTMLResponse)
async def outreach_preview(request: Request):
    """Show all pending outreach for approval before sending."""
    check_auth(request)
    db = await get_db()
    try:
        cursor = await db.execute(
            """SELECT * FROM leads
               WHERE status = 'scored'
               AND (email != '' OR phone != '')
               AND rating >= 3.5
               AND review_count >= 5
               AND website_score < 70
               ORDER BY review_count DESC
               LIMIT 20""",
        )
        leads = [dict(r) for r in await cursor.fetchall()]
    finally:
        await db.close()

    # Generate preview of email + WhatsApp for each lead
    from app.ai.conversation import generate_first_contact
    previews = []
    for lead in leads:
        contact = await generate_first_contact(lead)
        issues = json.loads(lead.get("site_issues", "[]"))

        wa_message = f"""Oi! 👋\n\nEncontrei o *{lead['business_name']}* pesquisando negócios na região — {lead['rating']}⭐ com {lead['review_count']} avaliações, vocês são muito bem avaliados!\n\nFiz uma coisa que acho que vocês vão gostar de ver. Criei uma prévia de como a presença digital de vocês poderia ficar:\n\n👉 {settings.app_url}/mockup/{lead['id']}\n\nDá uma olhada e me diz o que achou! 😊"""

        previews.append({
            "lead": lead,
            "email_subject": contact["subject"],
            "email_body": contact["body"],
            "wa_message": wa_message,
            "issues": issues,
            "mockup_url": f"/mockup/{lead['id']}",
        })

    return templates.TemplateResponse(request=request, name="outreach_preview.html", context={
        "previews": previews,
        "total": len(previews),
        "settings": settings,
    })


@app.post("/api/outreach/send")
async def api_outreach_send(request: Request):
    """Send outreach ONLY to approved leads (selected by checkboxes)."""
    check_auth(request)
    form = await request.form()
    lead_ids = form.getlist("lead_ids")

    if not lead_ids:
        return RedirectResponse("/outreach/preview?msg=Nenhum lead selecionado", status_code=303)

    from app.ai.conversation import generate_first_contact

    sent_email = 0
    sent_wa = 0
    errors = []

    for lead_id_str in lead_ids:
        lead_id = int(lead_id_str)
        db = await get_db()
        try:
            cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
            lead = await cursor.fetchone()
        finally:
            await db.close()

        if not lead:
            continue

        lead_dict = dict(lead)
        contacted = False

        # Send email
        if lead["email"]:
            try:
                contact = await generate_first_contact(lead_dict)
                msg_id = await send_email(
                    to=lead["email"],
                    subject=contact["subject"],
                    body=contact["body"],
                )
                await add_conversation(
                    lead_id=lead_id,
                    channel="email",
                    direction="outbound",
                    body=contact["body"],
                    subject=contact["subject"],
                    message_id=msg_id,
                )
                sent_email += 1
                contacted = True
            except Exception as e:
                errors.append(f"Email {lead['business_name']}: {str(e)[:100]}")

        # Send WhatsApp
        if lead["phone"] and settings.whatsapp_enabled:
            try:
                from app.whatsapp.bridge import send_whatsapp_outreach
                wa_result = await send_whatsapp_outreach(lead_id)
                if wa_result.get("ok"):
                    sent_wa += 1
                    contacted = True
            except Exception as e:
                errors.append(f"WA {lead['business_name']}: {str(e)[:100]}")

        if contacted:
            await update_lead_status(lead_id, "contacted")

    error_msg = f" | Erros: {'; '.join(errors)}" if errors else ""
    msg = f"Enviados: {sent_email} emails + {sent_wa} WhatsApp{error_msg}"
    return RedirectResponse(f"/dashboard?msg={msg}", status_code=303)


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


@app.post("/api/create-lead")
async def api_create_lead(request: Request, business_name: str = Form(...), category: str = Form(...),
                           phone: str = Form(""), email: str = Form("")):
    """Manually create a lead (for businesses without a website)."""
    check_auth(request)
    db = await get_db()
    try:
        cursor = await db.execute(
            """INSERT INTO leads (business_name, category, phone, email, city, status)
               VALUES (?, ?, ?, ?, ?, 'scored')""",
            [business_name, category, phone, email, settings.default_city],
        )
        lead_id = cursor.lastrowid
        await db.commit()
    finally:
        await db.close()

    return RedirectResponse(f"/lead/{lead_id}?msg=Lead criado! Suba screenshots de referencia para gerar o mockup.", status_code=303)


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


# ── Full pipeline (discover → score → outreach in one click) ──

@app.post("/api/pipeline")
async def api_pipeline(request: Request, category: str = Form(...), city: str = Form("")):
    """Run discover → score, then redirect to preview for approval."""
    check_auth(request)
    city = city or settings.default_city
    steps = []

    try:
        # Step 1: Discover businesses
        disc_result = await discover(category, city)
        steps.append(f"Descobertos: {disc_result['saved']} leads")

        # Step 2: Score and extract contacts
        score_result = await score_and_enrich_leads(limit=50)
        steps.append(f"Avaliados: {score_result['scored']} leads")

    except Exception as e:
        steps.append(f"Erro: {e}")
        msg = " | ".join(steps)
        return RedirectResponse(f"/dashboard?msg={msg}", status_code=303)

    # Step 3: Redirect to preview page for manual approval
    return RedirectResponse("/outreach/preview", status_code=303)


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
    html = result["html"]

    # Inject download button into the mockup page
    download_btn = f'''<a href="/mockup/{lead_id}/download"
        style="position:fixed;top:20px;right:20px;z-index:9999;background:#2563eb;color:white;
        padding:12px 24px;border-radius:12px;text-decoration:none;font-family:system-ui;
        font-weight:600;font-size:14px;box-shadow:0 4px 20px rgba(37,99,235,0.4);
        display:flex;align-items:center;gap:8px;transition:all 0.3s;"
        onmouseover="this.style.transform='translateY(-2px)';this.style.boxShadow='0 8px 30px rgba(37,99,235,0.5)'"
        onmouseout="this.style.transform='';this.style.boxShadow='0 4px 20px rgba(37,99,235,0.4)'"
        title="Baixar ZIP com HTML, imagens e relatório completo">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
        Baixar ZIP
    </a>'''
    html = html.replace("</body>", download_btn + "</body>")
    return HTMLResponse(content=html)


@app.get("/mockup/{lead_id}/download")
async def mockup_download(lead_id: int):
    """Download the mockup as a ZIP with HTML, images, and a README."""
    import zipfile
    import io

    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead:
            raise HTTPException(status_code=404)
    finally:
        await db.close()

    lead_dict = dict(lead)

    # Scrape images
    from app.discovery.image_scraper import scrape_images
    images = await scrape_images(lead_dict.get("website", ""), lead_id, sites_dir)
    lead_dict["_scraped_images"] = images

    # Generate website
    from app.ai.website_builder import build_website
    result = await build_website(lead_dict)
    html = result["html"]
    analysis = result.get("analysis", {})

    # Create ZIP in memory
    zip_buffer = io.BytesIO()
    slug = lead["business_name"].lower().replace(" ", "-")[:30]

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        # Main HTML file
        zf.writestr(f"{slug}/index.html", html)

        # Images (download and include)
        for i, img in enumerate(images):
            img_path = os.path.join(sites_dir, "images", str(lead_id), img["filename"])
            if os.path.exists(img_path):
                zf.write(img_path, f"{slug}/images/{img['filename']}")

        # Analysis report
        palette = analysis.get("palette", {})
        fonts = analysis.get("fonts", [])
        report = f"""# {lead['business_name']} — Relatório do Website
## Gerado em: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}

## Informações do Negócio
- **Nome:** {lead['business_name']}
- **Categoria:** {lead['category']}
- **Endereço:** {lead['address']}
- **Telefone:** {lead.get('phone', 'N/A')}
- **Email:** {lead.get('email', 'N/A')}
- **Avaliação:** {lead['rating']}★ ({lead['review_count']} avaliações)
- **Site Original:** {lead.get('website', 'N/A')}

## Paleta de Cores Extraída
- **Primária:** {palette.get('primary', 'N/A')}
- **Secundária:** {palette.get('secondary', 'N/A')}
- **Accent:** {palette.get('accent', 'N/A')}
- **Background:** {palette.get('background', 'N/A')}
- **Texto:** {palette.get('text', 'N/A')}
- **Todas as cores da marca:** {', '.join(palette.get('all_brand_colors', []))}

## Fontes Detectadas
"""
        for f in fonts:
            report += f"- **{f.get('role', 'unknown')}:** {f['name']}\n"

        report += f"""
## Imagens Extraídas ({len(images)} imagens)
"""
        for i, img in enumerate(images):
            report += f"- **Imagem {i+1}:** {img['filename']} ({img.get('width', '?')}x{img.get('height', '?')}) — tipo: {img.get('aspect_type', '?')}\n"

        report += f"""
## Análise do Site Original
- **Título:** {analysis.get('title', 'N/A')}
- **Descrição Meta:** {analysis.get('meta_description', 'N/A')}
- **Estilo Visual:** {analysis.get('style_vibe', 'N/A')}
- **Plataforma:** {analysis.get('layout_style', 'N/A')}
- **Redes Sociais:** {', '.join(analysis.get('has_social', [])) or 'N/A'}
- **Tem Cardápio:** {'Sim' if analysis.get('has_menu') else 'Não'}
- **Tem Galeria:** {'Sim' if analysis.get('has_gallery') else 'Não'}
- **Tem História:** {'Sim' if analysis.get('has_history') else 'Não'}
- **Tem Depoimentos:** {'Sim' if analysis.get('has_testimonials') else 'Não'}

## Estrutura do Projeto
```
{slug}/
├── index.html          # Website completo (HTML + CSS + JS inline)
├── images/             # Imagens extraídas do site original
│   ├── img_00_*.jpg
│   ├── img_01_*.jpg
│   └── ...
└── README.md           # Este arquivo
```

## Como Usar
1. Abra `index.html` no navegador para visualizar o site
2. As imagens estão na pasta `images/`
3. Todo o CSS e JavaScript está inline no HTML
4. Para hospedar: faça upload de toda a pasta para qualquer hosting estático
"""
        zf.writestr(f"{slug}/README.md", report)

    zip_buffer.seek(0)
    filename = f"{slug}-website.zip"

    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── Reference image upload (for businesses without website) ───

@app.post("/api/upload-reference/{lead_id}")
async def upload_reference(request: Request, lead_id: int, files: list[UploadFile] = File(...)):
    """Upload reference images (screenshots, flyers, product photos) for a lead."""
    check_auth(request)

    ref_dir = os.path.join(sites_dir, "references", str(lead_id))
    os.makedirs(ref_dir, exist_ok=True)

    saved = []
    for i, file in enumerate(files[:10]):  # max 10 images
        ext = os.path.splitext(file.filename or "img.jpg")[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        filename = f"ref_{i:02d}{ext}"
        filepath = os.path.join(ref_dir, filename)

        content = await file.read()
        if len(content) < 1000:  # skip tiny files
            continue

        with open(filepath, "wb") as f:
            f.write(content)
        saved.append(filepath)

    if saved:
        # Store reference paths in the lead's notes
        db = await get_db()
        try:
            await db.execute(
                "UPDATE leads SET notes = ?, updated_at = datetime('now') WHERE id = ?",
                [json.dumps({"reference_images": saved}), lead_id],
            )
            await db.commit()
        finally:
            await db.close()

    return RedirectResponse(
        f"/lead/{lead_id}?msg=Uploaded {len(saved)} reference images",
        status_code=303,
    )


@app.get("/mockup/{lead_id}/from-reference", response_class=HTMLResponse)
async def mockup_from_reference(lead_id: int):
    """Generate a mockup using uploaded reference images instead of scraping a website."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead:
            raise HTTPException(status_code=404)
    finally:
        await db.close()

    lead_dict = dict(lead)

    # Get reference image paths from notes
    ref_images = []
    try:
        notes = json.loads(lead_dict.get("notes", "{}"))
        ref_images = notes.get("reference_images", [])
    except (json.JSONDecodeError, TypeError):
        pass

    # Also try to scrape images if there's a website
    images = []
    if lead_dict.get("website"):
        from app.discovery.image_scraper import scrape_images
        images = await scrape_images(lead_dict["website"], lead_id, sites_dir)

    lead_dict["_scraped_images"] = images
    lead_dict["_reference_images"] = ref_images

    from app.ai.website_builder import build_website
    result = await build_website(lead_dict)
    html = result["html"]

    # Inject download button
    download_btn = f'''<a href="/mockup/{lead_id}/download"
        style="position:fixed;top:20px;right:20px;z-index:9999;background:#2563eb;color:white;
        padding:12px 24px;border-radius:12px;text-decoration:none;font-family:system-ui;
        font-weight:600;font-size:14px;box-shadow:0 4px 20px rgba(37,99,235,0.4);
        display:flex;align-items:center;gap:8px;transition:all 0.3s;"
        onmouseover="this.style.transform='translateY(-2px)'"
        onmouseout="this.style.transform=''"
        title="Baixar ZIP com HTML, imagens e relatório completo">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
        Baixar ZIP
    </a>'''
    html = html.replace("</body>", download_btn + "</body>")
    return HTMLResponse(content=html)


# ── Serve reference images ────────────────────────────────────

@app.get("/sites/references/{lead_id}/{filename}")
async def serve_reference_image(lead_id: int, filename: str):
    filepath = os.path.join(sites_dir, "references", str(lead_id), filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404)
    return FileResponse(filepath)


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
