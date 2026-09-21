#!/usr/bin/env python3
"""
Generate mockups + send emails for 10 psychology clinics in São Paulo.
Uses the 'clinic' niche with psychology-specific overrides.
"""
import os
import sys
import re
import sqlite3
import subprocess
import time
import shutil
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from generate_mockups import generate_mockup, NICHES, OUTPUT_DIR, APP_URL

import resend

DB_PATH = os.path.join(os.path.dirname(__file__), "prospector.db")
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
if not RESEND_API_KEY:
    raise SystemExit("RESEND_API_KEY ausente: defina no .env antes de enviar.")
FROM_EMAIL = "Seu Negocio <andre@andre-almeida.online>"
resend.api_key = RESEND_API_KEY

IMG = {
    "terapia": "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e?w=600&q=80",
    "casal": "https://images.unsplash.com/photo-1516585427167-9f4af9627e6c?w=600&q=80",
    "infantil": "https://images.unsplash.com/photo-1503454537195-1dcabb73ffb9?w=600&q=80",
    "ansiedade": "https://images.unsplash.com/photo-1506126613408-eca07ce68773?w=600&q=80",
    "online": "https://images.unsplash.com/photo-1588196749597-9ff075ee6b5b?w=600&q=80",
    "grupo": "https://images.unsplash.com/photo-1529156069898-49953e39b3ac?w=600&q=80",
}

def fmt(phone):
    digits = re.sub(r"\D", "", phone)
    if not digits.startswith("55"):
        digits = "55" + digits
    return digits

MENU = [
    {"name": "Psicoterapia Individual", "desc": "Sessões individuais para autoconhecimento, ansiedade, depressão e crescimento pessoal.", "price": "Consulte", "cat": "Individual", "img": IMG["terapia"]},
    {"name": "Terapia de Casal", "desc": "Apoio profissional para melhorar a comunicação e fortalecer o relacionamento.", "price": "Consulte", "cat": "Casal", "img": IMG["casal"]},
    {"name": "Psicologia Infantil", "desc": "Atendimento especializado para crianças com abordagem lúdica e acolhedora.", "price": "Consulte", "cat": "Infantil", "img": IMG["infantil"]},
    {"name": "Ansiedade e Estresse", "desc": "Tratamento focado em técnicas para controle de ansiedade e gestão do estresse.", "price": "Consulte", "cat": "Clínico", "img": IMG["ansiedade"]},
    {"name": "Terapia Online", "desc": "Atendimento remoto com a mesma qualidade do presencial, no conforto da sua casa.", "price": "Consulte", "cat": "Online", "img": IMG["online"]},
    {"name": "Terapia em Grupo", "desc": "Sessões em grupo para troca de experiências e desenvolvimento interpessoal.", "price": "Consulte", "cat": "Grupo", "img": IMG["grupo"]},
]

BUSINESSES = [
    {
        "id": None, "name": "Psicologo.com.br", "short_name": "Psicologo.com.br",
        "slug": "psicologo-com-br-chacara-santo-antonio",
        "phone": fmt("(11) 4861-2233"), "phone_display": "(11) 4861-2233",
        "email": "contato@psicologo.com.br",
        "tagline": "Psicologia acessível e de qualidade",
        "description": "Clínica de psicologia na Chácara Santo Antônio, zona sul de SP. Atendimento de segunda a sexta, das 7h às 21h.",
        "address": "Chácara Santo Antônio (Nova Berrini), Zona Sul, SP",
    },
    {
        "id": None, "name": "Clínica Bem Estar Psicologia", "short_name": "Bem Estar Psicologia",
        "slug": "bem-estar-psicologia-vila-santa-maria",
        "phone": fmt("(11) 3867-8970"), "phone_display": "(11) 3867-8970",
        "email": "contato@bemestarpsicologia.com.br",
        "tagline": "Psicologia e fonoaudiologia com excelência",
        "description": "Clínica de psicologia e fonoaudiologia em São Paulo. Atendimento presencial e online desde 2012.",
        "address": "R. Sebastião Barreto, 7 - Vila Santa Maria, SP",
    },
    {
        "id": None, "name": "PsicoClinic", "short_name": "PsicoClinic",
        "slug": "psicoclinic-av-paulista",
        "phone": fmt("(11) 98974-9763"), "phone_display": "(11) 98974-9763",
        "email": "atendimento@psicoclinic.com.br",
        "tagline": "Psicologia clínica na Av. Paulista",
        "description": "Clínica de psicologia com unidades na Av. Paulista e Tucuruvi. Terapia cognitivo-comportamental e mais.",
        "address": "Av. Paulista, 807, 21º andar - Bela Vista, SP",
    },
    {
        "id": None, "name": "CuidarPsi", "short_name": "CuidarPsi",
        "slug": "cuidarpsi-consolacao",
        "phone": fmt("(11) 98978-8284"), "phone_display": "(11) 98978-8284",
        "email": "clinicacuidarpsi@gmail.com",
        "tagline": "Cuidando da sua saúde mental",
        "description": "Clínica de psicologia na Consolação com atendimento humanizado. Psicoterapia, avaliação psicológica e orientação de carreira.",
        "address": "R. Sergipe, 441 - Consolação, SP",
    },
    {
        "id": None, "name": "Ciclos Terapias", "short_name": "Ciclos Terapias",
        "slug": "ciclos-terapias-tatuape",
        "phone": fmt("(11) 3532-1791"), "phone_display": "(11) 3532-1791",
        "email": "equipe@ciclosterapias.com.br",
        "tagline": "Psicologia e acupuntura no Tatuapé",
        "description": "Clínica de psicologia e acupuntura no Tatuapé desde 2012. Atendimento presencial e online.",
        "address": "R. Martins Pena, 330 - Tatuapé, SP",
    },
    {
        "id": None, "name": "Espaço Psiquê Moema", "short_name": "Espaço Psiquê",
        "slug": "espaco-psique-moema",
        "phone": fmt("(11) 91475-4971"), "phone_display": "(11) 91475-4971",
        "email": "espacopsiquemoema@gmail.com",
        "tagline": "Psicologia ao lado do metrô Moema",
        "description": "Espaço de psicologia em Moema com atendimento acolhedor. Psicoterapia individual, de casal e familiar.",
        "address": "Av. Jamaris, 100 - Sala 508 - Moema, SP",
    },
    {
        "id": None, "name": "Clínica Bem Viver Psicologia", "short_name": "Bem Viver",
        "slug": "clinica-bem-viver-psicologia-tatuape",
        "phone": fmt("(11) 2640-9398"), "phone_display": "(11) 2640-9398",
        "email": "contato@clinicabemviversp.com.br",
        "tagline": "Espaço dedicado à saúde mental",
        "description": "Clínica psicológica no Tatuapé com equipe multidisciplinar. Psicoterapia, fonoaudiologia e avaliação neuropsicológica.",
        "address": "R. Apucarana, 282 - Cj 22 - Tatuapé, SP",
    },
    {
        "id": None, "name": "Psicólogos São Paulo", "short_name": "Psicólogos SP",
        "slug": "psicologos-sao-paulo-centro",
        "phone": fmt("(11) 3000-0000"), "phone_display": "São Paulo",
        "email": "contato@psicologossaopaulo.com.br",
        "tagline": "Encontre seu psicólogo em SP",
        "description": "Rede de psicólogos em São Paulo com atendimento presencial e online em diversos bairros.",
        "address": "São Paulo, SP",
    },
    {
        "id": None, "name": "Assertividade Consultório Psicológico", "short_name": "Assertividade",
        "slug": "assertividade-psicologia-brooklin",
        "phone": fmt("(11) 5102-3493"), "phone_display": "(11) 5102-3493",
        "email": "contato@assertividadebrooklin.com.br",
        "tagline": "Psicologia clínica no Brooklin",
        "description": "Consultório de psicologia no Brooklin com abordagem humanista e cognitivo-comportamental.",
        "address": "R. Guararapes - Brooklin, SP",
    },
    {
        "id": None, "name": "Fernanda De Andrade Psicologia", "short_name": "Fernanda De Andrade",
        "slug": "fernanda-de-andrade-psicologia-vila-clementino",
        "phone": fmt("(13) 97819-5804"), "phone_display": "(13) 97819-5804",
        "email": "psi.fernandadeandrade@outlook.com",
        "tagline": "Psicoterapia com acolhimento e ciência",
        "description": "Consultório de psicologia na Vila Clementino com avaliação nota 5.0. Atendimento presencial e online.",
        "address": "R. Dr. Bacelar, 903 - Vila Clementino, SP",
    },
]

for b in BUSINESSES:
    b["niche"] = "clinic"
    b["menu_items"] = MENU


def test_url(url):
    try:
        result = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-L", "--max-time", "10", url],
            capture_output=True, text=True, timeout=15
        )
        return result.stdout.strip() == "200"
    except:
        return False


def patch_psychology_content(html):
    """Replace beauty/aesthetic content with psychology-specific content."""
    # Services
    html = html.replace(
        '<div class="service-icon">✨</div>\n            <h3>Harmonização Facial</h3>\n            <p>Técnicas avançadas de preenchimento e toxina botulínica para realçar sua beleza natural com naturalidade.</p>',
        '<div class="service-icon">🧠</div>\n            <h3>Psicoterapia Individual</h3>\n            <p>Sessões individuais para autoconhecimento, manejo de ansiedade, depressão e crescimento pessoal.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💎</div>\n            <h3>Tratamentos Corporais</h3>\n            <p>Protocolos exclusivos para modelagem corporal, redução de medidas e firmeza da pele.</p>',
        '<div class="service-icon">💑</div>\n            <h3>Terapia de Casal</h3>\n            <p>Apoio profissional para melhorar a comunicação, resolver conflitos e fortalecer o relacionamento.</p>'
    )
    html = html.replace(
        '<div class="service-icon">🌿</div>\n            <h3>Limpeza de Pele</h3>\n            <p>Limpeza profunda com produtos premium, extrações delicadas e hidratação intensiva.</p>',
        '<div class="service-icon">👶</div>\n            <h3>Psicologia Infantil</h3>\n            <p>Atendimento especializado para crianças com abordagem lúdica, respeitosa e acolhedora.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💆</div>\n            <h3>Rejuvenescimento</h3>\n            <p>Bioestimuladores, microagulhamento e peelings para uma pele mais jovem e luminosa.</p>',
        '<div class="service-icon">💻</div>\n            <h3>Terapia Online</h3>\n            <p>Atendimento remoto com a mesma qualidade do presencial, no conforto da sua casa.</p>'
    )

    # Reviews
    html = html.replace(
        "Resultado incrível! A equipe é super atenciosa e o ambiente transmite muita confiança. Minha pele nunca esteve tão bonita!",
        "Depois de meses de terapia, me sinto uma pessoa completamente diferente. Aprendi a lidar com a ansiedade e me conhecer melhor."
    )
    html = html.replace(
        "Fiz harmonização facial e ficou super natural. As profissionais são extremamente qualificadas e cuidadosas.",
        "A terapia de casal salvou nosso casamento. Aprendemos a nos comunicar melhor e hoje temos um relacionamento muito mais saudável."
    )
    html = html.replace(
        "Melhor clínica de estética que já frequentei! Equipamentos modernos e resultados reais. Recomendo de olhos fechados.",
        "Profissional incrível! Me senti acolhida desde a primeira sessão. Recomendo para quem está passando por um momento difícil."
    )

    # Gallery images
    html = html.replace("https://images.unsplash.com/photo-1629909615957-be38d48fbbe4", "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e")
    html = html.replace("https://images.unsplash.com/photo-1570172619644-dfd03ed5d881", "https://images.unsplash.com/photo-1516585427167-9f4af9627e6c")
    html = html.replace("https://images.unsplash.com/photo-1560750588-73207b1ef5b8", "https://images.unsplash.com/photo-1506126613408-eca07ce68773")
    html = html.replace("https://images.unsplash.com/photo-1519494026892-80bbd2d6fd0d", "https://images.unsplash.com/photo-1588196749597-9ff075ee6b5b")
    html = html.replace("https://images.unsplash.com/photo-1607779097040-26e80aa78e66", "https://images.unsplash.com/photo-1529156069898-49953e39b3ac")
    html = html.replace("https://images.unsplash.com/photo-1516975080664-ed2fc6a32937", "https://images.unsplash.com/photo-1544027993-37dbfe43562a")

    # CTA
    html = html.replace("Agende sua avaliação gratuita", "Agende sua primeira sessão")
    html = html.replace(
        "Conheça nossos tratamentos e descubra o protocolo ideal para você. Primeira consulta sem compromisso.",
        "Dê o primeiro passo para cuidar da sua saúde mental. Primeira sessão com acolhimento e escuta profissional."
    )
    html = html.replace("Agendar Avaliação", "Agendar Sessão")
    html = html.replace("Nossos Tratamentos", "Nossos Serviços")

    return html


def build_email(name, slug):
    mockup_url = f"{APP_URL}/mockup/{slug}"
    subject = f"{name} — fiz uma prévia de site pra vocês (grátis)"
    text_body = f"""Oi, tudo bem?

Me chamo André Almeida, do Seu Negócio. Encontrei a {name} pesquisando na internet e curti muito o trabalho de vocês.

Fiz uma prévia de como ficaria um site profissional para o consultório — totalmente grátis, só pra vocês verem:

{mockup_url}

Além de sites, também ajudo negócios a:

- Aparecer nas primeiras posições do Google (pra quem busca psicólogo na região encontrar vocês primeiro)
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
            <p style="margin:0 0 16px;">Fiz uma pr&eacute;via de como ficaria um <strong>site profissional</strong> para o consult&oacute;rio &mdash; totalmente gr&aacute;tis, s&oacute; pra voc&ecirc;s verem:</p>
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
                <tr><td style="padding:6px 0; font-size:14px;">&#x1F50D; <strong>Aparecer primeiro no Google</strong> &mdash; pra quem busca psic&oacute;logo na regi&atilde;o encontrar voc&ecirc;s</td></tr>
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
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    niche = NICHES["clinic"]

    print("=" * 60)
    print(f"[{datetime.now()}] PSICOLOGIA SP — 10 CLÍNICAS")
    print("=" * 60)

    # Step 1: Insert leads
    print("\n📝 Inserindo leads...")
    for biz in BUSINESSES:
        existing = conn.execute(
            "SELECT id FROM leads WHERE business_name = ? OR email = ?",
            (biz["name"], biz["email"])
        ).fetchone()
        if existing:
            biz["id"] = existing[0]
            print(f"  ↩ {biz['name']} já existe (ID {biz['id']})")
        else:
            cur = conn.execute(
                "INSERT INTO leads (business_name, phone, email, address, category, status) VALUES (?, ?, ?, ?, ?, ?)",
                (biz["name"], biz["phone_display"], biz["email"], biz["address"], "clinica de psicologia", "discovered")
            )
            biz["id"] = cur.lastrowid
            conn.commit()
            print(f"  ✅ {biz['name']} → ID {biz['id']}")

    # Step 2: Generate mockups
    print(f"\n{'='*60}")
    print("GERANDO MOCKUPS...")
    print(f"{'='*60}")
    for biz in BUSINESSES:
        html = generate_mockup(biz, niche)
        html = patch_psychology_content(html)
        filename = f"mockup_{biz['slug']}.html"
        filepath = os.path.join(OUTPUT_DIR, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(html)
        conn.execute(
            "UPDATE leads SET mockup_slug = ?, mockup_url = ? WHERE id = ?",
            (biz["slug"], f"{APP_URL}/mockup/{biz['slug']}", biz["id"])
        )
        conn.commit()
        print(f"  ✅ {filename}")

    # Step 3: Test images
    print(f"\n{'='*60}")
    print("TESTANDO IMAGENS...")
    print(f"{'='*60}")
    total_ok = 0
    total_fail = 0
    for biz in BUSINESSES:
        filepath = os.path.join(OUTPUT_DIR, f"mockup_{biz['slug']}.html")
        with open(filepath, "r", encoding="utf-8") as f:
            html = f.read()
        urls = set(re.findall(r'src="(https://[^"]+)"', html) + re.findall(r"url\(['\"]?(https://[^)'\"\s]+)", html))
        for url in urls:
            if "/track/" in url:
                continue
            if test_url(url):
                total_ok += 1
            else:
                total_fail += 1
                print(f"  ❌ {biz['name']}: {url[:80]}")
                # Auto-fix
                fp = os.path.join(OUTPUT_DIR, f"mockup_{biz['slug']}.html")
                with open(fp, "r", encoding="utf-8") as f:
                    content = f.read()
                content = content.replace(url, "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e?w=500&q=80")
                with open(fp, "w", encoding="utf-8") as f:
                    f.write(content)
                print(f"  🔄 Substituída")

    print(f"✅ OK: {total_ok} | ❌ Corrigidas: {total_fail}")

    # Step 4: Sync DB + mockups to container
    conn.close()
    container_db = os.path.expanduser("~/n8n-local/data/autoprospector/prospector.db")
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)

    # Copy mockups to container
    import glob
    for biz in BUSINESSES:
        src = os.path.join(OUTPUT_DIR, f"mockup_{biz['slug']}.html")
        os.system(f'docker cp "{src}" autoprospector-local:/app/generated_sites/')
    os.system('docker cp prospector.db autoprospector-local:/app/prospector.db')
    print("\n📦 DB + mockups sincronizados com container")

    # Step 5: Test server links
    print(f"\n{'='*60}")
    print("TESTANDO LINKS NO SERVIDOR...")
    print(f"{'='*60}")
    all_ok = True
    for biz in BUSINESSES:
        url = f"{APP_URL}/mockup/{biz['slug']}"
        if test_url(url):
            print(f"  ✅ {biz['slug']}")
        else:
            print(f"  ❌ {biz['slug']}")
            all_ok = False

    if not all_ok:
        print("\n⚠️ Alguns links falharam. Emails serão enviados apenas para os que funcionam.")

    # Step 6: Send emails
    print(f"\n{'='*60}")
    print("ENVIANDO EMAILS...")
    print(f"{'='*60}")
    conn = sqlite3.connect(DB_PATH)
    results = []

    for biz in BUSINESSES:
        url = f"{APP_URL}/mockup/{biz['slug']}"
        if not test_url(url):
            print(f"  ⏭ {biz['name']} — link não funciona")
            results.append({"name": biz["name"], "status": "skipped"})
            continue

        subject, text_body, html_body = build_email(biz["name"], biz["slug"])
        print(f"\n→ {biz['name']} ({biz['email']})")

        try:
            r = resend.Emails.send({
                "from": FROM_EMAIL,
                "to": [biz["email"]],
                "subject": subject,
                "text": text_body,
                "html": html_body,
                "reply_to": "andre@andre-almeida.online",
            })
            print(f"  ✅ Enviado! ID: {r.get('id', 'ok')}")
            results.append({"name": biz["name"], "status": "ok"})

            conn.execute(
                "UPDATE leads SET emails_sent = COALESCE(emails_sent, 0) + 1, last_contact_at = datetime('now'), status = 'contacted' WHERE id = ?",
                (biz["id"],)
            )
            conn.execute(
                "INSERT INTO lead_events (lead_id, event, channel, detail) VALUES (?, ?, ?, ?)",
                (biz["id"], "email_sent", "email", f"To: {biz['email']} | Subject: {subject[:80]}")
            )
            conn.execute(
                "INSERT INTO lead_events (lead_id, event, channel, detail) VALUES (?, ?, ?, ?)",
                (biz["id"], "first_contact", "email", "Mockup personalizado enviado")
            )
            conn.commit()
        except Exception as e:
            print(f"  ❌ ERRO: {e}")
            results.append({"name": biz["name"], "status": f"error: {e}"})

        time.sleep(2)

    conn.close()

    # Final sync
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)
    os.system('docker cp prospector.db autoprospector-local:/app/prospector.db')

    print(f"\n{'='*60}")
    print("RESULTADO FINAL:")
    print(f"{'='*60}")
    ok = sum(1 for r in results if r["status"] == "ok")
    skip = sum(1 for r in results if "skip" in r["status"])
    fail = len(results) - ok - skip
    print(f"✅ Enviados: {ok}")
    print(f"⏭ Pulados: {skip}")
    print(f"❌ Erros: {fail}")
    for r in results:
        icon = "✅" if r["status"] == "ok" else "⏭" if "skip" in r["status"] else "❌"
        print(f"  {icon} {r['name']} — {r['status']}")


if __name__ == "__main__":
    main()
