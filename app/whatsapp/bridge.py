"""
WhatsApp bridge — communicates with a whatsapp-web.js Node.js sidecar.
The sidecar runs on port 3001 and exposes REST endpoints.
"""
import httpx
from app.config import settings
from app.database import get_db, update_lead_status, add_conversation
from app.ai.conversation import generate_reply, should_send_payment_link

WA_BRIDGE_URL = "http://localhost:3001"


async def is_whatsapp_ready() -> bool:
    """Check if the WhatsApp bridge is connected and ready."""
    if not settings.whatsapp_enabled:
        return False
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{WA_BRIDGE_URL}/status")
            return resp.status_code == 200 and resp.json().get("ready", False)
    except Exception:
        return False


async def send_whatsapp(phone: str, message: str) -> dict:
    """Send a WhatsApp message via the bridge."""
    # Normalize phone number
    phone = phone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not phone.startswith("+"):
        phone = "+55" + phone  # Default to Brazil

    # WhatsApp format: country code + number, no +
    wa_number = phone.lstrip("+") + "@c.us"

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(f"{WA_BRIDGE_URL}/send", json={
            "to": wa_number,
            "message": message,
        })
        return resp.json()


async def send_whatsapp_outreach(lead_id: int) -> dict:
    """Send first WhatsApp contact to a lead."""
    if not await is_whatsapp_ready():
        return {"ok": False, "error": "WhatsApp not ready"}

    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead or not lead["phone"]:
            return {"ok": False, "error": "Lead has no phone"}
    finally:
        await db.close()

    from app.ai.conversation import generate_first_contact
    contact = await generate_first_contact(dict(lead))

    # WhatsApp messages should be shorter than email — intrigue only, no pricing
    wa_message = f"""Oi! 👋

Encontrei o *{lead['business_name']}* pesquisando negócios na região — {lead['rating']}⭐ com {lead['review_count']} avaliações, vocês são muito bem avaliados!

Fiz uma coisa que acho que vocês vão gostar de ver. Criei uma prévia de como a presença digital de vocês poderia ficar:

👉 {settings.app_url}/mockup/{lead['id']}

Dá uma olhada e me diz o que achou! 😊"""

    result = await send_whatsapp(lead["phone"], wa_message)

    if result.get("ok"):
        await add_conversation(
            lead_id=lead_id,
            channel="whatsapp",
            direction="outbound",
            body=wa_message,
        )
        await update_lead_status(lead_id, "contacted")

    return result


async def handle_incoming_whatsapp(data: dict):
    """Handle an incoming WhatsApp message from the bridge webhook."""
    phone = data.get("from", "").replace("@c.us", "")
    body = data.get("body", "").strip()

    if not phone or not body:
        return

    # Find the lead by phone
    db = await get_db()
    try:
        # Try to match phone number (flexible matching)
        cursor = await db.execute(
            """SELECT * FROM leads
               WHERE REPLACE(REPLACE(REPLACE(REPLACE(phone, ' ', ''), '-', ''), '(', ''), ')', '')
               LIKE '%' || ? || '%'
               LIMIT 1""",
            [phone[-8:]],  # Match last 8 digits
        )
        lead = await cursor.fetchone()
    finally:
        await db.close()

    if not lead:
        return

    # Save incoming message
    await add_conversation(
        lead_id=lead["id"],
        channel="whatsapp",
        direction="inbound",
        body=body[:5000],
    )

    # Update status
    new_status = "replied" if lead["status"] == "contacted" else "negotiating"
    await update_lead_status(lead["id"], new_status)

    # Generate AI reply
    ai_reply = await generate_reply(lead["id"], body, channel="whatsapp")

    if ai_reply and not ai_reply.startswith("[AI unavailable]"):
        # Check if we should send payment link
        send_payment = await should_send_payment_link(lead["id"], body)
        if send_payment and lead["stripe_payment_link"]:
            ai_reply += f"\n\nLink para pagamento: {lead['stripe_payment_link']}"
            await update_lead_status(lead["id"], "closed")

        await send_whatsapp(phone, ai_reply)
        await add_conversation(
            lead_id=lead["id"],
            channel="whatsapp",
            direction="outbound",
            body=ai_reply,
        )
