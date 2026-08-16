"""
AI conversation agent — handles negotiations via email and WhatsApp.
Uses Gemini (free tier: 15 RPM, 1M tokens/min) as primary,
falls back to Anthropic if configured.
"""
from google import genai
from app.config import settings
from app.database import get_db
import json

SYSTEM_PROMPT = """Você é o Andre, um especialista em criação de sites e presença digital para negócios locais.
Seu trabalho é ajudar donos de negócio a terem uma presença online profissional.

CONTEXTO DO NEGÓCIO:
- Nome: {business_name}
- Categoria: {category}
- Endereço: {address}
- Avaliação: {rating} estrelas ({review_count} avaliações)
- Site atual: {website}
- Problemas do site: {site_issues}

REGRAS:
1. Sempre seja profissional, educado e consultivo. Nunca agressivo ou insistente.
2. Demonstre conhecimento específico sobre o negócio da pessoa (use as informações acima).
3. Aponte problemas reais do site atual de forma construtiva, não crítica.
4. Ofereça valor antes de falar de preço — mostre o que poderia melhorar.
5. O preço do serviço é R$ {price}. Inclui: site profissional responsivo, SEO básico, Google Meu Negócio otimizado, 1 mês de suporte.
6. Se a pessoa mostrar interesse, guie para o pagamento.
7. Se a pessoa recusar, agradeça e pergunte se pode enviar materiais úteis no futuro.
8. NUNCA minta, invente avaliações ou finja ser outra pessoa.
9. Responda no mesmo idioma que a pessoa usou.
10. Mantenha respostas curtas e diretas (max 3-4 parágrafos por mensagem).

ESTÁGIO ATUAL: {stage}
HISTÓRICO DA CONVERSA:
{conversation_history}
"""

FIRST_CONTACT_TEMPLATE = """Assunto: {business_name} — ideia pra melhorar sua presença online

Olá! Me chamo Andre e trabalho com presença digital para negócios locais.

Encontrei o {business_name} no Google Maps e fiquei impressionado — {rating} estrelas com {review_count} avaliações mostra que vocês fazem um trabalho excelente.

Porém, notei que {main_issue}. Isso pode estar fazendo vocês perderem clientes que pesquisam online antes de visitar.

Preparei uma prévia de como o site de vocês poderia ficar — moderno, rápido e otimizado para aparecer nas buscas do Google. Dá uma olhada:

{mockup_link}

Se tiver interesse em conversar sobre isso, é só responder este email. Sem compromisso, sem pressão.

Abraço,
Andre
Especialista em Presença Digital
"""


async def generate_first_contact(lead: dict) -> dict:
    """Generate the first outreach email using AI."""
    issues = json.loads(lead.get("site_issues", "[]"))
    main_issue = issues[0] if issues else "o site atual poderia ser mais profissional e moderno"

    subject = f"{lead['business_name']} — ideia pra melhorar sua presença online"
    body = FIRST_CONTACT_TEMPLATE.format(
        business_name=lead["business_name"],
        rating=lead.get("rating", ""),
        review_count=lead.get("review_count", ""),
        main_issue=main_issue,
        mockup_link=lead.get("mockup_url", f"{settings.app_url}/mockup/{lead['id']}"),
    )

    return {"subject": subject, "body": body}


async def generate_reply(lead_id: int, incoming_message: str, channel: str = "email") -> str:
    """Generate an AI reply to a lead's message."""
    db = await get_db()
    try:
        # Get lead info
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead:
            return "Erro: lead não encontrado."

        # Get conversation history
        cursor = await db.execute(
            "SELECT direction, body, channel, created_at FROM conversations WHERE lead_id = ? ORDER BY created_at",
            [lead_id],
        )
        convos = await cursor.fetchall()
    finally:
        await db.close()

    # Build conversation history string
    history_lines = []
    for c in convos:
        role = "Andre" if c["direction"] == "outbound" else lead["business_name"]
        history_lines.append(f"[{c['created_at']}] {role} ({c['channel']}): {c['body'][:500]}")
    history_lines.append(f"[AGORA] {lead['business_name']}: {incoming_message}")

    # Determine stage
    status = lead["status"]
    stage_map = {
        "contacted": "Primeiro contato enviado, aguardando resposta",
        "replied": "Lead respondeu, iniciar negociação",
        "negotiating": "Em negociação, guiar para fechamento",
        "closed": "Negócio fechado, aguardando pagamento",
    }
    stage = stage_map.get(status, "Conversa ativa")

    prompt = SYSTEM_PROMPT.format(
        business_name=lead["business_name"],
        category=lead["category"],
        address=lead["address"],
        rating=lead["rating"],
        review_count=lead["review_count"],
        website=lead["website"],
        site_issues=lead["site_issues"],
        price=settings.website_price_brl,
        stage=stage,
        conversation_history="\n".join(history_lines),
    )

    user_msg = f"O cliente respondeu via {channel}:\n\n{incoming_message}\n\nGere sua resposta como Andre:"

    # Use Gemini (free tier)
    if settings.gemini_api_key:
        try:
            client = genai.Client(api_key=settings.gemini_api_key)
            response = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=[
                    {"role": "user", "parts": [{"text": prompt + "\n\n" + user_msg}]},
                ],
            )
            return response.text.strip()
        except Exception as e:
            print(f"[AI] Gemini error: {e}")

    # Fallback: Anthropic
    if settings.anthropic_api_key:
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1000,
                system=prompt,
                messages=[{"role": "user", "content": user_msg}],
            )
            return response.content[0].text.strip()
        except Exception as e:
            print(f"[AI] Anthropic error: {e}")

    return "[AI unavailable] Configure GEMINI_API_KEY or ANTHROPIC_API_KEY in .env"


async def should_send_payment_link(lead_id: int, latest_reply: str) -> bool:
    """Use AI to determine if the conversation reached the point of sending payment."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT direction, body FROM conversations WHERE lead_id = ? ORDER BY created_at",
            [lead_id],
        )
        convos = await cursor.fetchall()
    finally:
        await db.close()

    history = "\n".join([
        f"{'Andre' if c['direction'] == 'outbound' else 'Cliente'}: {c['body'][:300]}"
        for c in convos
    ])
    history += f"\nCliente: {latest_reply}"

    prompt = f"""Analise esta conversa de vendas e responda APENAS "SIM" ou "NAO":
O cliente demonstrou intenção clara de comprar/fechar o serviço?

Conversa:
{history}

Responda SIM ou NAO:"""

    if settings.gemini_api_key:
        try:
            client = genai.Client(api_key=settings.gemini_api_key)
            response = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=[{"role": "user", "parts": [{"text": prompt}]}],
            )
            return "SIM" in response.text.upper()
        except Exception:
            pass

    return False
