"""
Stripe payment integration.
Creates payment links for leads, handles webhooks to detect payment.
"""
import stripe
from app.config import settings
from app.database import get_db, update_lead_status, add_conversation

stripe.api_key = settings.stripe_secret_key


async def create_payment_link(lead_id: int) -> str:
    """Create a Stripe Checkout session for a lead and return the payment URL."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead:
            raise ValueError(f"Lead {lead_id} not found")
    finally:
        await db.close()

    # Create a one-time price
    price = stripe.Price.create(
        unit_amount=settings.website_price_brl * 100,  # Stripe uses cents
        currency="brl",
        product_data={
            "name": f"Site Profissional — {lead['business_name']}",
            "description": "Site responsivo + SEO + Google Meu Negócio otimizado + 1 mês de suporte",
        },
    )

    # Create checkout session
    session = stripe.checkout.Session.create(
        mode="payment",
        payment_method_types=["card", "boleto", "pix"],
        line_items=[{"price": price.id, "quantity": 1}],
        success_url=f"{settings.app_url}/payment/success?lead_id={lead_id}",
        cancel_url=f"{settings.app_url}/payment/cancel?lead_id={lead_id}",
        metadata={"lead_id": str(lead_id)},
        customer_email=lead["email"] if lead["email"] else None,
    )

    # Save the payment link
    await update_lead_status(
        lead_id, lead["status"],
        stripe_payment_link=session.url,
        stripe_session_id=session.id,
        amount_brl=settings.website_price_brl,
    )

    return session.url


async def handle_checkout_completed(session: dict):
    """Handle Stripe checkout.session.completed webhook."""
    lead_id = int(session.get("metadata", {}).get("lead_id", 0))
    if not lead_id:
        print("[Stripe] No lead_id in session metadata")
        return

    from datetime import datetime
    await update_lead_status(
        lead_id, "paid",
        paid_at=datetime.now().isoformat(),
        stripe_session_id=session.get("id", ""),
    )

    await add_conversation(
        lead_id=lead_id,
        channel="system",
        direction="inbound",
        body=f"Pagamento confirmado! Session: {session.get('id', '')}. Valor: R$ {settings.website_price_brl}",
    )

    # Trigger website generation
    from app.ai.website_builder import build_and_deliver
    await build_and_deliver(lead_id)


async def verify_webhook(payload: bytes, sig_header: str) -> dict | None:
    """Verify and parse a Stripe webhook event."""
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.stripe_webhook_secret,
        )
        return event
    except (ValueError, stripe.error.SignatureVerificationError) as e:
        print(f"[Stripe] Webhook verification failed: {e}")
        return None
