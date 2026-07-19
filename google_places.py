"""
google_places.py – Módulo de búsqueda de negocios usando Google Places API.

Realiza búsquedas de texto (Text Search) para encontrar restaurantes y bares
en una ciudad/región, y luego obtiene los detalles de cada local (teléfono,
sitio web, URL de Google Maps).
"""

import time
import requests


# Endpoints de la API
TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
PLACE_DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"


def search_places(api_key: str, query: str, max_results: int = 60, delay: float = 1.5) -> list:
    """
    Busca negocios en Google Places API usando Text Search.
    
    Retorna una lista de diccionarios con datos básicos:
    place_id, name, address, rating, total_ratings, google_maps_url.
    
    Google devuelve hasta 20 resultados por página, con un máximo de 3 páginas
    (60 resultados totales) usando next_page_token.
    """
    results = []
    params = {
        "query": query,
        "key": api_key,
        "language": "es",
    }

    page = 1
    while len(results) < max_results:
        print(f"    Página {page} de resultados...")
        try:
            response = requests.get(TEXT_SEARCH_URL, params=params, timeout=15)
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as e:
            print(f"    ✗ Error en la solicitud HTTP: {e}")
            break

        status = data.get("status")
        if status == "ZERO_RESULTS":
            print("    ⚠ No se encontraron resultados para esta búsqueda.")
            break
        elif status == "REQUEST_DENIED":
            error_msg = data.get("error_message", "Sin detalle.")
            print(f"    ✗ API Key rechazada: {error_msg}")
            break
        elif status == "OVER_QUERY_LIMIT":
            print("    ✗ Se alcanzó el límite de consultas de la API.")
            break
        elif status not in ("OK",):
            print(f"    ✗ Estado inesperado de la API: {status}")
            break

        for place in data.get("results", []):
            results.append({
                "place_id": place.get("place_id"),
                "name": place.get("name"),
                "address": place.get("formatted_address"),
                "rating": place.get("rating"),
                "total_ratings": place.get("user_ratings_total"),
            })

            if len(results) >= max_results:
                break

        next_token = data.get("next_page_token")
        if not next_token:
            break

        # Google requiere un delay antes de usar el next_page_token
        time.sleep(max(2.0, delay))
        params = {
            "pagetoken": next_token,
            "key": api_key,
        }
        page += 1

    return results


def get_place_details(api_key: str, place_id: str, delay: float = 0.3) -> dict:
    """
    Obtiene los detalles de un local específico: teléfono, sitio web y URL de Maps.
    
    Usa field masks para minimizar el costo de la API.
    Costo: ~$3 por cada 1000 llamadas (Contact fields).
    """
    params = {
        "place_id": place_id,
        "fields": "formatted_phone_number,international_phone_number,website,url",
        "key": api_key,
        "language": "es",
    }

    try:
        response = requests.get(PLACE_DETAILS_URL, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        print(f"      ✗ Error obteniendo detalles: {e}")
        return {}

    if data.get("status") != "OK":
        return {}

    result = data.get("result", {})
    time.sleep(delay)

    return {
        "phone": result.get("international_phone_number") or result.get("formatted_phone_number"),
        "website": result.get("website"),
        "google_maps_url": result.get("url"),
    }
