#!/usr/bin/env python3
"""Send emails to 15 aesthetic clinics — batch 2. Short, popular language."""
import resend
import sqlite3
import os
import time
import shutil
from datetime import datetime

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
if not RESEND_API_KEY:
    raise SystemExit("RESEND_API_KEY ausente: defina no .env antes de enviar.")
APP_URL = "https://app.andre-almeida.online"
DB_PATH = os.path.join(os.path.dirname(__file__), "prospector.db")
FROM_EMAIL = "Seu Negocio <andre@andre-almeida.online>"

resend.api_key = RESEND_API_KEY

LEADS = [
    {"id": 701, "name": "Sante Esthetique", "email": "santeesthetique@hotmail.com", "slug": "sante-esthetique-jardim-marajoara"},
    {"id": 705, "name": "Pró-Corpo Estética Avançada", "email": "dpo@procorpoestetica.com.br", "slug": "pro-corpo-estetica-cerqueira-cesar"},
    {"id": 709, "name": "Dra. Flávia Tenório", "email": "contato@draflaviatenorio.com.br", "slug": "dra-flavia-tenorio-vila-olimpia"},
    {"id": 710, "name": "Dra Maíra Platero", "email": "contato@mairaplatero.com.br", "slug": "dra-maira-platero-moema"},
    {"id": 712, "name": "Bonapele Estética", "email": "contato@bonapele.com.br", "slug": "bonapele-estetica-vila-clementino"},
    {"id": 713, "name": "Clínica Bloch", "email": "contato@clinicabloch.com.br", "slug": "clinica-bloch-estetica-itaim-bibi"},
    {"id": 714, "name": "MYK Clinic", "email": "contato@mykclinic.com.br", "slug": "myk-clinic-estetica-jardim-paulista"},
    {"id": 717, "name": "Gisela Haddad Estética e Spa", "email": "gisela@ghestetica.com.br", "slug": "gisela-haddad-estetica-sumarezinho"},
    {"id": 721, "name": "Royal Face Santo Amaro", "email": "contato@royalface.com.br", "slug": "royal-face-santo-amaro"},
    {"id": 727, "name": "Clínica Pró Lash Perdizes", "email": "proesteticaper01@gmail.com", "slug": "pro-lash-perdizes"},
    {"id": 728, "name": "Studio Maristela Estética", "email": "atendimento@studiomaristela.com", "slug": "studio-maristela-estetica"},
    {"id": 733, "name": "Akácia Estética", "email": "conrado@akaciaestetica.com.br", "slug": "akacia-estetica-zona-norte"},
    {"id": 735, "name": "Mais Top Estética", "email": "suporte@maistopestetica.com.br", "slug": "mais-top-estetica-jardim-sao-paulo"},
    {"id": 740, "name": "Clínica Avivah", "email": "contato@clinicaavivah.com.br", "slug": "clinica-avivah-zona-norte"},
    {"id": 744, "name": "Clínica Raízes Estética e Spa", "email": "atendimento@clinicaraizes.com.br", "slug": "clinica-raizes-estetica-zona-leste"},
]


def build_email(name, slug):
    mockup_url = f"{APP_URL}/mockup/{slug}"
    subject = f"{name} — fiz uma prévia de site pra vocês (grátis)"

    text_body = f"""Oi, tudo bem?

Me chamo André Almeida, do Seu Negócio. Encontrei a {name} pesquisando na internet e curti muito o trabalho de vocês.

Fiz uma prévia de como ficaria um site profissional para a clínica — totalmente grátis, só pra vocês verem:

{mockup_url}

Além de sites, também ajudo negócios a:

- Aparecer nas primeiras posições do Google (pra quem busca estética na região encontrar vocês primeiro)
- Atrair mais clientes pela internet com anúncios estratégicos
- Ter atendimento automático no WhatsApp com inteligência artificial

Se fizer sentido, é só me responder ou chamar no WhatsApp: (11) 99259-8585

Sem compromisso nenhum!

André Almeida
Seu Negócio"""

    html_body = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0; padding:0; background-color:#f4f4f7;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f4f4f7;">
<tr><td align="center" style="padding: 30px 15px;">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="background:#ffffff; border-radius:12px; overflow:hidden; box-shadow: 0 2px 12px rgba(0,0,0,0.08);">
        <tr><td bgcolor="#16213e" style="background-color:#16213e; background-image: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%); padding: 30px 40px; text-align:center;">
            <h1 style="margin:0; color:#ffffff; font-family:'Helvetica Neue',Arial,sans-serif; font-size:20px; font-weight:700;">Seu Neg&oacute;cio</h1>
            <p style="margin:6px 0 0; color:#a3aec2; font-family:'Helvetica Neue',Arial,sans-serif; font-size:12px; text-transform:uppercase; letter-spacing:1.5px;">Sites &bull; Marketing &bull; Automa&ccedil;&otilde;es</p>
        </td></tr>
        <tr><td style="padding: 32px 36px 10px; font-family:'Helvetica Neue',Arial,sans-serif; font-size:15px; line-height:1.7; color:#333333;">
            <p style="margin:0 0 16px;">Oi, tudo bem?</p>
            <p style="margin:0 0 16px;">Me chamo <strong>Andr&eacute; Almeida</strong>, do <strong>Seu Neg&oacute;cio</strong>. Encontrei a <strong>{name}</strong> pesquisando na internet e curti muito o trabalho de voc&ecirc;s.</p>
            <p style="margin:0 0 16px;">Fiz uma pr&eacute;via de como ficaria um <strong>site profissional</strong> para a cl&iacute;nica &mdash; totalmente gr&aacute;tis, s&oacute; pra voc&ecirc;s verem:</p>
        </td></tr>
        <tr><td style="padding: 0 36px 24px;" align="center">
            <table role="presentation" cellpadding="0" cellspacing="0" style="margin: 0 auto;">
                <tr><td bgcolor="#16213e" style="background-color:#16213e; background-image: linear-gradient(135deg, #1a1a2e, #16213e); border-radius: 8px; padding: 14px 32px;">
                    <a href="{mockup_url}" style="color: #ffffff; text-decoration: none; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 15px; font-weight: 600; letter-spacing: 0.5px;">Ver pr&eacute;via do site &rarr;</a>
                </td></tr>
            </table>
        </td></tr>
        <tr><td style="padding: 0 36px 24px; font-family:'Helvetica Neue',Arial,sans-serif; font-size:14px; line-height:1.7; color:#555555;">
            <p style="margin:0 0 10px; color:#333;">Al&eacute;m de sites, tamb&eacute;m ajudo neg&oacute;cios a:</p>
            <table cellpadding="0" cellspacing="0" style="width:100%;">
                <tr><td style="padding:6px 0; font-size:14px;">&#x1F50D; <strong>Aparecer primeiro no Google</strong> &mdash; pra quem busca est&eacute;tica na regi&atilde;o encontrar voc&ecirc;s</td></tr>
                <tr><td style="padding:6px 0; font-size:14px;">&#x1F4C8; <strong>Atrair mais clientes</strong> &mdash; com an&uacute;ncios estrat&eacute;gicos na internet</td></tr>
                <tr><td style="padding:6px 0; font-size:14px;">&#x1F916; <strong>Atendimento autom&aacute;tico no WhatsApp</strong> &mdash; com intelig&ecirc;ncia artificial</td></tr>
            </table>
        </td></tr>
        <tr><td style="padding: 0 36px 32px; font-family:'Helvetica Neue',Arial,sans-serif; font-size:15px; line-height:1.7; color:#333333;">
            <p style="margin:0 0 16px;">Se fizer sentido, &eacute; s&oacute; me responder ou chamar no WhatsApp:</p>
            <p style="margin:0;"><a href="https://wa.me/5511992598585" style="color:#25D366; text-decoration:none; font-weight:600;">(11) 99259-8585</a></p>
            <p style="margin:16px 0 0; color:#888; font-size:13px;">Sem compromisso nenhum!</p>
        </td></tr>
        <tr><td style="background:#f8f8fa; padding: 20px 36px; border-top: 1px solid #eee;">
            <p style="margin:0; font-family:'Helvetica Neue',Arial,sans-serif; font-size:13px; color:#999;">
                <strong style="color:#666;">Andr&eacute; Almeida</strong> &mdash; Seu Neg&oacute;cio<br>
                Sites &bull; Marketing Digital &bull; Automa&ccedil;&otilde;es com IA
            </p>
        </td></tr>
    </table>
    <img src="{APP_URL}/track/open/{slug}" width="1" height="1" style="display:none" alt="" />
</td></tr>
</table>
</body>
</html>"""

    return subject, text_body, html_body


def main():
    conn = sqlite3.connect(DB_PATH)
    results = []

    print("=" * 60)
    print(f"[{datetime.now()}] ENVIANDO EMAILS — BATCH 2 (15 clínicas)")
    print("=" * 60)

    for lead in LEADS:
        subject, text_body, html_body = build_email(lead["name"], lead["slug"])
        print(f"\n→ {lead['name']} ({lead['email']})")

        try:
            r = resend.Emails.send({
                "from": FROM_EMAIL,
                "to": [lead["email"]],
                "subject": subject,
                "text": text_body,
                "html": html_body,
                "reply_to": "andre@andre-almeida.online",
            })
            print(f"  ✅ Enviado! ID: {r.get('id', 'ok')}")
            results.append({"id": lead["id"], "name": lead["name"], "status": "ok"})

            conn.execute(
                "UPDATE leads SET emails_sent = COALESCE(emails_sent, 0) + 1, last_contact_at = datetime('now'), status = 'contacted' WHERE id = ?",
                (lead["id"],)
            )
            conn.commit()
        except Exception as e:
            print(f"  ❌ ERRO: {e}")
            results.append({"id": lead["id"], "name": lead["name"], "status": f"error: {e}"})

        time.sleep(2)

    conn.close()

    # Sync DB
    container_db = os.path.expanduser("~/n8n-local/data/autoprospector/prospector.db")
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)
        print("\n📦 DB sincronizado")

    print(f"\n{'='*60}")
    print("RESULTADO FINAL:")
    print(f"{'='*60}")
    ok = sum(1 for r in results if r["status"] == "ok")
    fail = sum(1 for r in results if r["status"] != "ok")
    print(f"✅ Enviados: {ok}")
    print(f"❌ Erros: {fail}")
    for r in results:
        icon = "✅" if r["status"] == "ok" else "❌"
        print(f"  {icon} {r['name']} — {r['status']}")


if __name__ == "__main__":
    main()
