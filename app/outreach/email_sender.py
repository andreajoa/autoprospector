"""
Email outreach — sends personalized emails via Resend API and monitors inbox for replies.
"""
import resend
import imaplib
import email
from datetime import datetime, timedelta
from app.config import settings
from app.database import get_db, update_lead_status, add_conversation, log_event
from app.ai.conversation import generate_first_contact, generate_reply, should_send_payment_link


def build_outreach_html(
    body: str,
    lead_id: int = 0,
    mockup_url: str = "",
    business_name: str = "",
    mockup_image_url: str = "",
) -> str:
    """Build a professional HTML email with banner, styled body, and footer."""
    display_body = body
    if mockup_url:
        display_body = display_body.replace(
            f"Veja a proposta aqui:\n{mockup_url}",
            "Veja a proposta navegável na imagem e no botão abaixo.",
        )
    signature = "\n\nAndré Almeida\nSeu Negócio\nWhatsApp: (11) 99259-8585"
    if display_body.endswith(signature):
        display_body = display_body[: -len(signature)]
    html_body = display_body.replace("\n\n", "</p><p>").replace("\n", "<br>")

    tracking_pixel = ""
    if lead_id:
        tracking_pixel = f'<img src="{settings.app_url}/track/open/{lead_id}" width="1" height="1" style="display:none" alt="" />'

    preview_section = ""
    if mockup_image_url:
        preview_section = f"""
        <tr><td style="padding: 0 18px 22px;">
            <a href="{mockup_url}" style="display:block; text-decoration:none;">
                <img src="{mockup_image_url}" width="564" alt="Prévia da proposta de website para {business_name}" style="display:block; width:100%; max-width:564px; height:auto; border:0; border-radius:10px;" />
            </a>
        </td></tr>"""

    # CTA button only if we have a mockup URL
    cta_section = ""
    if mockup_url:
        cta_section = f"""
        <tr><td style="padding: 10px 40px 30px;">
            <table role="presentation" cellpadding="0" cellspacing="0" style="margin: 0 auto;">
                <tr><td bgcolor="#16213e" style="background-color:#16213e; background-image: linear-gradient(135deg, #1a1a2e, #16213e); border-radius: 8px; padding: 14px 32px;">
                    <a href="{mockup_url}" style="color: #ffffff; text-decoration: none; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 15px; font-weight: 600; letter-spacing: 0.5px;">
                        Ver proposta completa &rarr;
                    </a>
                </td></tr>
            </table>
        </td></tr>"""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0; padding:0; background-color:#f4f4f7; -webkit-font-smoothing:antialiased;">

<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f4f4f7;">
<tr><td align="center" style="padding: 30px 15px;">

    <!-- Main card -->
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="background:#ffffff; border-radius:12px; overflow:hidden; box-shadow: 0 2px 12px rgba(0,0,0,0.08);">

        <!-- Banner header -->
        <tr><td bgcolor="#16213e" style="background-color:#16213e; background-image: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%); padding: 35px 40px; text-align:center;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr><td style="text-align:center;">
                    <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="margin:0 auto 12px;">
                        <tr><td width="56" height="56" align="center" valign="middle" bgcolor="#323c55" style="background-color:#323c55; width:56px; height:56px; border-radius:28px; font-size:26px; line-height:56px;">&#128640;</td></tr>
                    </table>
                    <h1 style="margin:8px 0 4px; color:#ffffff; font-family:'Helvetica Neue',Arial,sans-serif; font-size:22px; font-weight:700; letter-spacing:-0.3px;">
                        Seu Neg&oacute;cio
                    </h1>
                    <p style="margin:0; color:#a8b2c8; font-family:'Helvetica Neue',Arial,sans-serif; font-size:13px; letter-spacing:1.5px; text-transform:uppercase;">
                        Presen&ccedil;a digital para neg&oacute;cios locais
                    </p>
                </td></tr>
            </table>
        </td></tr>

        <!-- Body content -->
        <tr><td style="padding: 35px 40px 15px; font-family:'Helvetica Neue',Arial,sans-serif; font-size:15px; color:#333333; line-height:1.75;">
            <p style="margin:0 0 16px;">{html_body}</p>
        </td></tr>

        <!-- Mockup image -->
        {preview_section}

        <!-- CTA Button -->
        {cta_section}

        <!-- Reply options -->
        <tr><td style="padding: 0 40px 30px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f5f7fb; border:1px solid #e5e9f2; border-radius:10px;">
                <tr><td style="padding:20px 22px; font-family:'Helvetica Neue',Arial,sans-serif; color:#333333;">
                    <p style="margin:0 0 12px; font-size:14px; line-height:1.6;"><strong>Faz sentido conversar sobre este projeto?</strong><br>Responda a este e-mail com “quero entender” ou fale diretamente comigo:</p>
                    <a href="https://wa.me/5511992598585?text=Ol%C3%A1%20Andr%C3%A9%2C%20vi%20a%20proposta%20do%20site%20e%20quero%20entender%20melhor." style="display:inline-block; background:#167d43; color:#ffffff; text-decoration:none; border-radius:7px; padding:12px 18px; font-size:14px; font-weight:700;">WhatsApp: (11) 99259-8585</a>
                </td></tr>
            </table>
        </td></tr>

        <!-- Divider -->
        <tr><td style="padding: 0 40px;">
            <hr style="border:none; border-top:1px solid #eaeaea; margin:0;">
        </td></tr>

        <!-- Footer -->
        <tr><td style="padding: 25px 40px 30px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>
                    <td style="vertical-align:top; width:50px;">
                        <table role="presentation" cellpadding="0" cellspacing="0" border="0">
                            <tr><td width="44" height="44" align="center" valign="middle" bgcolor="#1a1a2e" style="background-color:#1a1a2e; background-image: linear-gradient(135deg, #1a1a2e, #0f3460); width:44px; height:44px; border-radius:10px; color:#ffffff; font-family:Arial,sans-serif; font-size:16px; font-weight:700; line-height:44px;">AA</td></tr>
                        </table>
                    </td>
                    <td style="vertical-align:top; padding-left:12px;">
                        <p style="margin:0; font-family:'Helvetica Neue',Arial,sans-serif; font-size:14px; font-weight:600; color:#1a1a2e;">
                            Andr&eacute; Almeida
                        </p>
                        <p style="margin:2px 0 0; font-family:'Helvetica Neue',Arial,sans-serif; font-size:12px; color:#888888;">
                            Seu Neg&oacute;cio &middot; Especialista em Presen&ccedil;a Digital
                        </p>
                        <p style="margin:6px 0 0; font-family:'Helvetica Neue',Arial,sans-serif; font-size:12px; color:#888888;">
                            &#128241; (11) 99259-8585 &nbsp;&middot;&nbsp;
                            &#127760; andre-almeida.online
                        </p>
                    </td>
                </tr>
            </table>
        </td></tr>

    </table>
    <!-- End main card -->

    <!-- Unsubscribe -->
    <table role="presentation" width="600" cellpadding="0" cellspacing="0">
        <tr><td style="padding:20px 40px; text-align:center;">
            <p style="margin:0; font-family:'Helvetica Neue',Arial,sans-serif; font-size:11px; color:#aaaaaa;">
                Este email foi enviado por Seu Neg&oacute;cio. Se n&atilde;o deseja receber mais mensagens,
                <a href="{settings.app_url}/unsubscribe/{lead_id}" style="color:#888888;">clique aqui</a>.
            </p>
        </td></tr>
    </table>

    {tracking_pixel}

</td></tr>
</table>

</body>
</html>"""


async def send_email(
    to: str,
    subject: str,
    body: str,
    reply_to_id: str = "",
    lead_id: int = 0,
    mockup_url: str = "",
    business_name: str = "",
    mockup_image_url: str = "",
) -> str:
    """Send an email via Resend API. Returns the Message-ID."""
    resend.api_key = settings.resend_api_key

    html = build_outreach_html(
        body,
        lead_id=lead_id,
        mockup_url=mockup_url,
        business_name=business_name,
        mockup_image_url=mockup_image_url,
    )

    params = {
        "from": "Seu Negocio <andre@andre-almeida.online>",
        "to": [to],
        "subject": subject,
        "html": html,
        "text": body,
        "reply_to": settings.smtp_email,
    }

    if reply_to_id:
        params["headers"] = {
            "In-Reply-To": reply_to_id,
            "References": reply_to_id,
        }

    result = resend.Emails.send(params)
    return result.get("id", "")


async def send_outreach_batch(limit: int | None = None):
    """Send first-contact emails + WhatsApp to all scored leads."""
    limit = limit or settings.max_outreach_per_day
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
               LIMIT ?""",
            [limit],
        )
        leads = await cursor.fetchall()
    finally:
        await db.close()

    sent_email = 0
    sent_wa = 0
    errors = []

    for lead in leads:
        lead_dict = dict(lead)
        contacted = False

        # Send email if lead has email
        if lead["email"]:
            try:
                contact = await generate_first_contact(lead_dict)
                msg_id = await send_email(
                    to=lead["email"],
                    subject=contact["subject"],
                    body=contact["body"],
                    lead_id=lead["id"],
                )
                await add_conversation(
                    lead_id=lead["id"],
                    channel="email",
                    direction="outbound",
                    body=contact["body"],
                    subject=contact["subject"],
                    message_id=msg_id,
                )
                await log_event(lead["id"], "email_sent", "email", f"To: {lead['email']} | Subject: {contact['subject']}")
                sent_email += 1
                contacted = True
            except Exception as e:
                errors.append({"lead_id": lead["id"], "channel": "email", "error": str(e)[:200]})

        # Send WhatsApp if lead has phone and WA is enabled
        if lead["phone"] and settings.whatsapp_enabled:
            try:
                from app.whatsapp.bridge import send_whatsapp_outreach
                wa_result = await send_whatsapp_outreach(lead["id"])
                if wa_result.get("ok"):
                    await log_event(lead["id"], "wa_sent", "whatsapp", f"To: {lead['phone']}")
                    sent_wa += 1
                    contacted = True
            except Exception as e:
                errors.append({"lead_id": lead["id"], "channel": "whatsapp", "error": str(e)[:200]})

        if contacted:
            await log_event(lead["id"], "first_contact", "", "Primeiro contato enviado")
            await update_lead_status(lead["id"], "contacted")

    return {"sent_email": sent_email, "sent_whatsapp": sent_wa, "sent": sent_email + sent_wa, "errors": errors}


async def check_inbox_for_replies(auto_reply: bool = False):
    """Check Gmail for replies; only answer when auto_reply is explicitly enabled."""
    if not settings.smtp_email or not settings.smtp_password:
        return {"checked": 0, "replies": 0, "error": "SMTP not configured"}

    db = await get_db()
    results = {"checked": 0, "replies": 0, "auto_replied": 0}

    try:
        # Connect to IMAP
        mail = imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port)
        mail.login(settings.smtp_email, settings.smtp_password)
        mail.select("INBOX")

        # Search for recent unread emails
        since = (datetime.now() - timedelta(days=7)).strftime("%d-%b-%Y")
        _, message_nums = mail.search(None, f'(UNSEEN SINCE {since})')

        if not message_nums[0]:
            mail.logout()
            return results

        for num in message_nums[0].split():
            results["checked"] += 1

            _, msg_data = mail.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])

            from_addr = email.utils.parseaddr(msg["From"])[1]
            in_reply_to = msg.get("In-Reply-To", "")
            subject = str(msg.get("Subject", ""))
            message_id = msg.get("Message-ID", "")

            # Get the email body
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            body = payload.decode("utf-8", errors="replace")
                            break
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    body = payload.decode("utf-8", errors="replace")

            if not body.strip():
                continue

            # Find the lead this reply belongs to
            lead = None
            if in_reply_to:
                cursor = await db.execute(
                    """SELECT l.* FROM leads l
                       JOIN conversations c ON c.lead_id = l.id
                       WHERE c.message_id = ?
                       LIMIT 1""",
                    [in_reply_to],
                )
                lead = await cursor.fetchone()

            if not lead:
                # Try matching by email address
                cursor = await db.execute(
                    "SELECT * FROM leads WHERE email = ? LIMIT 1",
                    [from_addr],
                )
                lead = await cursor.fetchone()

            if not lead:
                continue

            results["replies"] += 1

            # Save the incoming message
            await add_conversation(
                lead_id=lead["id"],
                channel="email",
                direction="inbound",
                body=body[:5000],
                subject=subject,
                message_id=message_id,
                in_reply_to=in_reply_to,
            )

            # Update lead status
            new_status = "replied" if lead["status"] == "contacted" else "negotiating"
            await update_lead_status(lead["id"], new_status)
            await log_event(lead["id"], "reply_received", "email", f"De: {from_addr} | Assunto: {subject}")

            # Monitoring must not contact the lead again without explicit approval.
            if not auto_reply:
                continue

            # Generate AI reply
            ai_reply = await generate_reply(lead["id"], body, channel="email")

            if ai_reply and not ai_reply.startswith("[AI unavailable]"):
                # Check if we should send payment link
                send_payment = await should_send_payment_link(lead["id"], body)

                if send_payment and lead["stripe_payment_link"]:
                    ai_reply += f"\n\nQuando estiver pronto, aqui está o link para fechar:\n{lead['stripe_payment_link']}"
                    await update_lead_status(lead["id"], "closed")

                # Send the reply
                reply_subject = f"Re: {subject}" if not subject.startswith("Re:") else subject
                reply_msg_id = await send_email(
                    to=from_addr,
                    subject=reply_subject,
                    body=ai_reply,
                    reply_to_id=message_id,
                )

                await add_conversation(
                    lead_id=lead["id"],
                    channel="email",
                    direction="outbound",
                    body=ai_reply,
                    subject=reply_subject,
                    message_id=reply_msg_id,
                    in_reply_to=message_id,
                )
                results["auto_replied"] += 1

        mail.logout()

    except Exception as e:
        results["error"] = str(e)[:300]
    finally:
        await db.close()

    return results
