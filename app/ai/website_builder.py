"""
Auto website builder — generates truly UNIQUE websites per business.
Analyzes the original site deeply, preserves brand identity, modernizes design.
Each generated website is one-of-a-kind — no templates, no cookie-cutter layouts.
"""
import os
import json
import re
import secrets
import string
from datetime import datetime
from urllib.parse import urljoin
import httpx
from bs4 import BeautifulSoup
import google.generativeai as genai
from app.config import settings
from app.database import get_db, update_lead_status, add_conversation


# ── Website Analyzer ──────────────────────────────────────────
# Deep analysis of the original website to understand brand identity

def _normalize_hex(color: str) -> str | None:
    """Normalize a CSS color to 6-digit hex. Returns None for transparent/invalid."""
    color = color.strip().lower()
    if color.startswith("#"):
        hex_val = color[1:]
        if len(hex_val) == 3:
            hex_val = "".join(c * 2 for c in hex_val)
        if len(hex_val) == 6 and all(c in "0123456789abcdef" for c in hex_val):
            return f"#{hex_val}"
    elif color.startswith("rgb"):
        nums = re.findall(r'[\d.]+', color)
        if len(nums) >= 3:
            if color.startswith("rgba") and len(nums) >= 4 and float(nums[3]) < 0.1:
                return None  # transparent
            try:
                r, g, b = int(float(nums[0])), int(float(nums[1])), int(float(nums[2]))
                return f"#{r:02x}{g:02x}{b:02x}"
            except (ValueError, IndexError):
                pass
    return None


def _extract_color_palette(colors_raw: list[str]) -> dict:
    """
    From a raw list of CSS colors, identify the brand palette:
    primary, secondary, accent, background, text colors.
    Uses frequency analysis + color classification.
    """
    # Normalize all colors
    hex_counts = {}
    for c in colors_raw:
        h = _normalize_hex(c)
        if h:
            hex_counts[h] = hex_counts.get(h, 0) + 1

    # Remove near-black (#000-#222), near-white (#eee-#fff), and grays
    brand_colors = {}
    bg_colors = {}
    text_colors = {}

    for h, count in hex_counts.items():
        r, g, b = int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)
        luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
        saturation = (max(r, g, b) - min(r, g, b)) / max(max(r, g, b), 1)

        if luminance > 0.92:
            bg_colors[h] = count  # very light → background candidate
        elif luminance < 0.15:
            text_colors[h] = count  # very dark → text candidate
        elif saturation < 0.1:
            pass  # gray → skip
        else:
            brand_colors[h] = count  # chromatic → brand color

    # Sort brand colors by frequency
    sorted_brand = sorted(brand_colors.items(), key=lambda x: -x[1])

    palette = {
        "primary": sorted_brand[0][0] if len(sorted_brand) > 0 else None,
        "secondary": sorted_brand[1][0] if len(sorted_brand) > 1 else None,
        "accent": sorted_brand[2][0] if len(sorted_brand) > 2 else None,
        "background": max(bg_colors, key=bg_colors.get) if bg_colors else "#ffffff",
        "text": max(text_colors, key=text_colors.get) if text_colors else "#1a1a1a",
        "all_brand_colors": [c for c, _ in sorted_brand[:8]],
    }
    return palette


def _extract_google_fonts(html: str, fonts_css: list[str]) -> list[dict]:
    """
    Extract Google Fonts used on the site.
    Returns list of {name, url, role} where role is 'heading' or 'body' (guessed).
    """
    fonts = []
    seen = set()

    # From Google Fonts @import or <link>
    gf_pattern = r'fonts\.googleapis\.com/css2?\?family=([^&"\s]+)'
    matches = re.findall(gf_pattern, html)
    for match in matches:
        families = match.split("|")
        for fam in families:
            name = fam.split(":")[0].replace("+", " ")
            if name not in seen:
                seen.add(name)
                fonts.append({"name": name, "import_slug": fam})

    # From font-family declarations in CSS
    for font_str in fonts_css:
        for part in font_str.split(","):
            name = part.strip().strip("'\"")
            # Skip generic families
            if name.lower() in ("serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui",
                                "-apple-system", "blinkmacsystemfont", "segoe ui", "roboto",
                                "helvetica neue", "helvetica", "arial", "inherit"):
                continue
            if name and name not in seen:
                seen.add(name)
                fonts.append({"name": name, "import_slug": name.replace(" ", "+")})

    # Guess roles: first font = heading, rest = body
    for i, f in enumerate(fonts):
        f["role"] = "heading" if i == 0 else "body"

    return fonts[:6]


async def analyze_reference_images(image_paths: list[str]) -> dict:
    """
    Analyze uploaded reference images (screenshots, flyers, product photos)
    using Gemini Vision to extract: niche, products, colors, style, text.
    Used for businesses without a website.
    """
    analysis = {
        "has_site": False,
        "has_reference": True,
        "detected_niche": "",
        "detected_products": [],
        "detected_colors": [],
        "detected_style": "",
        "detected_text": "",
        "text_content": "",
        "title": "",
        "meta_description": "",
        "sections": [],
        "palette": {},
        "colors_raw": [],
        "fonts": [],
        "fonts_import_url": "",
        "style_vibe": "",
        "nav_items": [],
        "has_gallery": False,
        "has_menu": False,
        "has_events": False,
        "has_history": False,
        "has_testimonials": False,
        "has_social": [],
        "layout_style": "",
        "image_count": len(image_paths),
    }

    if not image_paths or not settings.gemini_api_key:
        return analysis

    try:
        genai.configure(api_key=settings.gemini_api_key)
        model = genai.GenerativeModel("gemini-2.0-flash")

        # Build content parts: prompt + all images
        parts = []
        parts.append("""Analise estas imagens de referência de um negócio. São screenshots, fotos de produtos, flyers ou posts de redes sociais.

Retorne um JSON com estas informações extraídas das imagens:
{
  "niche": "tipo exato do negócio (ex: pizzaria, salão de beleza, loja de roupas, pet shop, etc)",
  "business_name": "nome do negócio se visível nas imagens",
  "products": ["lista de produtos/serviços visíveis nas imagens"],
  "colors": ["#hex1", "#hex2", "#hex3", ...] — as cores dominantes que aparecem nas imagens,
  "style": "descrição do estilo visual (moderno, rústico, luxuoso, casual, minimalista, etc)",
  "text_content": "todo o texto legível nas imagens, separado por newlines",
  "has_menu": true/false — se parece ter cardápio ou lista de preços,
  "has_products_grid": true/false — se tem grade de produtos visível,
  "suggested_sections": ["sobre", "produtos", "galeria", "contato", etc] — seções recomendadas pro site,
  "mood": "descrição da atmosfera/mood (aconchegante, profissional, divertido, elegante, etc)",
  "target_audience": "público alvo provável"
}

Retorne APENAS o JSON, sem explicação.""")

        for img_path in image_paths[:5]:  # max 5 images
            with open(img_path, "rb") as f:
                img_data = f.read()
            # Detect mime type
            mime = "image/jpeg"
            if img_path.lower().endswith(".png"):
                mime = "image/png"
            elif img_path.lower().endswith(".webp"):
                mime = "image/webp"
            parts.append({"mime_type": mime, "data": img_data})

        response = model.generate_content(parts)
        text = response.text.strip()

        # Parse JSON from response
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        data = json.loads(text)

        analysis["detected_niche"] = data.get("niche", "")
        analysis["detected_products"] = data.get("products", [])
        analysis["detected_style"] = data.get("style", "")
        analysis["detected_text"] = data.get("text_content", "")
        analysis["text_content"] = data.get("text_content", "")
        analysis["style_vibe"] = data.get("mood", data.get("style", ""))

        if data.get("business_name"):
            analysis["title"] = data["business_name"]

        if data.get("has_menu"):
            analysis["has_menu"] = True
        if data.get("has_products_grid"):
            analysis["has_gallery"] = True

        analysis["sections"] = data.get("suggested_sections", [])

        # Build palette from detected colors
        detected_hex = data.get("colors", [])
        if detected_hex:
            analysis["colors_raw"] = detected_hex
            analysis["palette"] = _extract_color_palette(detected_hex)

        print(f"[ReferenceAnalyzer] Detected niche: {analysis['detected_niche']}, "
              f"products: {len(analysis['detected_products'])}, "
              f"colors: {len(detected_hex)}")

    except Exception as e:
        print(f"[ReferenceAnalyzer] Error analyzing images: {e}")

    return analysis


async def analyze_original_site(url: str) -> dict:
    """
    Deep-analyze the original website to extract brand DNA:
    exact color palette, fonts, structure, identity, psychology.
    """
    analysis = {
        "has_site": False,
        "text_content": "",
        "title": "",
        "meta_description": "",
        "sections": [],
        "palette": {},           # structured: primary, secondary, accent, bg, text
        "colors_raw": [],        # raw CSS colors found
        "fonts": [],             # [{name, import_slug, role}]
        "fonts_import_url": "",  # ready-to-use Google Fonts URL
        "style_vibe": "",
        "nav_items": [],
        "has_gallery": False,
        "has_menu": False,
        "has_events": False,
        "has_history": False,
        "has_testimonials": False,
        "has_social": [],
        "layout_style": "",
        "image_count": 0,
    }

    if not url:
        return analysis

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        }
        async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers=headers) as client:
            resp = await client.get(url)
            if resp.status_code >= 400:
                return analysis

            html = resp.text
            soup = BeautifulSoup(html, "lxml")
            analysis["has_site"] = True

            # Title and meta
            title_tag = soup.find("title")
            analysis["title"] = title_tag.text.strip() if title_tag else ""
            meta = soup.find("meta", attrs={"name": "description"})
            analysis["meta_description"] = meta.get("content", "") if meta else ""

            # Navigation items — reveals what the owner considers important
            for nav in soup.find_all(["nav", "header"]):
                for link in nav.find_all("a"):
                    text = link.get_text(strip=True)
                    if text and 2 < len(text) < 40:
                        analysis["nav_items"].append(text)
            # Deduplicate while preserving order
            seen_nav = set()
            analysis["nav_items"] = [x for x in analysis["nav_items"] if not (x in seen_nav or seen_nav.add(x))]

            # ── Extract ALL CSS colors ─────────────────────────
            colors_raw = []
            color_pattern = r'#[0-9a-fA-F]{3,8}|rgba?\([^)]+\)'

            for el in soup.find_all(style=True):
                colors_raw.extend(re.findall(color_pattern, el["style"]))
            for style_tag in soup.find_all("style"):
                colors_raw.extend(re.findall(color_pattern, style_tag.text))
            # Also from linked CSS files (first one only, to not timeout)
            for link in soup.find_all("link", rel="stylesheet"):
                href = link.get("href")
                if href:
                    try:
                        css_resp = await client.get(urljoin(str(resp.url), href), timeout=8)
                        if css_resp.status_code == 200:
                            colors_raw.extend(re.findall(color_pattern, css_resp.text))
                            break  # just first CSS file
                    except Exception:
                        pass

            analysis["colors_raw"] = colors_raw
            analysis["palette"] = _extract_color_palette(colors_raw)

            # ── Extract fonts ──────────────────────────────────
            fonts_css = []
            font_pattern = r'font-family:\s*([^;}{]+)'
            for style_tag in soup.find_all("style"):
                fonts_css.extend(re.findall(font_pattern, style_tag.text))
            for el in soup.find_all(style=True):
                fonts_css.extend(re.findall(font_pattern, el["style"]))

            analysis["fonts"] = _extract_google_fonts(html, fonts_css)
            if analysis["fonts"]:
                slugs = [f["import_slug"] for f in analysis["fonts"][:3]]
                analysis["fonts_import_url"] = f"https://fonts.googleapis.com/css2?family={'&family='.join(slugs)}&display=swap"

            # Count images
            analysis["image_count"] = len(soup.find_all("img"))

            # Detect key sections
            full_text = soup.get_text(separator="\n", strip=True)
            text_lower = full_text.lower()

            if any(w in text_lower for w in ["cardápio", "menu", "pratos", "carta"]):
                analysis["has_menu"] = True
            if any(w in text_lower for w in ["galeria", "fotos", "gallery", "photos"]):
                analysis["has_gallery"] = True
            if any(w in text_lower for w in ["evento", "events", "comemore", "festas"]):
                analysis["has_events"] = True
            if any(w in text_lower for w in ["história", "desde", "fundad", "nasceu", "trajetória"]):
                analysis["has_history"] = True
            if any(w in text_lower for w in ["depoimento", "testimonial", "o que dizem"]):
                analysis["has_testimonials"] = True

            for social in ["instagram", "facebook", "tiktok", "youtube", "twitter"]:
                if social in html.lower():
                    analysis["has_social"].append(social)

            # Clean text content for AI context
            for tag in soup(["script", "style", "nav", "footer", "noscript", "iframe"]):
                tag.decompose()
            lines = [l.strip() for l in soup.get_text(separator="\n", strip=True).split("\n") if len(l.strip()) > 10]
            analysis["text_content"] = "\n".join(lines[:80])

            # Platform
            if "wix" in html.lower():
                analysis["layout_style"] = "wix"
            elif "wordpress" in html.lower():
                analysis["layout_style"] = "wordpress"
            elif "squarespace" in html.lower():
                analysis["layout_style"] = "squarespace"

            # Style vibe
            p = analysis["palette"]
            if p.get("primary"):
                pr = int(p["primary"][1:3], 16)
                pg = int(p["primary"][3:5], 16)
                pb = int(p["primary"][5:7], 16)
                lum = (0.299 * pr + 0.587 * pg + 0.114 * pb) / 255
                if lum < 0.25:
                    analysis["style_vibe"] = "dark/bold"
                elif max(pr, pg, pb) - min(pr, pg, pb) > 150:
                    analysis["style_vibe"] = "vibrant"
                else:
                    analysis["style_vibe"] = "refined"
            else:
                analysis["style_vibe"] = "standard"

            # Fetch subpages for more context
            for path in ["/sobre", "/about", "/historia", "/cardapio", "/menu", "/galeria"]:
                try:
                    sub = await client.get(url.rstrip("/") + path)
                    if sub.status_code == 200:
                        sub_soup = BeautifulSoup(sub.text, "lxml")
                        for tag in sub_soup(["script", "style", "nav", "footer"]):
                            tag.decompose()
                        sub_text = sub_soup.get_text(separator="\n", strip=True)
                        sub_lines = [l.strip() for l in sub_text.split("\n") if len(l.strip()) > 10]
                        analysis["text_content"] += "\n" + "\n".join(sub_lines[:30])
                        analysis["sections"].append(path.strip("/"))
                except Exception:
                    pass

    except Exception as e:
        print(f"[Analyzer] Error analyzing {url}: {e}")

    return analysis


# ── Psychology Guidelines Per Business Niche ─────────────────

def _get_psychology_guidelines(category: str) -> str:
    """
    Return psychology-driven design guidelines tailored to the business category.
    Covers: color psychology, subliminal trust cues, emotional design, brand psychology.
    """

    # Map categories to psychology profiles
    food_cats = ["restaurant", "pizzeria", "bakery", "coffee shop", "café", "padaria",
                 "confeitaria", "lanchonete", "hamburgueria", "sorveteria", "bar"]
    health_cats = ["dentist", "clinic", "veterinary", "hospital", "fisioterapia",
                   "psicólogo", "nutricionista", "médico", "farmácia"]
    beauty_cats = ["beauty salon", "barbershop", "hair salon", "spa", "nail salon",
                   "estética", "salão", "barbearia", "tattoo shop"]
    professional_cats = ["lawyer", "accounting firm", "real estate agency", "consultoria",
                         "escritório", "advocacia", "contabilidade", "imobiliária"]
    fitness_cats = ["gym", "yoga studio", "pilates", "crossfit", "academia",
                    "personal trainer", "artes marciais"]
    pet_cats = ["pet shop", "veterinary", "hotel para pets", "dog walker", "banho e tosa"]
    education_cats = ["escola", "curso", "treinamento", "coaching", "tutoria"]

    guidelines = """
PSICOLOGIA DO DESIGN — PRINCÍPIOS UNIVERSAIS (aplique em TODAS as seções):

ANCORAGEM VISUAL:
- O primeiro elemento que o visitante vê (hero) define a percepção de qualidade de TODO o site
- Use a imagem mais impactante + tipografia premium no hero — isso "ancora" a expectativa alta
- O hero deve provocar uma emoção em 2 segundos: desejo, confiança, admiração ou curiosidade

PROVA SOCIAL (o gatilho mais poderoso):
- Destaque a nota do Google Maps com estrelas visuais grandes logo no hero ou abaixo dele
- Mostrar o número exato de avaliações é mais persuasivo que "excelente atendimento"
- Se possível, posicione prova social ANTES do CTA principal — reduz atrito de decisão

ESCASSEZ E URGÊNCIA (sutil, não agressivo):
- "Agenda limitada" > "Marque sua consulta"
- "Reserve sua mesa" > "Entre em contato"
- Palavras que criam senso de exclusividade sem parecer vendedor

RECIPROCIDADE:
- Ofereça valor antes de pedir ação (mostrar menu/portfólio ANTES do formulário)
- Informações úteis (horário, localização, preços) criam sensação de transparência = confiança

FLUIDEZ COGNITIVA:
- O cérebro prefere o que é fácil de processar — design limpo = confiável
- Contraste alto entre texto e fundo (WCAG AA mínimo)
- Hierarquia visual clara: o olho deve saber para onde ir em cada seção
- Espaçamento generoso (padding 60-100px entre seções) = respira = premium
"""

    # Category-specific psychology
    if any(cat in category for cat in food_cats):
        guidelines += """
PSICOLOGIA GASTRONÔMICA (específico para food/restaurant):
- CORES QUENTES estimulam apetite: vermelho, laranja, amarelo dourado — reforce na paleta se já existirem
- Fotos de comida em close-up com iluminação quente ativam resposta de salivação (reação involuntária)
- Palavras sensoriais: "artesanal", "fresco", "selecionado", "receita da casa", "tradição familiar"
- O cardápio é a seção mais importante — destaque com design premium (cards com fotos, não lista simples)
- O cheiro é impossível online, mas TEXTURAS visuais (madeira, tecido, ingredientes) ativam memória sensorial
- Dourado/cobre como accent = sofisticação gastronômica sem parecer caro demais
- Se é restaurante familiar, a HISTÓRIA da família é o maior diferencial — conte com emoção
- Depoimentos sobre a comida são mais eficazes que estrelas sozinhas
- CTA: "Reserve sua mesa" ou "Peça agora" > "Fale conosco"
"""
    elif any(cat in category for cat in health_cats):
        guidelines += """
PSICOLOGIA DA SAÚDE (específico para clínica/dentista/saúde):
- CONFIANÇA é a emoção #1 — o paciente precisa se sentir seguro antes de marcar
- Azul transmite confiança e competência médica (associação universal)
- Branco/clean = higiene e profissionalismo — fundamental em saúde
- Verde suave = saúde, bem-estar, renovação
- Fotos da equipe com jaleco/uniforme + sorriso = humaniza + profissionalismo
- Fotos do espaço (recepção, salas, equipamentos) reduzem ansiedade pré-consulta
- Certificações, diplomas, convênios aceitos = prova de autoridade
- Antes/depois (se aplicável) = prova visual de resultado
- Linguagem: evite jargão médico, use termos que o paciente entende
- CTA: "Agende sua avaliação" ou "Marque sua consulta" — sem compromisso implícito
- Horários de atendimento em destaque — reduz barreira de "será que atende agora?"
"""
    elif any(cat in category for cat in beauty_cats):
        guidelines += """
PSICOLOGIA DA BELEZA (específico para salão/barbearia/estética):
- ASPIRAÇÃO é a emoção principal — o cliente quer se ver melhor do que está
- Portfólio visual é TUDO — antes/depois, transformações, trabalhos recentes
- Cores sofisticadas: preto + dourado = luxo, rosa + branco = delicadeza, tons terrosos = natural
- Fotos com iluminação profissional dos trabalhos realizados (cabelo, unhas, maquiagem)
- Preços visíveis (se o original mostra) = transparência = confiança
- Equipe com nome e especialidade = pessoalidade, o cliente já "conhece" quem vai atendê-lo
- Instagram é a rede #1 para beleza — integre com destaque
- Palavras: "transformação", "exclusivo", "personalizado", "especialista"
- CTA: "Agende seu horário" ou "Marque sua transformação"
- Depoimentos com foto do resultado = prova social visual (mais forte que texto)
"""
    elif any(cat in category for cat in professional_cats):
        guidelines += """
PSICOLOGIA PROFISSIONAL (específico para escritório/advogado/contabilidade):
- AUTORIDADE e COMPETÊNCIA são as emoções-chave
- Cores sóbrias: azul-marinho, cinza grafite, branco, verde escuro = tradição + seriedade
- Tipografia serifada nos títulos = tradição e confiabilidade
- Fotos do escritório, equipe formal, sala de reunião = profissionalismo
- Áreas de atuação organizadas com ícones e descrições curtas
- Casos de sucesso ou números ("15 anos de experiência", "500+ clientes atendidos")
- Linguagem formal mas acessível — não pode ser rebuscada demais
- Certificações, OAB, CRC, CRECI = obrigatório e em destaque
- CTA: "Agende uma consulta" ou "Fale com um especialista"
- FAQ reduz objeções comuns antes do contato
"""
    elif any(cat in category for cat in fitness_cats):
        guidelines += """
PSICOLOGIA FITNESS (específico para academia/yoga/esporte):
- MOTIVAÇÃO e ENERGIA são as emoções dominantes
- Cores vibrantes e de alta energia: vermelho, laranja, preto + neon
- Fotos de ação (treino, movimento, conquista) — nunca estáticas
- Resultados/transformações de alunos = prova social mais poderosa
- Modalidades com ícones dinâmicos e descrições curtas
- Equipe: instrutores com credenciais e especialidades
- Palavras de ação: "supere", "conquiste", "transforme", "evolua"
- CTA: "Comece hoje" ou "Agende uma aula experimental" — urgência natural
- Horários de aulas em grid visual (se disponível no original)
- Planos/preços com destaque no mais popular = ancoragem de preço
"""
    elif any(cat in category for cat in pet_cats):
        guidelines += """
PSICOLOGIA PET (específico para pet shop/veterinário):
- CARINHO e CUIDADO são as emoções-chave — donos de pet são emocionais sobre seus animais
- Cores quentes e acolhedoras: verde suave, azul claro, tons terrosos, laranja suave
- Fotos de animais felizes e bem cuidados = gatilho emocional instantâneo
- Equipe interagindo com animais = demonstra carinho genuíno
- Serviços com ícones fofos (pata, osso, coração) mas não infantil
- Diferencial: o que faz o pet se sentir seguro e confortável lá
- Palavras: "cuidado", "amor", "família", "bem-estar", "saúde"
- CTA: "Agende um horário para o [nome genérico]" ou "Cuide do seu melhor amigo"
"""
    else:
        guidelines += """
PSICOLOGIA GERAL DE NEGÓCIO LOCAL:
- CONFIANÇA + PROXIMIDADE são as emoções-chave para negócio local
- O cliente quer saber: 1) Vocês são bons? (prova social) 2) É perto? (localização) 3) Como contato? (CTA claro)
- Destaque localização com mapa ou endereço proeminente
- Horário de funcionamento visível = reduz incerteza
- Fotos reais do espaço/equipe > stock photos (sempre)
- Tom acolhedor e pessoal: "Somos uma empresa familiar desde 2005..."
- CTA contextual ao serviço oferecido
"""

    return guidelines


# ── AI-Powered Unique Website Generator ───────────────────────

async def generate_unique_website(lead: dict, images: list[dict], analysis: dict) -> str:
    """
    Generate a COMPLETELY UNIQUE website HTML using AI.
    No templates — the AI creates the full HTML/CSS based on brand analysis.
    Feeds exact brand colors, fonts, image dimensions, and psychology guidelines.
    """

    # ── Build image context with aspect ratio data ──────────────
    images_context = ""
    if images:
        img_lines = []
        for i, img in enumerate(images[:14]):
            aspect = img.get("aspect_type", "unknown")
            w = img.get("width", 0)
            h = img.get("height", 0)
            dims = f"{w}x{h}" if w and h else "?"
            img_lines.append(f'  Imagem {i+1}: {img["url"]}  [{aspect} {dims}]')

        images_context = f"""

IMAGENS DO NEGÓCIO — fotos reais extraídas do site original.
Use TODAS no novo site, respeitando o formato de cada uma:
{chr(10).join(img_lines)}

REGRAS DE POSICIONAMENTO DE IMAGENS (OBRIGATÓRIO):
- "panoramic" (muito larga) → fundo full-width com overlay, hero parallax, ou divisor de seções
- "banner" (16:9 ou similar) → hero background, seções de destaque com overlay gradiente
- "landscape" (4:3 ou similar) → cards, galeria, dentro de seções de conteúdo
- "square" (1:1 ou similar) → grid de galeria, thumbnails, cards de equipe
- "portrait" (vertical) → sidebar, cards estreitos, galeria masonry, NÃO em hero

REGRAS TÉCNICAS DE IMAGEM (CRÍTICO — nunca cortar conteúdo importante):
- Para fotos de comida, pessoas, fachadas: use object-fit: cover
- Para ilustrações, arte, logos, banners decorativos: use object-fit: contain com background-color combinando
- NUNCA force aspect ratio que distorça a imagem original
- Se uma imagem é portrait (vertical), NÃO coloque em container landscape — use container que respeite a proporção
- Cards com imagens: defina aspect-ratio no CSS que corresponda ao tipo da imagem
- Adicione loading="lazy" em todas as imagens exceto a do hero
- Use border-radius sutil (8-16px) nas imagens dentro de cards"""

    # ── Build brand identity context ────────────────────────────
    palette = analysis.get("palette", {})
    fonts = analysis.get("fonts", [])

    brand_colors_context = ""
    if palette.get("primary"):
        color_vars = []
        if palette["primary"]:
            color_vars.append(f"  --brand-primary: {palette['primary']};")
        if palette.get("secondary"):
            color_vars.append(f"  --brand-secondary: {palette['secondary']};")
        if palette.get("accent"):
            color_vars.append(f"  --brand-accent: {palette['accent']};")
        if palette.get("background"):
            color_vars.append(f"  --brand-bg: {palette['background']};")
        if palette.get("text"):
            color_vars.append(f"  --brand-text: {palette['text']};")
        all_brand = palette.get("all_brand_colors", [])

        brand_colors_context = f"""

PALETA DE CORES DA MARCA (OBRIGATÓRIO — use EXATAMENTE estas cores):
O dono precisa olhar pro novo site e se sentir "em casa" — as cores são a alma do negócio.
CSS Variables prontas para :root {{
{chr(10).join(color_vars)}
}}
Todas as cores da marca detectadas: {', '.join(all_brand) if all_brand else 'N/A'}

COMO USAR AS CORES DA MARCA:
- Primary ({palette['primary']}) → navbar, botões CTA, headings, links ativos, elementos de destaque
- Secondary ({palette.get('secondary', 'N/A')}) → seções alternadas, hover states, backgrounds secundários
- Accent ({palette.get('accent', 'N/A')}) → badges, ícones, detalhes decorativos, highlights
- Background ({palette.get('background', '#ffffff')}) → fundo principal, cards, containers
- Text ({palette.get('text', '#1a1a1a')}) → corpo de texto, parágrafos
- NÃO invente cores novas — use variações (10% mais claro/escuro) das cores da marca para hover/active states
- Gradientes devem combinar cores da própria paleta (ex: primary → secondary)"""

    fonts_context = ""
    if fonts:
        font_names = [f["name"] for f in fonts]
        heading_font = next((f["name"] for f in fonts if f.get("role") == "heading"), fonts[0]["name"])
        body_font = next((f["name"] for f in fonts if f.get("role") == "body"), fonts[-1]["name"] if len(fonts) > 1 else "Inter")
        import_url = analysis.get("fonts_import_url", "")

        fonts_context = f"""

FONTES DA MARCA (use as MESMAS fontes que o site original):
O dono reconhece a tipografia do próprio negócio — manter as fontes cria familiaridade imediata.
- Fonte para títulos: '{heading_font}'
- Fonte para corpo: '{body_font}'
- Todas detectadas: {', '.join(font_names)}
{f'- Google Fonts import: {import_url}' if import_url else '- Importe do Google Fonts usando os nomes acima'}
Se as fontes não estiverem no Google Fonts, use alternativas visualmente similares."""

    # ── Build analysis context ──────────────────────────────────
    analysis_context = ""

    if analysis.get("has_reference"):
        # Reference image analysis (no website — built from screenshots/flyers)
        ref_info = []
        if analysis.get("detected_niche"):
            ref_info.append(f"NICHO DETECTADO: {analysis['detected_niche']}")
        if analysis.get("detected_products"):
            ref_info.append(f"PRODUTOS/SERVIÇOS DETECTADOS: {', '.join(analysis['detected_products'][:15])}")
        if analysis.get("detected_style"):
            ref_info.append(f"ESTILO VISUAL: {analysis['detected_style']}")
        if analysis.get("style_vibe"):
            ref_info.append(f"MOOD/ATMOSFERA: {analysis['style_vibe']}")
        if analysis.get("sections"):
            ref_info.append(f"SEÇÕES RECOMENDADAS: {', '.join(analysis['sections'])}")
        if analysis["has_menu"]:
            ref_info.append("DETECTOU CARDÁPIO/PREÇOS — inclua seção de menu/preços")
        if analysis["has_gallery"]:
            ref_info.append("DETECTOU GRADE DE PRODUTOS — inclua galeria/catálogo")

        analysis_context = f"""

ANÁLISE DE IMAGENS DE REFERÊNCIA (negócio SEM website — criando do zero):
{chr(10).join(f'- {s}' for s in ref_info)}

TEXTO EXTRAÍDO DAS IMAGENS:
---
{analysis.get('text_content', '')[:3000]}
---

INSTRUÇÕES PARA CONSTRUÇÃO DO ZERO:
- Este negócio NÃO TEM site — você está criando a presença digital dele pela primeira vez
- Use as informações detectadas das imagens como base para o conteúdo
- Se produtos foram detectados, crie seções de catálogo/vitrine para eles
- Use as cores detectadas como paleta da marca
- Adapte o tom e estilo ao nicho detectado
- Crie conteúdo profissional baseado no tipo de negócio
- Inclua seções que façam sentido para o nicho: sobre, produtos/serviços, galeria, contato
- O objetivo é impressionar o dono mostrando como ele PODERIA ter uma presença online profissional"""

    elif analysis.get("has_site"):
        sections_info = []
        if analysis["has_menu"]:
            sections_info.append("TEM CARDÁPIO/MENU — inclua seção de destaques do menu")
        if analysis["has_events"]:
            sections_info.append("OFERECE EVENTOS — inclua seção de eventos/celebrações")
        if analysis["has_history"]:
            sections_info.append("TEM HISTÓRIA — conte a história com destaque, o dono valoriza isso")
        if analysis["has_gallery"]:
            sections_info.append("TEM GALERIA — crie uma galeria de fotos impressionante")
        if analysis["has_testimonials"]:
            sections_info.append("TEM DEPOIMENTOS — inclua seção de avaliações")
        if analysis["nav_items"]:
            sections_info.append(f"MENU DE NAVEGAÇÃO ORIGINAL: {', '.join(analysis['nav_items'][:10])}")

        analysis_context = f"""

ANÁLISE DO SITE ORIGINAL ({lead.get('website', '')}):
- Título original: {analysis.get('title', '')}
- Descrição: {analysis.get('meta_description', '')}
- Estilo visual: {analysis.get('style_vibe', 'standard')}
- Plataforma: {analysis.get('layout_style', 'desconhecida')}
- Total de imagens: {analysis.get('image_count', 0)}
- Redes sociais: {', '.join(analysis.get('has_social', [])) or 'nenhuma detectada'}
{chr(10).join(f'- {s}' for s in sections_info)}

CONTEÚDO EXTRAÍDO DO SITE ORIGINAL (use para entender o negócio e gerar conteúdo REAL, não genérico):
---
{analysis.get('text_content', '')[:4000]}
---

PRESERVAÇÃO DA IDENTIDADE (o dono TEM QUE se reconhecer no novo site):
- As cores da marca SÃO OBRIGATÓRIAS — são a identidade visual que o dono escolheu
- As fontes da marca criam reconhecimento subliminar — o cérebro associa a tipografia ao negócio
- Estrutura de navegação similar (o dono espera encontrar as mesmas seções)
- Tom de voz e personalidade do negócio — copie o estilo de escrita do site original
- Elementos com valor sentimental (arte, ilustrações, frases marcantes) devem aparecer com destaque"""

    # ── Psychology guidelines per category ──────────────────────
    category = lead.get("category", "").lower()
    psychology = _get_psychology_guidelines(category)

    prompt = f"""Você é um web designer de elite E um especialista em psicologia do consumo.
Crie um site HTML COMPLETO e ÚNICO para este negócio — cada pixel deve ter um propósito psicológico.

NEGÓCIO:
- Nome: {lead['business_name']}
- Categoria: {lead['category']}
- Endereço: {lead['address']}
- Nota: {lead['rating']} estrelas ({lead['review_count']} avaliações no Google)
- Telefone: {lead.get('phone', 'N/A')}
- Email: {lead.get('email', 'N/A')}
{brand_colors_context}
{fonts_context}
{analysis_context}
{images_context}

{psychology}

REGRAS DE DESIGN OBRIGATÓRIAS:

1. SITE VERDADEIRAMENTE ÚNICO — NÃO use layouts genéricos/templates:
   - Analise o que FAZ SENTIDO para este negócio específico
   - A estrutura, ordem das seções, tipo de hero, estilo visual — tudo deve ser pensado para ESTE negócio
   - Restaurante italiano → experiência gastronômica, história da família, carta de vinhos
   - Dentista → tratamentos com antes/depois, tecnologia, equipe, convênios
   - Salão → portfólio visual, transformações, preços de serviços
   - Cada seção deve ter layout DIFERENTE (não repetir grid → grid → grid)
   - Varie entre: full-width + container, split 50/50, masonry, overlap, asymmetric

2. IDENTIDADE VISUAL DA MARCA — NÃO OPCIONAL:
   - Use as cores EXATAS da paleta extraída (definidas acima como CSS variables)
   - Use as MESMAS fontes detectadas no site original
   - O objetivo é que o dono olhe o novo site e pense "isso é meu, mas muito melhor"
   - Modernize o design, mas NUNCA descarte a identidade

3. QUALIDADE TÉCNICA:
   - HTML5 semântico com CSS inline (tudo em um único arquivo)
   - Importe as Google Fonts da marca (indicadas acima)
   - 100% responsivo (mobile-first, @media queries)
   - Animações suaves: CSS transitions, scroll-driven se possível
   - Scroll suave entre seções (scroll-behavior: smooth)
   - Navbar sticky com backdrop-filter: blur(12px) — muda opacidade no scroll
   - Botão WhatsApp flutuante (canto inferior direito) se tiver telefone
   - Schema.org LocalBusiness JSON-LD completo

4. ELEMENTOS VISUAIS:
   - SVG inline para ícones (Lucide Icons style — NÃO use emojis nem Font Awesome CDN)
   - Hover states em TODOS elementos clicáveis (transform, opacity, color transitions)
   - Shadows com profundidade (box-shadow com múltiplas camadas)
   - Gradientes usando as cores da marca para overlays
   - Seções com backgrounds alternados (claro/escuro usando cores da marca)
   - Micro-interações nos botões (scale + shadow no hover)

5. SEO COMPLETO:
   - Meta title e description otimizados para a cidade e categoria
   - Open Graph tags (og:title, og:description, og:image, og:type)
   - Alt text descritivo em TODAS as imagens
   - Headings hierárquicos (h1 único > h2 por seção > h3 para sub-items)
   - JSON-LD LocalBusiness com name, address, telephone, aggregateRating

6. CONTEÚDO:
   - Todo texto em português do Brasil
   - Baseie-se nas informações REAIS extraídas do site original — NÃO invente
   - Tom que combine com o negócio e com a psicologia do segmento
   - Se o site original tem frases marcantes, use-as ou adapte-as
   - CTAs estratégicos posicionados após cada seção de valor

RESPONDA APENAS COM O HTML COMPLETO. Sem explicações, sem markdown, sem ```.
Comece com <!DOCTYPE html> e termine com </html>.
O CSS deve estar todo inline dentro de <style> no <head>.
O JavaScript deve estar em um único <script> antes de </body>."""

    html = None

    if settings.gemini_api_key:
        try:
            genai.configure(api_key=settings.gemini_api_key)
            model = genai.GenerativeModel("gemini-2.0-flash")
            response = model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    max_output_tokens=30000,
                    temperature=0.8,
                ),
            )
            text = response.text.strip()
            # Clean any markdown fences
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            if text.startswith("<!DOCTYPE") or text.startswith("<html"):
                html = text
            else:
                print(f"[WebBuilder] AI response doesn't look like HTML, using fallback")
        except Exception as e:
            print(f"[WebBuilder] Gemini error: {e}")

    if not html:
        html = _fallback_website(lead, images, analysis)

    return html


def _fallback_website(lead: dict, images: list[dict], analysis: dict) -> str:
    """Generate a decent fallback website when AI is unavailable."""
    name = lead["business_name"]
    category = lead["category"].title()
    address = lead.get("address", "")
    phone = lead.get("phone", "")
    email = lead.get("email", "")
    rating = lead.get("rating", 0)
    reviews = lead.get("review_count", 0)

    # Hero image
    hero_img = images[0]["url"] if images else ""
    hero_style = f'background-image: linear-gradient(rgba(0,0,0,0.5), rgba(0,0,0,0.6)), url(\'{hero_img}\'); background-size: cover; background-position: center;' if hero_img else 'background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);'

    # Gallery
    gallery_html = ""
    if len(images) > 1:
        items = ""
        for img in images[1:9]:
            items += f'<div class="g-item"><img src="{img["url"]}" alt="{name}" loading="lazy"></div>\n'
        gallery_html = f'<section class="gallery"><h2>Nosso Espaço</h2><div class="g-grid">{items}</div></section>'

    # Contact
    contact_parts = ""
    if phone:
        contact_parts += f'<a href="tel:{phone}">Tel: {phone}</a>'
    if email:
        contact_parts += f'<a href="mailto:{email}">{email}</a>'
    if address:
        contact_parts += f'<span>{address}</span>'

    # WhatsApp FAB
    wa = ""
    if phone:
        p = phone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if not p.startswith("+"):
            p = "+55" + p
        wa = f'<a href="https://wa.me/{p}" class="wa-fab" target="_blank" rel="noopener"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413Z"/></svg></a>'

    year = datetime.now().year

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{name} — {category}</title>
<meta name="description" content="{name}: {category} com {rating} estrelas no Google.">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
*,*::before,*::after{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',sans-serif;color:#1a1a2e;line-height:1.7;background:#fff}}
html{{scroll-behavior:smooth}}
.hero{{min-height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;padding:80px 24px;color:white;{hero_style}}}
.hero h1{{font-size:clamp(2.5rem,6vw,4.5rem);font-weight:900;margin-bottom:16px;letter-spacing:-0.03em}}
.hero p{{font-size:1.2rem;opacity:0.85;max-width:600px;margin:0 auto 32px}}
.hero a{{display:inline-block;background:white;color:#1a1a2e;padding:16px 40px;border-radius:50px;font-weight:700;text-decoration:none;transition:transform 0.2s}}.hero a:hover{{transform:scale(1.05)}}
section{{padding:80px 24px;max-width:1100px;margin:0 auto}}
h2{{font-size:2rem;font-weight:800;text-align:center;margin-bottom:48px}}
.gallery .g-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:8px;border-radius:16px;overflow:hidden}}
.g-item img{{width:100%;height:250px;object-fit:cover;display:block;transition:transform 0.4s}}.g-item:hover img{{transform:scale(1.05)}}
.contact{{background:#1a1a2e;color:white;padding:80px 24px;text-align:center}}
.contact a,.contact span{{display:block;color:rgba(255,255,255,0.8);margin:8px 0;font-size:1.1rem;text-decoration:none}}
footer{{background:#0f0f1a;color:rgba(255,255,255,0.4);padding:32px;text-align:center;font-size:0.85rem}}
.wa-fab{{position:fixed;bottom:24px;right:24px;width:56px;height:56px;background:#25D366;color:white;border-radius:50%;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 20px rgba(37,211,102,0.4);z-index:99;text-decoration:none;transition:transform 0.2s}}.wa-fab:hover{{transform:scale(1.1)}}
@media(max-width:768px){{.hero{{min-height:80vh;padding:60px 16px}}.hero h1{{font-size:2rem}}}}
</style>
</head>
<body>
<section class="hero">
<div>
<h1>{name}</h1>
<p>{category} com {rating} estrelas — {reviews} avaliações no Google</p>
<a href="#contato">Fale Conosco</a>
</div>
</section>
{gallery_html}
<section class="contact" id="contato">
<h2>Contato</h2>
{contact_parts}
</section>
<footer><p>&copy; {year} {name}. Todos os direitos reservados.</p></footer>
{wa}
</body>
</html>"""


# ── Public API ────────────────────────────────────────────────

def _generate_password(length: int = 12) -> str:
    chars = string.ascii_letters + string.digits
    return "".join(secrets.choice(chars) for _ in range(length))


async def build_website(lead: dict) -> dict:
    """Generate a completely unique website for a business."""
    # Get scraped images (passed via lead dict from mockup route)
    images = lead.pop("_scraped_images", [])
    reference_images = lead.pop("_reference_images", [])

    # Analyze: use reference images if no website, otherwise scrape the site
    if reference_images:
        analysis = await analyze_reference_images(reference_images)
        # If vision detected a niche and lead has no category, update it
        if analysis.get("detected_niche") and not lead.get("category"):
            lead["category"] = analysis["detected_niche"]
        if analysis.get("title") and not lead.get("business_name"):
            lead["business_name"] = analysis["title"]
    else:
        analysis = await analyze_original_site(lead.get("website", ""))

    # Generate unique HTML via AI
    html = await generate_unique_website(lead, images, analysis)

    return {"html": html, "analysis": analysis}


async def build_and_deliver(lead_id: int):
    """Full pipeline: build website -> save -> notify lead with credentials."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM leads WHERE id = ?", [lead_id])
        lead = await cursor.fetchone()
        if not lead:
            return
    finally:
        await db.close()

    await update_lead_status(lead_id, "building")

    lead_dict = dict(lead)

    # Scrape images from the original website
    from app.discovery.image_scraper import scrape_images
    output_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "generated_sites")
    os.makedirs(output_dir, exist_ok=True)
    images = await scrape_images(lead_dict.get("website", ""), lead_id, output_dir)
    lead_dict["_scraped_images"] = images

    # Generate the website
    result = await build_website(lead_dict)

    # Save the HTML to a file
    slug = lead["business_name"].lower().replace(" ", "-")[:30]
    filename = f"{slug}-{lead_id}.html"
    filepath = os.path.join(output_dir, filename)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(result["html"])

    # Generate credentials
    password = _generate_password()
    site_url = f"{settings.app_url}/sites/{filename}"
    credentials = json.dumps({
        "url": site_url,
        "admin_email": lead["email"],
        "admin_password": password,
        "file": filename,
    })

    await update_lead_status(
        lead_id, "delivered",
        delivered_at=datetime.now().isoformat(),
        delivered_url=site_url,
        delivered_credentials=credentials,
    )

    # Send delivery email
    if lead["email"]:
        from app.outreach.email_sender import send_email
        delivery_body = f"""Olá!

Seu novo site está pronto!

URL do site: {site_url}

Credenciais de acesso:
- Email: {lead['email']}
- Senha: {password}

O site já está no ar e otimizado para dispositivos móveis e buscas do Google.

Se precisar de qualquer ajuste, é só responder este email.

Abraço,
Andre
"""
        msg_id = await send_email(
            to=lead["email"],
            subject=f"Seu novo site está pronto — {lead['business_name']}",
            body=delivery_body,
        )
        await add_conversation(
            lead_id=lead_id,
            channel="email",
            direction="outbound",
            body=delivery_body,
            subject=f"Seu novo site está pronto — {lead['business_name']}",
            message_id=msg_id,
        )
