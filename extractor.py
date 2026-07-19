"""
extractor.py – Extracción de datos de contacto desde sitios web de negocios.

Visita el sitio web de cada prospecto y busca:
- Enlaces a Instagram
- Enlaces a WhatsApp (wa.me, api.whatsapp.com)
- Enlaces a Facebook
- Direcciones de email
"""

import re
import time
from typing import Optional

import requests
from urllib.parse import urljoin, urlparse, unquote

from bs4 import BeautifulSoup


# Timeout para las solicitudes HTTP a sitios de terceros
REQUEST_TIMEOUT = 10

# User-Agent para simular un navegador real y evitar bloqueos
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
}

# Regex para encontrar emails
EMAIL_REGEX = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
    re.IGNORECASE,
)

# Dominios que NO son emails reales (falsos positivos comunes)
EMAIL_BLACKLIST = {
    "example.com", "sentry.io", "wixpress.com", "googleapis.com",
    "w3.org", "schema.org", "facebook.com", "twitter.com",
    "yoursite.com", "domain.com", "email.com",
}


def _fetch_page(url: str) -> Optional[str]:
    """Descarga el HTML de una URL de forma segura."""
    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
        )
        response.raise_for_status()

        # Solo procesar respuestas HTML
        content_type = response.headers.get("Content-Type", "")
        if "text/html" not in content_type:
            return None

        return response.text
    except requests.RequestException:
        return None


def _extract_links(soup: BeautifulSoup, base_url: str) -> list:
    """Extrae todos los href de la página."""
    links = []
    for tag in soup.find_all("a", href=True):
        href = tag["href"].strip()
        if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
            links.append(urljoin(base_url, href))
        elif href.startswith("mailto:"):
            links.append(href)
    return links


def _find_instagram(links: list, html_text: str) -> Optional[str]:
    """Busca el perfil de Instagram en los enlaces de la página."""
    for link in links:
        parsed = urlparse(link.lower())
        if "instagram.com" in parsed.netloc:
            # Limpiar la URL para obtener el perfil
            path = parsed.path.strip("/").split("/")[0] if parsed.path.strip("/") else None
            if path and path not in ("p", "reel", "stories", "explore", "accounts"):
                return f"https://www.instagram.com/{path}/"
    return None


def _find_facebook(links: list) -> Optional[str]:
    """Busca el perfil de Facebook en los enlaces."""
    for link in links:
        parsed = urlparse(link.lower())
        if "facebook.com" in parsed.netloc or "fb.com" in parsed.netloc:
            path = parsed.path.strip("/")
            if path and path not in ("sharer", "share", "dialog", "plugins"):
                return link
    return None


def _find_whatsapp(links: list, html_text: str) -> Optional[str]:
    """
    Busca enlaces de WhatsApp. Prioriza wa.me y api.whatsapp.com.
    También busca números de WhatsApp en el texto de la página.
    """
    for link in links:
        lower = link.lower()
        if "wa.me/" in lower or "api.whatsapp.com" in lower or "chat.whatsapp.com" in lower:
            return link

    # Buscar patrones como "wa.me/549..." en el texto plano
    wa_pattern = re.compile(r"wa\.me/(\d+)", re.IGNORECASE)
    match = wa_pattern.search(html_text)
    if match:
        return f"https://wa.me/{match.group(1)}"

    return None


def _find_emails(html_text: str, links: list) -> Optional[str]:
    """
    Extrae emails del HTML y de los enlaces mailto:.
    Filtra dominios de falsos positivos.
    """
    emails = set()

    # De enlaces mailto:
    for link in links:
        if link.startswith("mailto:"):
            email = link.replace("mailto:", "").split("?")[0].strip()
            if email:
                emails.add(email.lower())

    # Del texto HTML
    for match in EMAIL_REGEX.findall(html_text):
        email = match.lower()
        domain = email.split("@")[1] if "@" in email else ""
        if domain not in EMAIL_BLACKLIST and not domain.endswith(".png") and not domain.endswith(".jpg"):
            emails.add(email)

    # Retornar el primer email encontrado (o None)
    if emails:
        # Priorizar emails con dominios del propio negocio (no gmail/hotmail genéricos)
        custom_emails = [e for e in emails if not any(
            provider in e for provider in ["gmail.com", "hotmail.com", "yahoo.com", "outlook.com"]
        )]
        if custom_emails:
            return custom_emails[0]
        return list(emails)[0]

    return None


def _find_contact_pages(soup: BeautifulSoup, base_url: str) -> list:
    """Busca URLs de páginas de contacto dentro del sitio."""
    contact_keywords = ["contacto", "contact", "contactenos", "contactanos", "nosotros", "about"]
    contact_urls = []
    for tag in soup.find_all("a", href=True):
        href = tag["href"].strip().lower()
        text = tag.get_text(strip=True).lower()
        combined = href + " " + text
        if any(kw in combined for kw in contact_keywords):
            full_url = urljoin(base_url, tag["href"].strip())
            # Solo seguir enlaces del mismo dominio
            if urlparse(full_url).netloc == urlparse(base_url).netloc:
                contact_urls.append(full_url)
    return list(set(contact_urls))[:3]  # Máximo 3 páginas internas


def extract_contacts(website_url: str) -> dict:
    """
    Función principal: visita un sitio web y extrae Instagram, Facebook,
    WhatsApp y email.
    
    Primero analiza la página principal, luego intenta páginas de contacto
    si no encontró toda la información.
    
    Retorna: {"instagram": ..., "facebook": ..., "whatsapp": ..., "email": ...}
    """
    result = {
        "instagram": None,
        "facebook": None,
        "whatsapp": None,
        "email": None,
    }

    # Asegurar que la URL tenga protocolo
    if not website_url.startswith("http"):
        website_url = "https://" + website_url

    # 1. Analizar página principal
    html = _fetch_page(website_url)
    if not html:
        return result

    soup = BeautifulSoup(html, "lxml")
    links = _extract_links(soup, website_url)

    result["instagram"] = _find_instagram(links, html)
    result["facebook"] = _find_facebook(links)
    result["whatsapp"] = _find_whatsapp(links, html)
    result["email"] = _find_emails(html, links)

    # 2. Si falta info, buscar en páginas de contacto internas
    missing = not result["instagram"] or not result["whatsapp"] or not result["email"]
    if missing:
        contact_pages = _find_contact_pages(soup, website_url)
        for contact_url in contact_pages:
            contact_html = _fetch_page(contact_url)
            if not contact_html:
                continue

            contact_soup = BeautifulSoup(contact_html, "lxml")
            contact_links = _extract_links(contact_soup, contact_url)

            if not result["instagram"]:
                result["instagram"] = _find_instagram(contact_links, contact_html)
            if not result["facebook"]:
                result["facebook"] = _find_facebook(contact_links)
            if not result["whatsapp"]:
                result["whatsapp"] = _find_whatsapp(contact_links, contact_html)
            if not result["email"]:
                result["email"] = _find_emails(contact_html, contact_links)

            # Si ya encontramos todo, parar
            if all(result.values()):
                break

    return result
