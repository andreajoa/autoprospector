"""
Email outreach — sends personalized emails via Gmail SMTP and monitors inbox for replies.
"""
import smtplib
import imaplib
import email
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import make_msgid
import re
from datetime import datetime, timedelta
from app.config import settings
from app.database import get_db, update_lead_status, add_conversation
from app.ai.conversation import generate_first_contact, generate_reply, should_send_payment_link


async def send_email(to: str, subject: str, body: str, reply_to_id: str = "") -> str:
    """Send an email via Gmail SMTP. Returns the Message-ID."""
    msg = MIMEMultipart("alternative")
    msg["From"] = f"Andre <{settings.smtp_email}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg_id = make_msgid(domain=settings.smtp_email.split("@")[-1])
    msg["Message-ID"] = msg_id
    if reply_to_id:
        msg["In-Reply-To"] = reply_to_id
        msg["References"] = reply_to_id

    # Plain text version
    msg.attach(MIMEText(body, "plain", "utf-8"))

    # HTML version (simple formatting)
    html_body = body.replace("\n\n", "</p><p>").replace("\n", "<br>")
    html = f"""<html><body style="font-family: -apple-system, sans-serif; color: #333; line-height: 1.6;">
    <p>{html_body}</p>
    </body></html>"""
    msg.attach(MIMEText(html, "html", "utf-8"))

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        server.login(settings.smtp_email, settings.smtp_password)
        server.send_message(msg)

    return msg_id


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
                )
                await add_conversation(
                    lead_id=lead["id"],
                    channel="email",
                    direction="outbound",
                    body=contact["body"],
                    subject=contact["subject"],
                    message_id=msg_id,
                )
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
                    sent_wa += 1
                    contacted = True
            except Exception as e:
                errors.append({"lead_id": lead["id"], "channel": "whatsapp", "error": str(e)[:200]})

        if contacted:
            await update_lead_status(lead["id"], "contacted")

    return {"sent_email": sent_email, "sent_whatsapp": sent_wa, "sent": sent_email + sent_wa, "errors": errors}


async def check_inbox_for_replies():
    """Check Gmail inbox for replies to our outreach emails."""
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
