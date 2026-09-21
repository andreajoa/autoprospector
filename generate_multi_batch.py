#!/usr/bin/env python3
"""
Generate mockups + send emails for 20 new businesses across 7 niches in São Paulo.
Niches: dermatologia, advocacia, veterinária, odontologia, fisioterapia, fotografia, pilates.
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


def fmt(phone):
    digits = re.sub(r"\D", "", phone)
    if not digits.startswith("55"):
        digits = "55" + digits
    return digits


# ════════════════════════════════════════════════════════════════
# MENU ITEMS PER NICHE GROUP
# ════════════════════════════════════════════════════════════════

MENU_DERMATOLOGIA = [
    {"name": "Dermatologia Clínica", "desc": "Diagnóstico e tratamento de doenças da pele, cabelos e unhas com equipe especializada.", "price": "Consulte", "cat": "Clínico", "img": "https://images.unsplash.com/photo-1612349317150-e413f6a5b16d?w=600&q=80"},
    {"name": "Dermatologia Estética", "desc": "Procedimentos estéticos avançados para rejuvenescimento e harmonização facial.", "price": "Consulte", "cat": "Estético", "img": "https://images.unsplash.com/photo-1576091160550-2173dba999ef?w=600&q=80"},
    {"name": "Laser e Tecnologia", "desc": "Tratamentos com laser de última geração para manchas, cicatrizes e depilação.", "price": "Consulte", "cat": "Tecnologia", "img": "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e?w=600&q=80"},
    {"name": "Tratamento de Acne", "desc": "Protocolos personalizados para controle e tratamento de acne e cicatrizes.", "price": "Consulte", "cat": "Clínico", "img": "https://images.unsplash.com/photo-1559757148-5c350d0d3c56?w=600&q=80"},
    {"name": "Preenchimento e Botox", "desc": "Técnicas avançadas de preenchimento com ácido hialurônico e toxina botulínica.", "price": "Consulte", "cat": "Estético", "img": "https://images.unsplash.com/photo-1487412720507-e7ab37603c6f?w=600&q=80"},
    {"name": "Peeling e Microagulhamento", "desc": "Procedimentos para renovação celular, clareamento e estímulo de colágeno.", "price": "Consulte", "cat": "Estético", "img": "https://images.unsplash.com/photo-1519494026892-80bbd2d6fd0d?w=600&q=80"},
]

MENU_ADVOCACIA = [
    {"name": "Direito Trabalhista", "desc": "Defesa em ações trabalhistas, rescisões, acordos e consultoria preventiva.", "price": "Consulte", "cat": "Trabalhista", "img": "https://images.unsplash.com/photo-1589829545856-d10d557cf95f?w=600&q=80"},
    {"name": "Direito Civil", "desc": "Contratos, cobranças, indenizações e responsabilidade civil.", "price": "Consulte", "cat": "Civil", "img": "https://images.unsplash.com/photo-1450101499163-c8848c66ca85?w=600&q=80"},
    {"name": "Direito Imobiliário", "desc": "Compra, venda, locação, usucapião e regularização de imóveis.", "price": "Consulte", "cat": "Imobiliário", "img": "https://images.unsplash.com/photo-1560518883-ce09059eeffa?w=600&q=80"},
    {"name": "Direito de Família", "desc": "Divórcio, guarda, pensão alimentícia e inventário com sensibilidade.", "price": "Consulte", "cat": "Família", "img": "https://images.unsplash.com/photo-1516585427167-9f4af9627e6c?w=600&q=80"},
    {"name": "Direito Empresarial", "desc": "Abertura de empresas, contratos societários e recuperação judicial.", "price": "Consulte", "cat": "Empresarial", "img": "https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?w=600&q=80"},
    {"name": "Consultoria Jurídica", "desc": "Assessoria preventiva para evitar litígios e proteger seu patrimônio.", "price": "Consulte", "cat": "Consultoria", "img": "https://images.unsplash.com/photo-1521737852567-6949f3f9f2b5?w=600&q=80"},
]

MENU_VETERINARIA = [
    {"name": "Consultas e Check-up", "desc": "Avaliação clínica completa para cães e gatos com veterinários especializados.", "price": "Consulte", "cat": "Clínico", "img": "https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=600&q=80"},
    {"name": "Vacinação", "desc": "Calendário vacinal completo para filhotes e adultos com vacinas importadas.", "price": "Consulte", "cat": "Preventivo", "img": "https://images.unsplash.com/photo-1548199973-03cce0bbc87b?w=600&q=80"},
    {"name": "Cirurgia Veterinária", "desc": "Cirurgias com equipe especializada, anestesia segura e monitoramento.", "price": "Consulte", "cat": "Cirúrgico", "img": "https://images.unsplash.com/photo-1583337130417-13219ce08108?w=600&q=80"},
    {"name": "Odontologia Pet", "desc": "Limpeza dental, extrações e tratamento periodontal para seu pet.", "price": "Consulte", "cat": "Odonto", "img": "https://images.unsplash.com/photo-1587764379873-97837921fd44?w=600&q=80"},
    {"name": "Emergências 24h", "desc": "Atendimento de urgência todos os dias da semana, inclusive feriados.", "price": "Consulte", "cat": "Emergência", "img": "https://images.unsplash.com/photo-1601758228041-f3b2795255f1?w=600&q=80"},
    {"name": "Exames Laboratoriais", "desc": "Hemograma, bioquímico, ultrassom e raio-x com resultado rápido.", "price": "Consulte", "cat": "Diagnóstico", "img": "https://images.unsplash.com/photo-1576201836106-db1758fd1c97?w=600&q=80"},
]

MENU_ODONTOLOGIA = [
    {"name": "Implantes Dentários", "desc": "Reabilitação oral com implantes de titânio e próteses sobre implante.", "price": "Consulte", "cat": "Implante", "img": "https://images.unsplash.com/photo-1629909613654-28e377c37b09?w=600&q=80"},
    {"name": "Ortodontia", "desc": "Aparelhos fixos, alinhadores invisíveis e ortodontia estética.", "price": "Consulte", "cat": "Ortodontia", "img": "https://images.unsplash.com/photo-1606811841689-23dfddce3e95?w=600&q=80"},
    {"name": "Clareamento Dental", "desc": "Clareamento a laser e caseiro para um sorriso mais branco e confiante.", "price": "Consulte", "cat": "Estético", "img": "https://images.unsplash.com/photo-1588776814546-1ffcf47267a5?w=600&q=80"},
    {"name": "Endodontia", "desc": "Tratamento de canal com tecnologia e conforto para eliminar dor.", "price": "Consulte", "cat": "Clínico", "img": "https://images.unsplash.com/photo-1609840114035-3c981b782dfe?w=600&q=80"},
    {"name": "Prótese Dentária", "desc": "Próteses fixas, removíveis e sobre implante com material premium.", "price": "Consulte", "cat": "Prótese", "img": "https://images.unsplash.com/photo-1598256989800-fe5f95da9787?w=600&q=80"},
    {"name": "Limpeza e Prevenção", "desc": "Profilaxia, aplicação de flúor e orientação de higiene oral.", "price": "Consulte", "cat": "Preventivo", "img": "https://images.unsplash.com/photo-1571772996211-2f02c9727629?w=600&q=80"},
]

MENU_FISIOTERAPIA = [
    {"name": "Fisioterapia Ortopédica", "desc": "Tratamento de lesões musculares, articulares e pós-operatório.", "price": "Consulte", "cat": "Ortopédica", "img": "https://images.unsplash.com/photo-1576091160550-2173dba999ef?w=600&q=80"},
    {"name": "RPG e Postura", "desc": "Reeducação postural global para dores crônicas e correção postural.", "price": "Consulte", "cat": "Postural", "img": "https://images.unsplash.com/photo-1544367567-0f2fcb009e0b?w=600&q=80"},
    {"name": "Pilates Clínico", "desc": "Pilates terapêutico com fisioterapeuta para reabilitação e fortalecimento.", "price": "Consulte", "cat": "Pilates", "img": "https://images.unsplash.com/photo-1518611012118-696072aa579a?w=600&q=80"},
    {"name": "Acupuntura", "desc": "Acupuntura para alívio de dores, ansiedade e melhora do bem-estar.", "price": "Consulte", "cat": "Acupuntura", "img": "https://images.unsplash.com/photo-1506126613408-eca07ce68773?w=600&q=80"},
    {"name": "Fisioterapia Neurológica", "desc": "Reabilitação neurológica para AVC, Parkinson e outras condições.", "price": "Consulte", "cat": "Neurológica", "img": "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e?w=600&q=80"},
    {"name": "Reabilitação Esportiva", "desc": "Recuperação e prevenção de lesões para atletas e praticantes.", "price": "Consulte", "cat": "Esportiva", "img": "https://images.unsplash.com/photo-1571019614242-c5c5dee9f50b?w=600&q=80"},
]

MENU_FOTOGRAFIA = [
    {"name": "Fotografia Corporativa", "desc": "Retratos profissionais, fotos de equipe e cobertura de eventos corporativos.", "price": "Consulte", "cat": "Corporativo", "img": "https://images.unsplash.com/photo-1556761175-4b46a572b786?w=600&q=80"},
    {"name": "Ensaio Fotográfico", "desc": "Ensaios pessoais, de família e gestante em estúdio ou locação.", "price": "Consulte", "cat": "Ensaio", "img": "https://images.unsplash.com/photo-1452587925148-ce544e77e70d?w=600&q=80"},
    {"name": "Fotografia de Produto", "desc": "Still life e packshot para e-commerce, catálogo e redes sociais.", "price": "Consulte", "cat": "Produto", "img": "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f?w=600&q=80"},
    {"name": "Fotografia de Eventos", "desc": "Cobertura completa de festas, congressos, inaugurações e lançamentos.", "price": "Consulte", "cat": "Eventos", "img": "https://images.unsplash.com/photo-1540575467063-178a50c2df87?w=600&q=80"},
    {"name": "Book Profissional", "desc": "Book para modelos, atores e profissionais que precisam de imagem forte.", "price": "Consulte", "cat": "Book", "img": "https://images.unsplash.com/photo-1494790108377-be9c29b29330?w=600&q=80"},
    {"name": "Foto Still / E-commerce", "desc": "Fotografia de alta qualidade para lojas virtuais e marketplaces.", "price": "Consulte", "cat": "E-commerce", "img": "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&q=80"},
]

MENU_PILATES = [
    {"name": "Pilates Reformer", "desc": "Aulas no aparelho Reformer para fortalecimento, flexibilidade e postura.", "price": "Consulte", "cat": "Aparelho", "img": "https://images.unsplash.com/photo-1518611012118-696072aa579a?w=600&q=80"},
    {"name": "Pilates Solo", "desc": "Aulas de Mat Pilates em grupo com exercícios no solo.", "price": "Consulte", "cat": "Solo", "img": "https://images.unsplash.com/photo-1544367567-0f2fcb009e0b?w=600&q=80"},
    {"name": "Pilates para Gestantes", "desc": "Aulas adaptadas para gestantes com foco em conforto e preparação para o parto.", "price": "Consulte", "cat": "Gestante", "img": "https://images.unsplash.com/photo-1506126613408-eca07ce68773?w=600&q=80"},
    {"name": "Pilates Terapêutico", "desc": "Reabilitação e tratamento de dores com exercícios de Pilates.", "price": "Consulte", "cat": "Terapêutico", "img": "https://images.unsplash.com/photo-1571019614242-c5c5dee9f50b?w=600&q=80"},
    {"name": "Aulas em Grupo", "desc": "Turmas pequenas para atenção personalizada e evolução constante.", "price": "Consulte", "cat": "Grupo", "img": "https://images.unsplash.com/photo-1529156069898-49953e39b3ac?w=600&q=80"},
    {"name": "Personal Pilates", "desc": "Atendimento individual com programa 100% personalizado.", "price": "Consulte", "cat": "Personal", "img": "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e?w=600&q=80"},
]


# ════════════════════════════════════════════════════════════════
# 20 BUSINESSES
# ════════════════════════════════════════════════════════════════

BUSINESSES = [
    # ── DERMATOLOGIA (5) ── uses "clinic" niche
    {
        "name": "Natalia Cymrot Dermacenter", "short_name": "Dermacenter",
        "slug": "natalia-cymrot-dermacenter-perdizes",
        "phone": fmt("(11) 3871-5008"), "phone_display": "(11) 3871-5008",
        "email": "contato@nataliacymrot.com.br",
        "tagline": "Dermatologia de excelência em Perdizes",
        "description": "Clínica dermatológica na Av. Prof. Alfonso Bovero com equipe especializada. Atendimento de segunda a sexta.",
        "address": "Av. Prof. Alfonso Bovero, 1057 - 13º andar - Perdizes, SP",
        "niche": "clinic", "category": "dermatologia", "group": "dermatologia",
        "menu_items": MENU_DERMATOLOGIA,
    },
    {
        "name": "MV Dermatologia", "short_name": "MV Dermatologia",
        "slug": "mv-dermatologia-vila-mariana",
        "phone": fmt("(11) 2645-1988"), "phone_display": "(11) 2645-1988",
        "email": "atendimento@mvdermatologia.com.br",
        "tagline": "Cuidado especializado para sua pele",
        "description": "Clínica de dermatologia na Vila Mariana com tratamentos clínicos e estéticos de última geração.",
        "address": "Vila Mariana, São Paulo, SP",
        "niche": "clinic", "category": "dermatologia", "group": "dermatologia",
        "menu_items": MENU_DERMATOLOGIA,
    },
    {
        "name": "Clínica Dermatologia SP", "short_name": "Dermatologia SP",
        "slug": "clinica-dermatologia-sp-mooca",
        "phone": fmt("(11) 2028-0064"), "phone_display": "(11) 2028-0064",
        "email": "contato@clinicadermatologiasp.com.br",
        "tagline": "Dermatologia clínica e estética na Mooca",
        "description": "Clínica completa de dermatologia no Parque da Mooca. Tratamentos clínicos, estéticos e cirúrgicos.",
        "address": "R. Chamantá, 735 - Parque da Mooca, SP",
        "niche": "clinic", "category": "dermatologia", "group": "dermatologia",
        "menu_items": MENU_DERMATOLOGIA,
    },
    {
        "name": "Dra. Jussara Marin Dermatologia", "short_name": "Dra. Jussara Marin",
        "slug": "dra-jussara-marin-dermatologia-tatuape",
        "phone": fmt("(11) 5028-8435"), "phone_display": "(11) 5028-8435",
        "email": "contato@drajussaramarin.com.br",
        "tagline": "Sua pele em boas mãos",
        "description": "Consultório de dermatologia no Tatuapé com atendimento personalizado e tecnologia avançada.",
        "address": "Tatuapé, São Paulo, SP",
        "niche": "clinic", "category": "dermatologia", "group": "dermatologia",
        "menu_items": MENU_DERMATOLOGIA,
    },
    {
        "name": "Dermatoclínica", "short_name": "Dermatoclínica",
        "slug": "dermatoclinica-santana",
        "phone": fmt("(11) 2971-3356"), "phone_display": "(11) 2971-3356",
        "email": "contato@dermatoclinica.com.br",
        "tagline": "Referência em dermatologia em Santana",
        "description": "Clínica de dermatologia em Santana com mais de 15 anos de experiência em saúde da pele.",
        "address": "Santana, São Paulo, SP",
        "niche": "clinic", "category": "dermatologia", "group": "dermatologia",
        "menu_items": MENU_DERMATOLOGIA,
    },

    # ── ADVOCACIA (5) ── uses "clinic" niche with law patches
    {
        "name": "Advocacia Schettini", "short_name": "Schettini Advocacia",
        "slug": "advocacia-schettini-vila-silvia",
        "phone": fmt("(11) 2337-6067"), "phone_display": "(11) 2337-6067",
        "email": "contato@advocaciaschettini.com.br",
        "tagline": "Advocacia de confiança na Zona Norte",
        "description": "Escritório de advocacia na Vila Silvia com atendimento humanizado em diversas áreas do direito.",
        "address": "Vila Silvia, São Paulo, SP",
        "niche": "clinic", "category": "advocacia", "group": "advocacia",
        "menu_items": MENU_ADVOCACIA,
    },
    {
        "name": "Feldmann Advocacia", "short_name": "Feldmann Advocacia",
        "slug": "feldmann-advocacia-centro-sp",
        "phone": fmt("(11) 3254-7384"), "phone_display": "(11) 3254-7384",
        "email": "feldmann@feldmann.adv.br",
        "tagline": "Experiência e dedicação em cada caso",
        "description": "Escritório de advocacia no centro de São Paulo com atuação em direito civil, trabalhista e empresarial.",
        "address": "Centro, São Paulo, SP",
        "niche": "clinic", "category": "advocacia", "group": "advocacia",
        "menu_items": MENU_ADVOCACIA,
    },
    {
        "name": "Mario Solimene Advogados", "short_name": "Mario Solimene",
        "slug": "mario-solimene-advogados-sp",
        "phone": fmt("(11) 3079-1837"), "phone_display": "(11) 3079-1837",
        "email": "contato@mariosolimene.com",
        "tagline": "Advocacia especializada desde 1984",
        "description": "Escritório com mais de 40 anos de experiência em direito civil, familiar, sucessório e imobiliário.",
        "address": "São Paulo, SP",
        "niche": "clinic", "category": "advocacia", "group": "advocacia",
        "menu_items": MENU_ADVOCACIA,
    },
    {
        "name": "Karpat Advogados", "short_name": "Karpat Advogados",
        "slug": "karpat-advogados-pacaembu",
        "phone": fmt("(11) 3095-6000"), "phone_display": "(11) 3095-6000",
        "email": "karpat@karpat.adv.br",
        "tagline": "Soluções jurídicas inteligentes",
        "description": "Escritório de advocacia no Pacaembu com atuação em direito condominial, imobiliário e empresarial.",
        "address": "Av. Pacaembu, 1536 - Pacaembu, SP",
        "niche": "clinic", "category": "advocacia", "group": "advocacia",
        "menu_items": MENU_ADVOCACIA,
    },
    {
        "name": "BP Advogados", "short_name": "BP Advogados",
        "slug": "bp-advogados-vila-olimpia",
        "phone": fmt("(11) 3845-9369"), "phone_display": "(11) 3845-9369",
        "email": "saopaulo1@bpadvogados.com.br",
        "tagline": "Direito acessível e eficiente",
        "description": "Escritório de advocacia na Vila Olímpia com atendimento ágil em diversas áreas jurídicas.",
        "address": "R. Funchal, 573 - sala 51/52 - Vila Olímpia, SP",
        "niche": "clinic", "category": "advocacia", "group": "advocacia",
        "menu_items": MENU_ADVOCACIA,
    },

    # ── VETERINÁRIA (3) ── uses "pet_shop" niche
    {
        "name": "UnicPet Veterinária", "short_name": "UnicPet",
        "slug": "unicpet-veterinaria-tucuruvi",
        "phone": fmt("(11) 3596-2091"), "phone_display": "(11) 3596-2091",
        "email": "atendimentounicpet@gmail.com",
        "tagline": "Saúde e carinho para seu pet",
        "description": "Clínica veterinária no Tucuruvi com atendimento 24h e equipe especializada em cães e gatos.",
        "address": "Av. General Ataliba Leonel, 3090 - Tucuruvi, SP",
        "niche": "pet_shop", "category": "veterinária", "group": "veterinaria",
        "menu_items": MENU_VETERINARIA,
    },
    {
        "name": "Clínica Veterinária Cuidar", "short_name": "Vet Cuidar",
        "slug": "vet-cuidar-vila-mariana",
        "phone": fmt("(11) 5084-5641"), "phone_display": "(11) 5084-5641",
        "email": "contato@clinicaveterinariacuidar.com.br",
        "tagline": "14 anos cuidando de quem você ama",
        "description": "Clínica veterinária na Vila Mariana com mais de 14 anos de experiência em saúde animal.",
        "address": "Av. Lins de Vasconcelos, 1988 - Vila Mariana, SP",
        "niche": "pet_shop", "category": "veterinária", "group": "veterinaria",
        "menu_items": MENU_VETERINARIA,
    },
    {
        "name": "Hospital Veterinário Fratelli", "short_name": "Fratelli Vet",
        "slug": "fratelli-vet-vila-regente-feijo",
        "phone": fmt("(11) 4563-7821"), "phone_display": "(11) 4563-7821",
        "email": "contato@fratellivet.com.br",
        "tagline": "Hospital veterinário 24 horas",
        "description": "Hospital veterinário com atendimento 24h, todos os dias, incluindo feriados. Equipe completa.",
        "address": "Av. Regente Feijó, 501 - Vila Regente Feijó, SP",
        "niche": "pet_shop", "category": "veterinária", "group": "veterinaria",
        "menu_items": MENU_VETERINARIA,
    },

    # ── ODONTOLOGIA (2) ── uses "dentist" niche
    {
        "name": "CIO Brooklin Odontologia", "short_name": "CIO Brooklin",
        "slug": "cio-brooklin-odontologia",
        "phone": fmt("(11) 5102-2314"), "phone_display": "(11) 5102-2314",
        "email": "atendimento@ciobrooklin.com.br",
        "tagline": "Odontologia clínica e estética no Brooklin",
        "description": "Clínica odontológica no Brooklin com tratamentos estéticos e funcionais de alta qualidade.",
        "address": "R. Alcides Ricardini Neves, 12 - sala 1310 - Brooklin, SP",
        "niche": "dentist", "category": "odontologia", "group": "odontologia",
        "menu_items": MENU_ODONTOLOGIA,
    },
    {
        "name": "São Lucas Odontologia", "short_name": "São Lucas Odonto",
        "slug": "sao-lucas-odontologia-parque-sao-lucas",
        "phone": fmt("(11) 2628-8482"), "phone_display": "(11) 2628-8482",
        "email": "contato@odontosaolucas.com.br",
        "tagline": "Seu sorriso merece o melhor",
        "description": "Clínica odontológica no Parque São Lucas com atendimento completo para toda a família.",
        "address": "Av. do Oratório, 2361 - Parque São Lucas, SP",
        "niche": "dentist", "category": "odontologia", "group": "odontologia",
        "menu_items": MENU_ODONTOLOGIA,
    },

    # ── FISIOTERAPIA (1) ── uses "clinic" niche
    {
        "name": "Fisioleste Fisioterapia", "short_name": "Fisioleste",
        "slug": "fisioleste-fisioterapia-vila-matilde",
        "phone": fmt("(11) 98727-0465"), "phone_display": "(11) 98727-0465",
        "email": "fisioterapiafisioleste@gmail.com",
        "tagline": "Fisioterapia especializada na Zona Leste",
        "description": "Clínica de fisioterapia na Vila Matilde com acupuntura, pilates, psicologia e neuropsicologia.",
        "address": "R. Dona Matilde, 698 - Vila Matilde, SP",
        "niche": "clinic", "category": "fisioterapia", "group": "fisioterapia",
        "menu_items": MENU_FISIOTERAPIA,
    },

    # ── FOTOGRAFIA (3) ── uses "beauty_salon" niche (elegant/portfolio feel)
    {
        "name": "Faria Lima Studio", "short_name": "Faria Lima Studio",
        "slug": "faria-lima-studio-fotografia-sp",
        "phone": fmt("(11) 5469-0162"), "phone_display": "(11) 5469-0162",
        "email": "contato@farialimastudio.com.br",
        "tagline": "Estúdio fotográfico na Faria Lima",
        "description": "Estúdio fotográfico profissional na Av. Faria Lima. Fotografia corporativa, produto e eventos.",
        "address": "Av. Brigadeiro Faria Lima, 1234 - cj 151 - Jardim Paulistano, SP",
        "niche": "beauty_salon", "category": "fotografia", "group": "fotografia",
        "menu_items": MENU_FOTOGRAFIA,
    },
    {
        "name": "Studio Imaginar", "short_name": "Studio Imaginar",
        "slug": "studio-imaginar-fotografia-santo-amaro",
        "phone": fmt("(11) 99999-0000"), "phone_display": "São Paulo",
        "email": "mail@studioimaginar.com",
        "tagline": "Fotografia que conta histórias",
        "description": "Estúdio fotográfico em Santo Amaro com mais de 10 anos criando imagens que marcam.",
        "address": "R. Mario Enzio Pasqualucci, 334 - Santo Amaro, SP",
        "niche": "beauty_salon", "category": "fotografia", "group": "fotografia",
        "menu_items": MENU_FOTOGRAFIA,
    },
    {
        "name": "Estúdio Tasso", "short_name": "Estúdio Tasso",
        "slug": "estudio-tasso-fotografia-tatuape",
        "phone": fmt("(11) 99420-6099"), "phone_display": "(11) 99420-6099",
        "email": "contato@estudiotasso.com.br",
        "tagline": "Fotografia profissional no Tatuapé",
        "description": "Estúdio fotográfico no Tatuapé com atendimento de segunda a sábado. Ensaios, produtos e corporativo.",
        "address": "R. José Fernandes Torres, 3 - Tatuapé, SP",
        "niche": "beauty_salon", "category": "fotografia", "group": "fotografia",
        "menu_items": MENU_FOTOGRAFIA,
    },

    # ── PILATES (1) ── uses "gym" niche
    {
        "name": "The Pilates Studio Higienópolis", "short_name": "Pilates Studio",
        "slug": "pilates-studio-higienopolis",
        "phone": fmt("(11) 3825-7485"), "phone_display": "(11) 3825-7485",
        "email": "studiohigienopolis@pilates.com.br",
        "tagline": "Pilates de verdade em Higienópolis",
        "description": "Estúdio de Pilates em Higienópolis com método autêntico e instrutores certificados.",
        "address": "R. Dr. Veiga Filho, 402 - Higienópolis, SP",
        "niche": "gym", "category": "pilates", "group": "pilates",
        "menu_items": MENU_PILATES,
    },
]

# Add missing fields
for b in BUSINESSES:
    b.setdefault("id", None)


# ════════════════════════════════════════════════════════════════
# CONTENT PATCH FUNCTIONS
# ════════════════════════════════════════════════════════════════

def patch_dermatology(html):
    """Patch clinic template for dermatology."""
    html = html.replace(
        '<div class="service-icon">✨</div>\n            <h3>Harmonização Facial</h3>\n            <p>Técnicas avançadas de preenchimento e toxina botulínica para realçar sua beleza natural com naturalidade.</p>',
        '<div class="service-icon">🔬</div>\n            <h3>Dermatologia Clínica</h3>\n            <p>Diagnóstico e tratamento especializado de doenças da pele, cabelos e unhas.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💎</div>\n            <h3>Tratamentos Corporais</h3>\n            <p>Protocolos exclusivos para modelagem corporal, redução de medidas e firmeza da pele.</p>',
        '<div class="service-icon">✨</div>\n            <h3>Dermatologia Estética</h3>\n            <p>Procedimentos estéticos avançados: preenchimento, botox, peeling e harmonização facial.</p>'
    )
    html = html.replace(
        '<div class="service-icon">🌿</div>\n            <h3>Limpeza de Pele</h3>\n            <p>Limpeza profunda com produtos premium, extrações delicadas e hidratação intensiva.</p>',
        '<div class="service-icon">💡</div>\n            <h3>Laser e Tecnologia</h3>\n            <p>Tratamentos com laser de última geração para manchas, cicatrizes e rejuvenescimento.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💆</div>\n            <h3>Rejuvenescimento</h3>\n            <p>Bioestimuladores, microagulhamento e peelings para uma pele mais jovem e luminosa.</p>',
        '<div class="service-icon">🧴</div>\n            <h3>Tratamento de Acne</h3>\n            <p>Protocolos personalizados para controle de acne, oleosidade e cicatrizes.</p>'
    )
    # Reviews
    html = html.replace(
        "Resultado incrível! A equipe é super atenciosa e o ambiente transmite muita confiança. Minha pele nunca esteve tão bonita!",
        "Minha pele melhorou 100% após o tratamento. Equipe super qualificada e atenciosa. Recomendo muito!"
    )
    html = html.replace(
        "Fiz harmonização facial e ficou super natural. As profissionais são extremamente qualificadas e cuidadosas.",
        "Fiz tratamento de manchas com laser e o resultado foi incrível. Profissionais excelentes!"
    )
    html = html.replace(
        "Melhor clínica de estética que já frequentei! Equipamentos modernos e resultados reais. Recomendo de olhos fechados.",
        "Melhor dermatologista que já consultei! Diagnóstico preciso e tratamento eficaz. Super recomendo."
    )
    # Gallery
    html = html.replace("https://images.unsplash.com/photo-1629909615957-be38d48fbbe4", "https://images.unsplash.com/photo-1612349317150-e413f6a5b16d")
    html = html.replace("https://images.unsplash.com/photo-1570172619644-dfd03ed5d881", "https://images.unsplash.com/photo-1576091160550-2173dba999ef")
    html = html.replace("https://images.unsplash.com/photo-1560750588-73207b1ef5b8", "https://images.unsplash.com/photo-1559757148-5c350d0d3c56")
    html = html.replace("https://images.unsplash.com/photo-1607779097040-26e80aa78e66", "https://images.unsplash.com/photo-1487412720507-e7ab37603c6f")
    html = html.replace("https://images.unsplash.com/photo-1516975080664-ed2fc6a32937", "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e")
    # CTA
    html = html.replace("Agende sua avaliação gratuita", "Agende sua consulta")
    html = html.replace(
        "Conheça nossos tratamentos e descubra o protocolo ideal para você. Primeira consulta sem compromisso.",
        "Cuide da saúde da sua pele com quem entende. Agende uma consulta e conheça nossos tratamentos."
    )
    html = html.replace("Agendar Avaliação", "Agendar Consulta")
    html = html.replace("Nossos Tratamentos", "Nossos Serviços")
    return html


def patch_advocacia(html):
    """Patch clinic template for law firms."""
    # Hero image
    html = html.replace(
        "https://images.unsplash.com/photo-1631217868264-e5b90bb7e133",
        "https://images.unsplash.com/photo-1589829545856-d10d557cf95f"
    )
    # Services
    html = html.replace(
        '<div class="service-icon">✨</div>\n            <h3>Harmonização Facial</h3>\n            <p>Técnicas avançadas de preenchimento e toxina botulínica para realçar sua beleza natural com naturalidade.</p>',
        '<div class="service-icon">⚖️</div>\n            <h3>Direito Trabalhista</h3>\n            <p>Defesa em ações trabalhistas, rescisões, acordos e consultoria preventiva para empresas.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💎</div>\n            <h3>Tratamentos Corporais</h3>\n            <p>Protocolos exclusivos para modelagem corporal, redução de medidas e firmeza da pele.</p>',
        '<div class="service-icon">📋</div>\n            <h3>Direito Civil</h3>\n            <p>Contratos, cobranças, indenizações e ações de responsabilidade civil.</p>'
    )
    html = html.replace(
        '<div class="service-icon">🌿</div>\n            <h3>Limpeza de Pele</h3>\n            <p>Limpeza profunda com produtos premium, extrações delicadas e hidratação intensiva.</p>',
        '<div class="service-icon">🏠</div>\n            <h3>Direito Imobiliário</h3>\n            <p>Compra, venda, locação, usucapião e regularização de imóveis.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💆</div>\n            <h3>Rejuvenescimento</h3>\n            <p>Bioestimuladores, microagulhamento e peelings para uma pele mais jovem e luminosa.</p>',
        '<div class="service-icon">👨‍👩‍👧</div>\n            <h3>Direito de Família</h3>\n            <p>Divórcio, guarda, pensão alimentícia e inventário com atendimento humanizado.</p>'
    )
    # Reviews
    html = html.replace(
        "Resultado incrível! A equipe é super atenciosa e o ambiente transmite muita confiança. Minha pele nunca esteve tão bonita!",
        "Ganhei minha causa trabalhista graças à dedicação da equipe. Profissionais competentes e acessíveis!"
    )
    html = html.replace(
        "Fiz harmonização facial e ficou super natural. As profissionais são extremamente qualificadas e cuidadosas.",
        "Resolveram meu caso de inventário com agilidade e transparência. Recomendo de olhos fechados."
    )
    html = html.replace(
        "Melhor clínica de estética que já frequentei! Equipamentos modernos e resultados reais. Recomendo de olhos fechados.",
        "Excelente escritório! Atendimento humanizado e resultado além das expectativas. Nota 10!"
    )
    # Gallery
    html = html.replace("https://images.unsplash.com/photo-1629909615957-be38d48fbbe4", "https://images.unsplash.com/photo-1589829545856-d10d557cf95f")
    html = html.replace("https://images.unsplash.com/photo-1570172619644-dfd03ed5d881", "https://images.unsplash.com/photo-1450101499163-c8848c66ca85")
    html = html.replace("https://images.unsplash.com/photo-1560750588-73207b1ef5b8", "https://images.unsplash.com/photo-1521737852567-6949f3f9f2b5")
    html = html.replace("https://images.unsplash.com/photo-1519494026892-80bbd2d6fd0d", "https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d")
    html = html.replace("https://images.unsplash.com/photo-1607779097040-26e80aa78e66", "https://images.unsplash.com/photo-1560518883-ce09059eeffa")
    html = html.replace("https://images.unsplash.com/photo-1516975080664-ed2fc6a32937", "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e")
    # CTA
    html = html.replace("Agende sua avaliação gratuita", "Consulte um advogado")
    html = html.replace(
        "Conheça nossos tratamentos e descubra o protocolo ideal para você. Primeira consulta sem compromisso.",
        "Fale com um advogado especializado e entenda seus direitos. Primeira consulta sem compromisso."
    )
    html = html.replace("Agendar Avaliação", "Agendar Consulta")
    html = html.replace("Nossos Tratamentos", "Áreas de Atuação")
    html = html.replace("Cuidados personalizados para você", "Soluções jurídicas para você")
    return html


def patch_fisioterapia(html):
    """Patch clinic template for physiotherapy."""
    # Services
    html = html.replace(
        '<div class="service-icon">✨</div>\n            <h3>Harmonização Facial</h3>\n            <p>Técnicas avançadas de preenchimento e toxina botulínica para realçar sua beleza natural com naturalidade.</p>',
        '<div class="service-icon">🦴</div>\n            <h3>Fisioterapia Ortopédica</h3>\n            <p>Tratamento de lesões musculares, articulares e recuperação pós-operatória.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💎</div>\n            <h3>Tratamentos Corporais</h3>\n            <p>Protocolos exclusivos para modelagem corporal, redução de medidas e firmeza da pele.</p>',
        '<div class="service-icon">🧘</div>\n            <h3>RPG e Postura</h3>\n            <p>Reeducação postural global para dores crônicas e correção de desvios posturais.</p>'
    )
    html = html.replace(
        '<div class="service-icon">🌿</div>\n            <h3>Limpeza de Pele</h3>\n            <p>Limpeza profunda com produtos premium, extrações delicadas e hidratação intensiva.</p>',
        '<div class="service-icon">🏋️</div>\n            <h3>Pilates Clínico</h3>\n            <p>Pilates terapêutico com fisioterapeuta para reabilitação e fortalecimento muscular.</p>'
    )
    html = html.replace(
        '<div class="service-icon">💆</div>\n            <h3>Rejuvenescimento</h3>\n            <p>Bioestimuladores, microagulhamento e peelings para uma pele mais jovem e luminosa.</p>',
        '<div class="service-icon">📍</div>\n            <h3>Acupuntura</h3>\n            <p>Acupuntura para alívio de dores, ansiedade e melhora do bem-estar geral.</p>'
    )
    # Reviews
    html = html.replace(
        "Resultado incrível! A equipe é super atenciosa e o ambiente transmite muita confiança. Minha pele nunca esteve tão bonita!",
        "Voltei a correr depois de 6 meses de tratamento. Equipe incrível e muito dedicada!"
    )
    html = html.replace(
        "Fiz harmonização facial e ficou super natural. As profissionais são extremamente qualificadas e cuidadosas.",
        "A RPG mudou minha vida. Minhas dores nas costas praticamente sumiram. Super recomendo!"
    )
    html = html.replace(
        "Melhor clínica de estética que já frequentei! Equipamentos modernos e resultados reais. Recomendo de olhos fechados.",
        "Melhor clínica de fisioterapia da região! Ambiente acolhedor e profissionais de primeira."
    )
    # Gallery
    html = html.replace("https://images.unsplash.com/photo-1629909615957-be38d48fbbe4", "https://images.unsplash.com/photo-1576091160550-2173dba999ef")
    html = html.replace("https://images.unsplash.com/photo-1570172619644-dfd03ed5d881", "https://images.unsplash.com/photo-1544367567-0f2fcb009e0b")
    html = html.replace("https://images.unsplash.com/photo-1560750588-73207b1ef5b8", "https://images.unsplash.com/photo-1518611012118-696072aa579a")
    html = html.replace("https://images.unsplash.com/photo-1607779097040-26e80aa78e66", "https://images.unsplash.com/photo-1571019614242-c5c5dee9f50b")
    html = html.replace("https://images.unsplash.com/photo-1516975080664-ed2fc6a32937", "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e")
    # CTA
    html = html.replace("Agende sua avaliação gratuita", "Agende sua avaliação")
    html = html.replace(
        "Conheça nossos tratamentos e descubra o protocolo ideal para você. Primeira consulta sem compromisso.",
        "Recupere sua qualidade de vida com fisioterapia especializada. Primeira avaliação sem compromisso."
    )
    html = html.replace("Agendar Avaliação", "Agendar Avaliação")
    html = html.replace("Nossos Tratamentos", "Nossos Serviços")
    html = html.replace("Cuidados personalizados para você", "Reabilitação e bem-estar para você")
    return html


def patch_fotografia(html):
    """Patch beauty_salon template for photography studios."""
    # Hero image
    html = html.replace(
        "https://images.unsplash.com/photo-1560066984-138dadb4c035",
        "https://images.unsplash.com/photo-1452587925148-ce544e77e70d"
    )
    # Gallery
    html = html.replace("https://images.unsplash.com/photo-1629909615957-be38d48fbbe4", "https://images.unsplash.com/photo-1452587925148-ce544e77e70d")
    html = html.replace("https://images.unsplash.com/photo-1570172619644-dfd03ed5d881", "https://images.unsplash.com/photo-1556761175-4b46a572b786")
    html = html.replace("https://images.unsplash.com/photo-1560750588-73207b1ef5b8", "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f")
    html = html.replace("https://images.unsplash.com/photo-1519494026892-80bbd2d6fd0d", "https://images.unsplash.com/photo-1540575467063-178a50c2df87")
    html = html.replace("https://images.unsplash.com/photo-1607779097040-26e80aa78e66", "https://images.unsplash.com/photo-1494790108377-be9c29b29330")
    html = html.replace("https://images.unsplash.com/photo-1516975080664-ed2fc6a32937", "https://images.unsplash.com/photo-1523275335684-37898b6baf30")
    # Reviews
    html = html.replace(
        "Experiência incrível! Atendimento impecável e qualidade excepcional. Voltaremos com certeza.",
        "Fotos corporativas ficaram sensacionais! Toda a equipe adorou o resultado. Super profissionais!"
    )
    html = html.replace(
        "Superou todas as expectativas. Profissionalismo de alto nível. Recomendo fortemente.",
        "Ensaio fotográfico incrível! As fotos ficaram lindas e o estúdio é super bem equipado."
    )
    html = html.replace(
        "Ambiente sofisticado, equipe atenciosa. Fiquei muito satisfeita com todo o processo.",
        "Fotos de produto para meu e-commerce ficaram perfeitas. Profissionalismo e qualidade nota 10!"
    )
    return html


def patch_pilates(html):
    """Patch gym template for pilates studio."""
    # Hero image
    html = html.replace(
        "https://images.unsplash.com/photo-1534438327276-14e5300c3a48",
        "https://images.unsplash.com/photo-1518611012118-696072aa579a"
    )
    # Reviews (gym has generic reviews)
    html = html.replace(
        "Experiência incrível! Atendimento impecável e qualidade excepcional. Voltaremos com certeza.",
        "As aulas de Pilates mudaram minha postura e disposição! Instrutores super qualificados."
    )
    html = html.replace(
        "Superou todas as expectativas. Profissionalismo de alto nível. Recomendo fortemente.",
        "Faço Pilates aqui há 2 anos e minha dor nas costas sumiu. Ambiente lindo e acolhedor!"
    )
    html = html.replace(
        "Ambiente sofisticado, equipe atenciosa. Fiquei muito satisfeita com todo o processo.",
        "Melhor estúdio de Pilates de SP! Turmas pequenas e atenção individualizada. Recomendo!"
    )
    return html


PATCH_FN = {
    "dermatologia": patch_dermatology,
    "advocacia": patch_advocacia,
    "fisioterapia": patch_fisioterapia,
    "fotografia": patch_fotografia,
    "pilates": patch_pilates,
}


# ════════════════════════════════════════════════════════════════
# EMAIL BUILDER
# ════════════════════════════════════════════════════════════════

SEARCH_TERMS = {
    "dermatologia": "dermatologista",
    "advocacia": "advogado",
    "veterinaria": "veterinário",
    "odontologia": "dentista",
    "fisioterapia": "fisioterapeuta",
    "fotografia": "fotógrafo",
    "pilates": "pilates",
}

PLACE_TYPE = {
    "dermatologia": "a clínica",
    "advocacia": "o escritório",
    "veterinaria": "a clínica",
    "odontologia": "o consultório",
    "fisioterapia": "a clínica",
    "fotografia": "o estúdio",
    "pilates": "o estúdio",
}

PLACE_TYPE_SITE = {
    "dermatologia": "a clínica",
    "advocacia": "o escritório",
    "veterinaria": "a clínica",
    "odontologia": "o consultório",
    "fisioterapia": "a clínica",
    "fotografia": "o estúdio",
    "pilates": "o estúdio",
}


def build_email(name, slug, group):
    mockup_url = f"{APP_URL}/mockup/{slug}"
    search_term = SEARCH_TERMS.get(group, "serviços")
    place = PLACE_TYPE.get(group, "o negócio")
    place_site = PLACE_TYPE_SITE.get(group, "o negócio")

    subject = f"{name} — fiz uma prévia de site pra vocês (grátis)"

    text_body = f"""Oi, tudo bem?

Me chamo André Almeida, do Seu Negócio. Encontrei {place} {name} pesquisando na internet e curti muito o trabalho de vocês.

Fiz uma prévia de como ficaria um site profissional para {place_site} — totalmente grátis, só pra vocês verem:

{mockup_url}

Além de sites, também ajudo negócios a:

- Aparecer nas primeiras posições do Google (pra quem busca {search_term} na região encontrar vocês primeiro)
- Atrair mais clientes pela internet com anúncios estratégicos
- Ter atendimento automático no WhatsApp com inteligência artificial

Se fizer sentido, é só me responder ou chamar no WhatsApp: (11) 99259-8585

Sem compromisso nenhum!

André Almeida
Seu Negócio"""

    search_html = search_term.replace("ó", "&oacute;").replace("á", "&aacute;").replace("é", "&eacute;")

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
            <p style="margin:0 0 16px;">Me chamo <strong>Andr&eacute; Almeida</strong>, do <strong>Seu Neg&oacute;cio</strong>. Encontrei <strong>{name}</strong> pesquisando na internet e curti muito o trabalho de voc&ecirc;s.</p>
            <p style="margin:0 0 16px;">Fiz uma pr&eacute;via de como ficaria um <strong>site profissional</strong> &mdash; totalmente gr&aacute;tis, s&oacute; pra voc&ecirc;s verem:</p>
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
                <tr><td style="padding:6px 0; font-size:14px;">&#x1F50D; <strong>Aparecer primeiro no Google</strong> &mdash; pra quem busca {search_html} na regi&atilde;o encontrar voc&ecirc;s</td></tr>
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


# ════════════════════════════════════════════════════════════════
# HELPERS
# ════════════════════════════════════════════════════════════════

def test_url(url):
    try:
        result = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-L", "--max-time", "10", url],
            capture_output=True, text=True, timeout=15
        )
        return result.stdout.strip() == "200"
    except:
        return False


# ════════════════════════════════════════════════════════════════
# MAIN
# ════════════════════════════════════════════════════════════════

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)

    print("=" * 60)
    print(f"[{datetime.now()}] MULTI-NICHE BATCH — 20 NEGÓCIOS")
    print("=" * 60)

    # ── Step 1: Insert leads ──
    print("\n📝 INSERINDO LEADS...")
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
                (biz["name"], biz["phone_display"], biz["email"], biz["address"], biz["category"], "discovered")
            )
            biz["id"] = cur.lastrowid
            conn.commit()
            print(f"  ✅ {biz['name']} → ID {biz['id']} [{biz['group']}]")

    # ── Step 2: Generate mockups ──
    print(f"\n{'='*60}")
    print("GERANDO MOCKUPS...")
    print(f"{'='*60}")
    for biz in BUSINESSES:
        niche_config = NICHES[biz["niche"]]
        html = generate_mockup(biz, niche_config)

        # Apply niche-specific content patches
        patch_fn = PATCH_FN.get(biz["group"])
        if patch_fn:
            html = patch_fn(html)

        filename = f"mockup_{biz['slug']}.html"
        filepath = os.path.join(OUTPUT_DIR, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(html)

        conn.execute(
            "UPDATE leads SET mockup_slug = ?, mockup_url = ? WHERE id = ?",
            (biz["slug"], f"{APP_URL}/mockup/{biz['slug']}", biz["id"])
        )
        conn.commit()
        print(f"  ✅ {filename} [{biz['group']}]")

    # ── Step 3: Test images ──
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
            if "/track/" in url or "fonts.googleapis" in url:
                continue
            if test_url(url):
                total_ok += 1
            else:
                total_fail += 1
                print(f"  ❌ {biz['name']}: {url[:80]}")
                content = html
                content = content.replace(url, "https://images.unsplash.com/photo-1573497019940-1c28c88b4f3e?w=500&q=80")
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                html = content
                print(f"  🔄 Substituída")

    print(f"\n✅ OK: {total_ok} | ❌ Corrigidas: {total_fail}")

    # ── Step 4: Deploy to container ──
    print(f"\n{'='*60}")
    print("DEPLOY PARA CONTAINER...")
    print(f"{'='*60}")
    conn.close()

    # Sync DB locally
    container_db = os.path.expanduser("~/n8n-local/data/autoprospector/prospector.db")
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)

    # Copy mockups to container
    for biz in BUSINESSES:
        src = os.path.join(OUTPUT_DIR, f"mockup_{biz['slug']}.html")
        os.system(f'docker cp "{src}" autoprospector-local:/app/generated_sites/')
    print("  ✅ Mockups copiados")

    # CRITICAL: Sync DB to /data/prospector.db (correct path!)
    os.system(f'docker cp "{DB_PATH}" autoprospector-local:/data/prospector.db')
    os.system(f'docker cp "{DB_PATH}" autoprospector-local:/app/prospector.db')
    print("  ✅ DB sincronizado (/data/ e /app/)")

    # ── Step 5: Test server links ──
    print(f"\n{'='*60}")
    print("TESTANDO LINKS NO SERVIDOR...")
    print(f"{'='*60}")
    working = []
    failed = []
    for biz in BUSINESSES:
        url = f"{APP_URL}/mockup/{biz['slug']}"
        if test_url(url):
            print(f"  ✅ {biz['slug']}")
            working.append(biz)
        else:
            print(f"  ❌ {biz['slug']}")
            failed.append(biz)

    if failed:
        print(f"\n⚠️ {len(failed)} links falharam. Tentando re-sync...")
        os.system(f'docker cp "{DB_PATH}" autoprospector-local:/data/prospector.db')
        time.sleep(3)
        still_failed = []
        for biz in failed:
            url = f"{APP_URL}/mockup/{biz['slug']}"
            if test_url(url):
                print(f"  ✅ {biz['slug']} (OK no retry)")
                working.append(biz)
            else:
                print(f"  ❌ {biz['slug']} (still failing)")
                still_failed.append(biz)
        failed = still_failed

    print(f"\n📊 Links: {len(working)} OK | {len(failed)} falharam")

    # ── Step 6: Send emails ──
    print(f"\n{'='*60}")
    print("ENVIANDO EMAILS...")
    print(f"{'='*60}")
    conn = sqlite3.connect(DB_PATH)
    results = []

    for biz in BUSINESSES:
        url = f"{APP_URL}/mockup/{biz['slug']}"
        if biz in failed:
            print(f"  ⏭ {biz['name']} — link não funciona")
            results.append({"name": biz["name"], "status": "skipped"})
            continue

        subject, text_body, html_body = build_email(biz["name"], biz["slug"], biz["group"])
        print(f"\n→ {biz['name']} ({biz['email']}) [{biz['group']}]")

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

    # ── Step 7: Final sync ──
    if os.path.exists(os.path.dirname(container_db)):
        shutil.copy2(DB_PATH, container_db)
    os.system(f'docker cp "{DB_PATH}" autoprospector-local:/data/prospector.db')
    os.system(f'docker cp "{DB_PATH}" autoprospector-local:/app/prospector.db')

    # ── Results ──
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
