import os
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    # Google Maps
    google_maps_api_key: str = ""

    # AI
    gemini_api_key: str = ""
    anthropic_api_key: str = ""

    # Email
    smtp_email: str = ""
    smtp_password: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993

    # Stripe
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    # WhatsApp
    whatsapp_enabled: bool = False
    whatsapp_sender_phone: str = ""

    # App
    app_url: str = "http://localhost:8000"
    app_secret: str = "change-this"
    admin_password: str = "admin123"

    # Prospecting
    default_city: str = "São Paulo"
    default_country: str = "BR"
    default_language: str = "pt-BR"
    max_outreach_per_day: int = 20
    website_price_brl: int = 497

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
