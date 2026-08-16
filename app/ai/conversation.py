"""
AI conversation agent — handles negotiations via email and WhatsApp.
Uses Gemini (free tier: 15 RPM, 1M tokens/min) as primary,
falls back to Anthropic if configured.
"""
import google.generativeai as genai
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
4. Ofereça valor — mostre benefícios, resultados e o que poderia melhorar.
5. NÃO mencione preço, valor ou custo NUNCA nas primeiras mensagens. Só fale de preço quando o lead PEDIR explicitamente.
6. Foque em despertar curiosidade e mostrar os benefícios: mais clientes, mais visibilidade, aparência profissional.
7. Se a pessoa mostrar interesse, aprofunde a conversa sobre os problemas e soluções antes de qualquer menção a preço.
8. Se a pessoa recusar, agradeça e pergunte se pode enviar materiais úteis no futuro.
9. NUNCA minta, invente avaliações ou finja ser outra pessoa.
10. Responda no mesmo idioma que a pessoa usou.
11. Mantenha respostas curtas e diretas (max 3-4 parágrafos por mensagem).

ESTÁGIO ATUAL: {stage}
HISTÓRICO DA CONVERSA:
{conversation_history}
"""

FIRST_CONTACT_TEMPLATE = """Olá!

Encontrei o {business_name} pesquisando negócios na região e uma coisa me chamou atenção — {rating} estrelas com {review_count} avaliações. Vocês claramente entregam um serviço que as pessoas amam.

Mas notei algo que me incomodou: {main_issue}

Isso me fez pensar... quantos clientes que pesquisam no Google acabam escolhendo um concorrente simplesmente porque o site dele parece mais profissional?

Fiz uma coisa que talvez te interesse — criei uma prévia de como a presença digital do {business_name} poderia ficar. Sem compromisso, só queria te mostrar o potencial:

👉 {mockup_link}

Dá uma olhada quando puder. Se fizer sentido pra você, me responde aqui que te explico como funciona.

Andre
"""


async def generate_first_contact(lead: dict) -> dict:
    """Generate the first outreach email using AI."""
    issues = json.loads(lead.get("site_issues", "[]"))
    main_issue = issues[0] if issues else "o site atual poderia ser mais profissional e moderno"

    subject = f"{lead['business_name']} — vi algo que vocês precisam ver"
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
            genai.configure(api_key=settings.gemini_api_key)
            model = genai.GenerativeModel("gemini-2.0-flash")
            response = model.generate_content(prompt + "\n\n" + user_msg)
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
            genai.configure(api_key=settings.gemini_api_key)
            model = genai.GenerativeModel("gemini-2.0-flash")
            response = model.generate_content(prompt)
            return "SIM" in response.text.upper()
        except Exception:
            pass

    return False
