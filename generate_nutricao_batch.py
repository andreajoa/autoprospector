#!/usr/bin/env python3
"""
Generate mockups + send emails for 9 nutrition clinics in São Paulo.
Uses the 'clinic' niche from generate_mockups.py with nutrition-specific overrides.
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

# ── Verified nutrition images ──
IMG = {
    "consulta": "https://images.unsplash.com/photo-1490645935967-10de6ba17061?w=600&q=80",
    "reeducacao": "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&q=80",
    "esportiva": "https://images.unsplash.com/photo-1517836357463-d25dfeac3438?w=600&q=80",
    "funcional": "https://images.unsplash.com/photo-1498837167922-ddd27525d352?w=600&q=80",
    "emagrecimento": "https://images.unsplash.com/photo-1540189549336-e6e99c3679fe?w=600&q=80",
    "gestante": "https://images.unsplash.com/photo-1609220136736-443140cffec6?w=600&q=80",
}

def fmt(phone):
    digits = re.sub(r"\D", "", phone)
    if not digits.startswith("55"):
        digits = "55" + digits
    return digits

MENU = [
    {"name": "Consulta Nutricional", "desc": "Avaliação completa com plano alimentar individualizado.", "price": "Consulte", "cat": "Clínica", "img": IMG["consulta"]},
    {"name": "Reeducação Alimentar", "desc": "Mudança de hábitos com acompanhamento contínuo e suporte.", "price": "Consulte", "cat": "Clínica", "img": IMG["reeducacao"]},
    {"name": "Nutrição Esportiva", "desc": "Planos para performance, ganho de massa e recuperação.", "price": "Consulte", "cat": "Esportiva", "img": IMG["esportiva"]},
    {"name": "Nutrição Funcional", "desc": "Abordagem integrativa focada em saúde e qualidade de vida.", "price": "Consulte", "cat": "Funcional", "img": IMG["funcional"]},
    {"name": "Emagrecimento Saudável", "desc": "Perda de peso sem dietas restritivas, com resultado duradouro.", "price": "Consulte", "cat": "Clínica", "img": IMG["emagrecimento"]},
    {"name": "Nutrição Gestante", "desc": "Acompanhamento nutricional para gestantes e lactantes.", "price": "Consulte", "cat": "Materno", "img": IMG["gestante"]},
]

BUSINESSES = [
    {
        "id": None, "name": "Corpus Nutri", "short_name": "Corpus Nutri",
        "slug": "corpus-nutri-tatuape",
        "phone": fmt("(11) 2297-7476"), "phone_display": "(11) 2297-7476",
        "email": "atendimento@corpusnutri.com.br",
        "tagline": "Nutrição especializada para sua saúde",
        "description": "Clínica de nutrição especializada no Tatuapé e Av. Paulista. Atendimento personalizado e resultados reais.",
        "address": "R. Tuiuti, 2009 - 1º andar - Tatuapé, SP",
    },
    {
        "id": None, "name": "GANEP Nutrição", "short_name": "GANEP",
        "slug": "ganep-nutricao-bela-vista",
        "phone": fmt("(11) 3288-8367"), "phone_display": "(11) 3288-8367",
        "email": "consultorio@ganep.com.br",
        "tagline": "Referência em nutrição clínica",
        "description": "Uma das clínicas mais tradicionais de nutrição de São Paulo, na Bela Vista. Equipe multidisciplinar de excelência.",
        "address": "Praça Amadeu Amaral, 27 - 8º andar - Bela Vista, SP",
    },
    {
        "id": None, "name": "Dietnet Nutrição", "short_name": "Dietnet",
        "slug": "dietnet-nutricao-itaim-bibi",
        "phone": fmt("(11) 3582-0660"), "phone_display": "(11) 3582-0660",
        "email": "contato@dietnet.com.br",
        "tagline": "Nutrição inteligente no Itaim",
        "description": "Clínica de nutrição no Itaim Bibi, próxima ao metrô Faria Lima. Planos alimentares personalizados.",
        "address": "R. Tabapuã, 500 - cj 52 - Itaim Bibi, SP",
    },
    {
        "id": None, "name": "Cantinho da Nutri", "short_name": "Cantinho da Nutri",
        "slug": "cantinho-da-nutri-vila-conceicao",
        "phone": fmt("(11) 99801-0101"), "phone_display": "(11) 99801-0101",
        "email": "consulta@cantinhodanutri.com.br",
        "tagline": "Nutrição esportiva com carinho e ciência",
        "description": "Consultório de nutrição esportiva na Vila Conceição com atendimento humanizado e baseado em evidências.",
        "address": "R. João Cachoeira, 1755 - Vila Conceição, SP",
    },
    {
        "id": None, "name": "Dra. Bianca Magnelli Nutrição", "short_name": "Dra. Bianca Magnelli",
        "slug": "dra-bianca-magnelli-nutricao-moema",
        "phone": fmt("(11) 5535-3242"), "phone_display": "(11) 5535-3242",
        "email": "nutricionista@nutricionistasp.com",
        "tagline": "Nutrição esportiva em Moema",
        "description": "Nutricionista esportiva em Moema, próxima ao metrô Eucaliptos. Atendimento individualizado para performance.",
        "address": "Av. Moaci, 857 - Moema, SP",
    },
    {
        "id": None, "name": "Ana Paula Fernandes Nutrição", "short_name": "Ana Paula Fernandes",
        "slug": "ana-paula-fernandes-nutricao-pinheiros",
        "phone": fmt("(24) 97401-4255"), "phone_display": "(24) 97401-4255",
        "email": "atendimento@nutrianafernandes.com.br",
        "tagline": "Emagrecimento sustentável e saudável",
        "description": "Nutricionista em Pinheiros com 12 anos de experiência. Especialista em emagrecimento sustentável sem dietas restritivas.",
        "address": "R. Amália de Noronha, 151 - Pinheiros, SP",
    },
    {
        "id": None, "name": "Veronica Guerzoni Nutri Comportamental", "short_name": "Veronica Guerzoni",
        "slug": "veronica-guerzoni-nutri-comportamental",
        "phone": fmt("(11) 92618-0607"), "phone_display": "(11) 92618-0607",
        "email": "nutri.veguerzoni@gmail.com",
        "tagline": "Nutrição comportamental que transforma",
        "description": "Nutricionista comportamental com consultórios em Moema, Pinheiros e Alphaville. Abordagem que vai além da dieta.",
        "address": "Av. dos Carinás, 185 - 2º andar - Moema, SP",
    },
    {
        "id": None, "name": "Roberta Airoldi Nutrição Clínica", "short_name": "Roberta Airoldi",
        "slug": "roberta-airoldi-nutricao-itaim",
        "phone": fmt("(11) 98244-1180"), "phone_display": "(11) 98244-1180",
        "email": "nutrirobertaairoldi@gmail.com",
        "tagline": "Nutrição clínica integrada",
        "description": "Nutricionista clínica integrada no Itaim Bibi. Atendimento presencial e online com acompanhamento contínuo.",
        "address": "R. Joaquim Floriano, 413 - 9º andar - Itaim Bibi, SP",
    },
    {
        "id": None, "name": "São Paulo Nutricionista", "short_name": "SP Nutricionista",
        "slug": "sao-paulo-nutricionista-centro",
        "phone": fmt("(11) 95213-7463"), "phone_display": "(11) 95213-7463",
        "email": "contato@saopaulonutricionista.com.br",
        "tagline": "Nutrição personalizada no coração de SP",
        "description": "Referência em nutrição clínica no centro de São Paulo. Emagrecimento, nutrição esportiva e funcional.",
        "address": "Centro, São Paulo, SP",
    },
]

# Add niche and menu to all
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


def patch_nutrition_services(html, wa_link):
    """Replace beauty salon services with nutrition-specific services in the generated HTML."""
    old_services = '''<div class="service-icon">✨</div>
            <h3>Harmonização Facial</h3>
            <p>Técnicas avançadas de preenchimento e toxina botulínica para realçar sua beleza natural com naturalidade.</p>'''
    new_services = '''<div class="service-icon">🥗</div>
            <h3>Consulta Nutricional</h3>
            <p>Avaliação completa do seu perfil com plano alimentar individualizado e acompanhamento contínuo.</p>'''
    html = html.replace(old_services, new_services)

    old2 = '''<div class="service-icon">💎</div>
            <h3>Tratamentos Corporais</h3>
            <p>Protocolos exclusivos para modelagem corporal, redução de medidas e firmeza da pele.</p>'''
    new2 = '''<div class="service-icon">🏋️</div>
            <h3>Nutrição Esportiva</h3>
            <p>Planos para performance, ganho de massa muscular, recuperação e melhora da composição corporal.</p>'''
    html = html.replace(old2, new2)

    old3 = '''<div class="service-icon">🌿</div>
            <h3>Limpeza de Pele</h3>
            <p>Limpeza profunda com produtos premium, extrações delicadas e hidratação intensiva.</p>'''
    new3 = '''<div class="service-icon">🌿</div>
            <h3>Nutrição Funcional</h3>
            <p>Abordagem integrativa focada em saúde intestinal, imunidade e qualidade de vida.</p>'''
    html = html.replace(old3, new3)

    old4 = '''<div class="service-icon">💆</div>
            <h3>Rejuvenescimento</h3>
            <p>Bioestimuladores, microagulhamento e peelings para uma pele mais jovem e luminosa.</p>'''
    new4 = '''<div class="service-icon">⚖️</div>
            <h3>Emagrecimento Saudável</h3>
            <p>Perda de peso sustentável sem dietas restritivas. Reeducação alimentar com resultados duradouros.</p>'''
    html = html.replace(old4, new4)

    # Replace beauty reviews
    html = html.replace(
        "Resultado incrível! A equipe é super atenciosa e o ambiente transmite muita confiança. Minha pele nunca esteve tão bonita!",
        "Mudou minha relação com a comida! Emagreci 12kg sem passar fome e sem dietas malucas. Atendimento nota 10!"
    )
    html = html.replace(
        "Fiz harmonização facial e ficou super natural. As profissionais são extremamente qualificadas e cuidadosas.",
        "Minha performance no treino melhorou muito depois que comecei o acompanhamento nutricional. Super recomendo!"
    )
    html = html.replace(
        "Melhor clínica de estética que já frequentei! Equipamentos modernos e resultados reais. Recomendo de olhos fechados.",
        "Profissional incrível! Me ajudou a entender meu corpo e montar um plano alimentar que realmente funciona no meu dia a dia."
    )

    # Replace beauty gallery images with nutrition ones
    html = html.replace(
        "https://images.unsplash.com/photo-1629909615957-be38d48fbbe4",
        "https://images.unsplash.com/photo-1490645935967-10de6ba17061"
    )
    html = html.replace(
        "https://images.unsplash.com/photo-1570172619644-dfd03ed5d881",
        "https://images.unsplash.com/photo-1512621776951-a57141f2eefd"
    )
    html = html.replace(
        "https://images.unsplash.com/photo-1560750588-73207b1ef5b8",
        "https://images.unsplash.com/photo-1498837167922-ddd27525d352"
    )
    html = html.replace(
        "https://images.unsplash.com/photo-1519494026892-80bbd2d6fd0d",
        "https://images.unsplash.com/photo-1540189549336-e6e99c3679fe"
    )
    html = html.replace(
        "https://images.unsplash.com/photo-1607779097040-26e80aa78e66",
        "https://images.unsplash.com/photo-1543362906-acfc16c67564"
    )
    html = html.replace(
        "https://images.unsplash.com/photo-1516975080664-ed2fc6a32937",
        "https://images.unsplash.com/photo-1505576399279-0d754c0ce141"
    )

    # Fix CTA text
    html = html.replace("Agende sua avaliação gratuita", "Agende sua consulta nutricional")
    html = html.replace(
        "Conheça nossos tratamentos e descubra o protocolo ideal para você. Primeira consulta sem compromisso.",
        "Conheça nossas abordagens nutricionais e descubra o plano ideal para você. Primeira consulta sem compromisso."
    )
    html = html.replace("Agendar Avaliação", "Agendar Consulta")

    # Replace "Nossos Tratamentos" → "Nossos Serviços"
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

- Aparecer nas primeiras posições do Google (pra quem busca nutricionista na região encontrar vocês primeiro)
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
                <tr><td style="padding:6px 0; font-size:14px;">&#x1F50D; <strong>Aparecer primeiro no Google</strong> &mdash; pra quem busca nutricionista na regi&atilde;o encontrar voc&ecirc;s</td></tr>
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
    print(f"[{datetime.now()}] NUTRIÇÃO SP — 9 CLÍNICAS")
    print("=" * 60)

    # ── Step 1: Insert leads into DB ──
    print("\n📝 Inserindo leads no banco...")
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
                (biz["name"], biz["phone_display"], biz["email"], biz["address"], "clinica de nutricao", "discovered")
            )
            biz["id"] = cur.lastrowid
            conn.commit()
            print(f"  ✅ {biz['name']} → ID {biz['id']}")

    # ── Step 2: Generate mockups ──
    print(f"\n{'='*60}")
    print("GERANDO MOCKUPS...")
    print(f"{'='*60}")
    for biz in BUSINESSES:
        html = generate_mockup(biz, niche)
        wa_link = f"https://wa.me/{biz['phone']}?text=Olá! Vi o site e gostaria de saber mais."
        html = patch_nutrition_services(html, wa_link)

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

    # ── Step 3: Test images ──
    print(f"\n{'='*60}")
    print("TESTANDO IMAGENS NOS MOCKUPS...")
    print(f"{'='*60}")
    total_ok = 0
    total_fail = 0
    failures = []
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
                failures.append((biz["name"], url))
                print(f"  ❌ {biz['name']}: {url[:80]}")

    print(f"✅ OK: {total_ok} | ❌ Broken: {total_fail}")
    if failures:
        print("\n⚠️ IMAGENS QUEBRADAS encontradas! Corrigindo...")
        # Replace broken images with verified alternatives
        for biz_name, broken_url in failures:
            for biz in BUSINESSES:
                if biz["name"] == biz_name:
                    fp = os.path.join(OUTPUT_DIR, f"mockup_{biz['slug']}.html")
                    with open(fp, "r", encoding="utf-8") as f:
                        content = f.read()
                    # Replace with a safe fallback
                    content = content.replace(broken_url, "https://images.unsplash.com/photo-1490645935967-10de6ba17061?w=500&q=80")
                    with open(fp, "w", encoding="utf-8") as f:
                        f.write(content)
                    print(f"  🔄 Substituída em {biz['name']}")

    # ── Step 4: Sync DB ──
    container_db = os.path.expanduser("~/n8n-local/data/autoprospector/prospector.db")
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)
        print("\n📦 DB sincronizado com container")

    # ── Step 5: Test mockup URLs ──
    print(f"\n{'='*60}")
    print("TESTANDO LINKS NO SERVIDOR...")
    print(f"{'='*60}")
    all_links_ok = True
    working_slugs = []
    for biz in BUSINESSES:
        url = f"{APP_URL}/mockup/{biz['slug']}"
        if test_url(url):
            print(f"  ✅ {biz['slug']}")
            working_slugs.append(biz["slug"])
        else:
            print(f"  ❌ {biz['slug']} — NÃO está no servidor ainda")
            all_links_ok = False

    if not all_links_ok:
        print("\n⚠️ Alguns links não estão no servidor ainda.")
        print("    Os mockups foram gerados em generated_sites/")
        print("    Faça deploy e depois rode o envio de emails separadamente.")

    # ── Step 6: Send emails (only for working links) ──
    print(f"\n{'='*60}")
    print("ENVIANDO EMAILS...")
    print(f"{'='*60}")
    results = []

    for biz in BUSINESSES:
        if biz["slug"] not in working_slugs:
            print(f"  ⏭ {biz['name']} — link não funciona, pulando")
            results.append({"id": biz["id"], "name": biz["name"], "status": "skipped (link down)"})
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
            results.append({"id": biz["id"], "name": biz["name"], "status": "ok"})

            conn.execute(
                "UPDATE leads SET emails_sent = COALESCE(emails_sent, 0) + 1, last_contact_at = datetime('now'), status = 'contacted' WHERE id = ?",
                (biz["id"],)
            )
            conn.commit()

            # Log event
            conn.execute(
                "INSERT INTO lead_events (lead_id, event, channel, detail) VALUES (?, ?, ?, ?)",
                (biz["id"], "email_sent", "email",
                 f"To: {biz['email']} | Subject: {subject[:80]}")
            )
            conn.execute(
                "INSERT INTO lead_events (lead_id, event, channel, detail) VALUES (?, ?, ?, ?)",
                (biz["id"], "first_contact", "email", "Mockup personalizado enviado")
            )
            conn.commit()

        except Exception as e:
            print(f"  ❌ ERRO: {e}")
            results.append({"id": biz["id"], "name": biz["name"], "status": f"error: {e}"})

        time.sleep(2)

    conn.close()

    # Sync again after emails
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)

    # ── Summary ──
    print(f"\n{'='*60}")
    print("RESULTADO FINAL:")
    print(f"{'='*60}")
    ok = sum(1 for r in results if r["status"] == "ok")
    skip = sum(1 for r in results if "skipped" in r["status"])
    fail = sum(1 for r in results if r["status"] not in ("ok",) and "skipped" not in r["status"])
    print(f"✅ Enviados: {ok}")
    print(f"⏭ Pulados: {skip}")
    print(f"❌ Erros: {fail}")
    for r in results:
        icon = "✅" if r["status"] == "ok" else "⏭" if "skipped" in r["status"] else "❌"
        print(f"  {icon} {r['name']} — {r['status']}")


if __name__ == "__main__":
    main()
