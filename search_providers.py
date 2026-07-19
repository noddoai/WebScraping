"""
search_providers.py – Motores de búsqueda de contingencia para redes sociales.
"""

import re
import time
import random
import requests
from typing import Optional
from urllib.parse import unquote
from bs4 import BeautifulSoup


class BaseSearchProvider:
    """Clase base para proveedores de búsqueda de contingencia."""
    def search_instagram(self, name: str, city: str) -> Optional[str]:
        """Busca el enlace de Instagram para el comercio dado."""
        raise NotImplementedError("Subclasses must implement this method")


class YahooScraperProvider(BaseSearchProvider):
    """Buscador gratuito basado en scraping directo a Yahoo."""
    def __init__(self, timeout: int = 10):
        self.timeout = timeout
        self.user_agents = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/119.0"
        ]

    def search_instagram(self, name: str, city: str) -> Optional[str]:
        clean_name = name.strip()
        first_word_city = city.split(",")[0].strip() if city else ""
        
        EXCLUDED_PATHS = (
            "p", "reel", "stories", "explore", "accounts", "tag", "c", 
            "developer", "about", "search", "directory", "legal", "terms", 
            "privacy", "policies", "help", "login", "emails", "places", "reels"
        )
        
        # Determinar las consultas según la longitud del nombre
        if len(clean_name) < 8 and first_word_city:
            query_1 = f"site:instagram.com {clean_name} {first_word_city}"
            query_2 = f"instagram {clean_name} {first_word_city}"
        else:
            query_1 = f"site:instagram.com {clean_name}"
            query_2 = f"instagram {clean_name}"

        session = requests.Session()
        
        for query in [query_1, query_2]:
            url = "https://search.yahoo.com/search"
            params = {"p": query}
            
            retries = 2
            for attempt in range(retries):
                try:
                    ua = random.choice(self.user_agents)
                    session.headers.update({
                        "User-Agent": ua,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
                        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
                    })
                    
                    response = session.get(url, params=params, timeout=self.timeout)
                    if response.status_code == 200:
                        soup = BeautifulSoup(response.text, "lxml")
                        for tag in soup.find_all("a", href=True):
                            href = tag["href"]
                            decoded_href = unquote(href)
                            
                            match = re.search(r"instagram\.com/([a-zA-Z0-9_\.]+)", decoded_href, re.IGNORECASE)
                            if match:
                                username = match.group(1)
                                if username.lower() not in EXCLUDED_PATHS:
                                    return f"https://www.instagram.com/{username.lower()}/"
                        break  # Búsqueda terminada en este intento (código 200)
                    elif response.status_code == 500:
                        if attempt < retries - 1:
                            time.sleep(2)
                    else:
                        break
                except Exception:
                    if attempt < retries - 1:
                        time.sleep(2)
                        
        return None


class SerpApiProvider(BaseSearchProvider):
    """Buscador confiable que utiliza la API de SerpApi (búsquedas reales en Google)."""
    def __init__(self, api_key: str, timeout: int = 10):
        self.api_key = api_key
        self.timeout = timeout

    def search_instagram(self, name: str, city: str) -> Optional[str]:
        if not self.api_key:
            print("    [SerpApi] ✗ API Key no configurada en config.json.")
            return None
            
        clean_name = name.strip()
        first_word_city = city.split(",")[0].strip() if city else ""
        
        EXCLUDED_PATHS = (
            "p", "reel", "stories", "explore", "accounts", "tag", "c", 
            "developer", "about", "search", "directory", "legal", "terms", 
            "privacy", "policies", "help", "login", "emails", "places", "reels"
        )
        
        query = f"site:instagram.com {clean_name}"
        if first_word_city:
            query += f" {first_word_city}"
            
        url = "https://serpapi.com/search"
        params = {
            "q": query,
            "engine": "google",
            "api_key": self.api_key,
            "num": 5
        }
        
        try:
            response = requests.get(url, params=params, timeout=self.timeout)
            if response.status_code == 200:
                data = response.json()
                for result in data.get("organic_results", []):
                    link = result.get("link", "")
                    match = re.search(r"instagram\.com/([a-zA-Z0-9_\.]+)", link, re.IGNORECASE)
                    if match:
                        username = match.group(1)
                        if username.lower() not in EXCLUDED_PATHS:
                            return f"https://www.instagram.com/{username.lower()}/"
            else:
                print(f"    [SerpApi] ✗ Error HTTP: {response.status_code}")
        except Exception as e:
            print(f"    [SerpApi] ✗ Excepción durante la búsqueda: {e}")
            
        return None
