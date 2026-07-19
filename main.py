"""
main.py – Script principal del Prospector de noddo.

Lee la configuración, busca negocios en Google Places API,
enriquece cada prospecto con datos de contacto extraídos de sus sitios web,
guarda todo en SQLite y exporta a Excel.

Uso:
    python main.py              (usa config.json por defecto)
    python main.py --stats      (muestra estadísticas de la base)
    python main.py --export     (solo exporta a Excel sin buscar)
"""

import json
import os
import sys
import time
import argparse
import re
import requests

import phonenumbers
import db_manager
import google_places
import extractor
import search_providers


CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def load_config() -> dict:
    """Carga el archivo de configuración."""
    if not os.path.exists(CONFIG_PATH):
        print("[ERR] No se encontro config.json. Crea uno basandote en la plantilla.")
        sys.exit(1)

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        raw_text = f.read()

    # Reemplazar barras invertidas simples (que no sean escapes válidos de JSON)
    # por barras dobles para soportar copiar/pegar rutas directas de Windows Explorer
    sanitized_text = re.sub(r'(?<!\\)\\(?!\\|")', r'\\\\', raw_text)

    try:
        return json.loads(sanitized_text)
    except json.JSONDecodeError as e:
        print(f"[ERR] Error de formato en config.json: {e}")
        print("      Verifica si copiaste alguna ruta de forma incorrecta.")
        sys.exit(1)


def print_banner():
    """Imprime el banner de la herramienta."""
    # Fix Windows console encoding
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print()
    print("=" * 60)
    print("  noddo Prospector - Busqueda de prospectos")
    print("=" * 60)
    print()


def print_stats():
    """Muestra las estadísticas actuales de la base de datos."""
    db_manager.init_db()
    stats = db_manager.get_stats()
    print("[STATS] Estadisticas de la base de prospectos:")
    print(f"   Total de prospectos:   {stats['total']}")
    print(f"   Con telefono:          {stats['con_telefono']}")
    print(f"   Con sitio web:         {stats['con_sitio_web']}")
    print(f"   Con Instagram:         {stats['con_instagram']}")
    print(f"   Con WhatsApp:          {stats['con_whatsapp']}")
    print(f"   Con email:             {stats['con_email']}")
    print()


def resolve_output_path(config: dict, cli_dir: str = None, cli_name: str = None) -> str:
    """
    Resuelve la ruta completa de exportación a Excel combinando config.json y CLI args.
    Soporta {timestamp} en el nombre del archivo.
    """
    export_dir = cli_dir or config.get("export_directory", "")
    if not export_dir:
        export_dir = os.path.dirname(os.path.abspath(__file__))
    else:
        export_dir = os.path.abspath(export_dir)
        
    export_filename = cli_name or config.get("export_filename", "prospects.xlsx")
    if not export_filename:
        export_filename = "prospects.xlsx"
        
    if "{timestamp}" in export_filename:
        timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        export_filename = export_filename.replace("{timestamp}", timestamp_str)
        
    return os.path.join(export_dir, export_filename)


def resolve_db_path(config: dict, cli_db_dir: str = None, cli_db_name: str = None) -> str:
    """
    Resuelve la ruta absoluta completa para la base de datos SQLite.
    """
    db_dir = cli_db_dir or config.get("database_directory", "")
    if not db_dir:
        db_dir = os.path.dirname(os.path.abspath(__file__))
    else:
        db_dir = os.path.abspath(db_dir)
        
    db_filename = cli_db_name or config.get("database_filename", "prospects.db")
    if not db_filename:
        db_filename = "prospects.db"
        
    return os.path.join(db_dir, db_filename)


def export_only(cli_dir: str = None, cli_name: str = None, cli_db_name: str = None, cli_db_dir: str = None):
    """Exporta la base de datos a Excel sin realizar búsquedas."""
    lang = "es"
    config = {}
    try:
        config = load_config()
        lang = config.get("export_language", "es")
    except Exception:
        pass
    
    db_path = resolve_db_path(config, cli_db_dir, cli_db_name)
    db_manager.set_db_path(db_path)
    db_manager.init_db()

    output_path = resolve_output_path(config, cli_dir, cli_name)
    path = db_manager.export_to_excel(output_path=output_path, lang=lang)
    if path:
        print(f"[OK] Excel exportado desde base '{os.path.basename(db_path)}': {path}")
    print()


def extract_country_code(address: str, default_country: str = "AR") -> str:
    """
    Extrae un código de país aproximado de la dirección para ayudar a phonenumbers.
    """
    if not address:
        return default_country
    address_lower = address.lower()
    countries = {
        "argentina": "AR",
        "españa": "ES",
        "spain": "ES",
        "méxico": "MX",
        "mexico": "MX",
        "colombia": "CO",
        "chile": "CL",
        "perú": "PE",
        "peru": "PE",
        "uruguay": "UY",
        "paraguay": "PY",
        "bolivia": "BO",
        "ecuador": "EC",
        "venezuela": "VE",
        "estados unidos": "US",
        "united states": "US",
        "usa": "US",
        "brasil": "BR",
        "brazil": "BR",
        "united kingdom": "GB",
        "reino unido": "GB",
        "italia": "IT",
        "italy": "IT",
        "francia": "FR",
        "france": "FR",
        "alemania": "DE",
        "germany": "DE"
    }
    for country, code in countries.items():
        if country in address_lower:
            return code
    return default_country


def normalize_whatsapp_link(phone: str, country_code: str = "AR") -> str:
    """
    Normaliza un número de teléfono usando la librería internacional phonenumbers.
    Si detecta que el número es móvil, genera un enlace de WhatsApp (wa.me).
    Si es un teléfono fijo, devuelve una cadena vacía para evitar enlaces inválidos.
    """
    if not phone:
        return ""
    try:
        parsed_phone = phonenumbers.parse(phone, country_code)
        if phonenumbers.is_valid_number(parsed_phone):
            num_type = phonenumbers.number_type(parsed_phone)
            is_mobile = num_type in (
                phonenumbers.PhoneNumberType.MOBILE,
                phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE
            )
            if is_mobile:
                formatted = phonenumbers.format_number(parsed_phone, phonenumbers.PhoneNumberFormat.E164)
                return f"https://wa.me/{formatted.lstrip('+')}"
    except Exception:
        pass
    return ""


def run_search(config: dict, cli_dir: str = None, cli_name: str = None, cli_db_name: str = None, cli_db_dir: str = None):
    """Ejecuta el flujo completo de búsqueda y enriquecimiento."""
    api_key = config.get("google_places_api_key", "")
    if not api_key:
        print("[ERR] No se configuro 'google_places_api_key' en config.json.")
        print()
        sys.exit(1)

    queries = config.get("queries", [])
    max_results = config.get("max_results_per_search", 60)
    enrich = config.get("enrich_contacts", True)
    do_export = config.get("export_excel", True)
    excel_mode = config.get("excel_mode", "new_only")
    clear_db = config.get("clear_database", False)
    delay = config.get("request_delay_seconds", 1.5)
    export_lang = config.get("export_language", "es")

    # Filtros de calificacion de leads
    min_rating = config.get("min_rating", 0.0)
    min_reviews = config.get("min_reviews", 0)
    max_reviews = config.get("max_reviews", 999999)
    ignored_names = [name.lower() for name in config.get("ignored_names", [])]
    detect_web_opportunities = config.get("detect_web_opportunities", True)
    web_opportunity_rules = config.get("web_opportunity_rules", {})
    scoring = config.get("lead_scoring", {})

    # Instanciar el buscador de Instagram de contingencia
    provider_type = config.get("instagram_search_provider", "scraper")
    serpapi_key = config.get("serpapi_api_key", "")
    if provider_type == "serpapi" and serpapi_key:
        search_provider = search_providers.SerpApiProvider(serpapi_key)
    else:
        search_provider = search_providers.YahooScraperProvider()

    if not queries:
        print("[ERR] No hay busquedas configuradas en config.json.")
        sys.exit(1)

    # Establecer la base de datos a usar
    db_path = resolve_db_path(config, cli_db_dir, cli_db_name)
    db_manager.set_db_path(db_path)
    print(f"[DB] Usando base de datos: {db_path}")
    print()

    # Inicializar la base de datos
    db_manager.init_db()

    # Limpiar base de datos si se solicita
    if clear_db:
        print("[CLEAR] Limpiando base de datos...")
        db_manager.clear_all()
        print("  [OK] Base de datos vaciada.")
        print()

    total_new = 0
    total_skipped = 0
    total_enriched = 0
    new_prospects = []  # Track nuevos prospectos para Excel "new_only"

    for i, query in enumerate(queries, 1):
        print(f"[SEARCH] Busqueda {i}/{len(queries)}: \"{query}\"")
        print()

        # Paso 1: Buscar en Google Places
        print("  [API] Consultando Google Places API...")
        places = google_places.search_places(api_key, query, max_results=60, delay=delay)
        print(f"  [OK] {len(places)} resultados encontrados en total.")
        print()

        # Paso 2: Obtener detalles y guardar
        saved_in_this_run = 0
        for j, place in enumerate(places, 1):
            # Si ya obtuvimos la cantidad de prospectos validos configurados, paramos de procesar
            if saved_in_this_run >= max_results:
                print(f"  [OK] Se alcanzo el objetivo de {max_results} prospectos validos y nuevos para esta busqueda.")
                break

            name = place.get("name", "Sin nombre")
            place_id = place.get("place_id", "")
            rating = place.get("rating") or 0.0
            total_ratings = place.get("total_ratings") or 0

            # Aplicar filtros de calificacion (Rating y Reseñas)
            if rating < min_rating:
                print(f"  [SKIPPED] {name} (Rating {rating} < {min_rating})")
                continue
            if total_ratings < min_reviews:
                print(f"  [SKIPPED] {name} (Resenas {total_ratings} < {min_reviews})")
                continue
            if total_ratings > max_reviews:
                print(f"  [SKIPPED] {name} (Resenas {total_ratings} > {max_reviews})")
                continue

            # Aplicar filtro de nombres excluidos (Grandes Cadenas)
            name_lower = name.lower()
            if any(ignored in name_lower for ignored in ignored_names):
                print(f"  [SKIPPED] {name} (Coincide con lista de ignorados)")
                continue

            # Verificar duplicados en la base de datos
            if db_manager.prospect_exists(place_id):
                total_skipped += 1
                continue

            print(f"  [{j}/{len(places)}] {name} (Rating: {rating} | Resenas: {total_ratings})")

            # Obtener detalles (teléfono, website, maps URL)
            print(f"    -> Obteniendo detalles...")
            details = google_places.get_place_details(api_key, place_id, delay=0.3)

            address = place.get("address") or ""
            country_code = extract_country_code(address)

            raw_phone = details.get("phone")
            website = details.get("website")
            whatsapp_link = normalize_whatsapp_link(raw_phone, country_code)

            # Reconocer si la URL web de Google Maps es directamente una red social
            instagram_from_map = None
            facebook_from_map = None
            
            if website:
                website_lower = website.lower()
                if "instagram.com" in website_lower:
                    instagram_from_map = website
                    website = None  # No es sitio web propio para crawling
                elif "facebook.com" in website_lower or "fb.com" in website_lower:
                    facebook_from_map = website
                    website = None  # No es sitio web propio para crawling

            # Paso 3: Enriquecer con datos de contacto del sitio web
            contacts = {}
            if enrich and website:
                print(f"    -> Extrayendo contactos de {website[:50]}...")
                try:
                    contacts = extractor.extract_contacts(website)
                    found = [k for k, v in contacts.items() if v]
                    if found:
                        print(f"    [OK] Encontrado en web: {', '.join(found)}")
                        total_enriched += 1
                    else:
                        print(f"    [--] No se encontraron redes en la web.")
                except Exception as e:
                    print(f"    [ERR] Error extrayendo de web: {e}")
            elif enrich and not website:
                if instagram_from_map or facebook_from_map:
                    print(f"    [OK] Red social detectada directamente en Google Maps.")
                else:
                    print(f"    [--] Sin sitio web propio, no se puede enriquecer via crawl.")

            # Buscar Instagram alternativo en buscadores si no se encontro
            instagram_link = instagram_from_map or contacts.get("instagram")
            if enrich and not instagram_link:
                print(f"    -> Buscando Instagram alternativo...")
                instagram_link = search_provider.search_instagram(name, query)
                if instagram_link:
                    print(f"    [OK] Encontrado Instagram: {instagram_link}")
                    total_enriched += 1
                else:
                    print(f"    [--] Instagram no encontrado en fallback.")

            # Auditar oportunidad de desarrollo web
            web_opportunity = False
            web_opportunity_reasons = []

            if detect_web_opportunities:
                if not website:
                    web_opportunity = True
                    web_opportunity_reasons.append("Sin sitio web")
                else:
                    if website.startswith("http://"):
                        web_opportunity_reasons.append("No seguro (HTTP)")
                    try:
                        start_time = time.time()
                        # Hacemos una petición rápida para medir latencia y leer HTML
                        resp = requests.get(website, headers=extractor.HEADERS, timeout=5)
                        elapsed = time.time() - start_time
                        
                        max_time = web_opportunity_rules.get("max_response_time_seconds", 4.0)
                        if elapsed > max_time:
                            web_opportunity_reasons.append(f"Carga lenta ({elapsed:.1f}s)")
                        
                        # Comprobar si tiene etiqueta viewport responsive
                        if web_opportunity_rules.get("require_responsive", True):
                            from bs4 import BeautifulSoup
                            soup = BeautifulSoup(resp.text, "lxml")
                            viewport = soup.find("meta", attrs={"name": "viewport"})
                            if not viewport:
                                web_opportunity_reasons.append("No responsivo")
                        
                        # Comprobar si faltan redes y contactos en la web
                        if web_opportunity_rules.get("require_socials_or_contacts", True):
                            if not contacts.get("instagram") and not contacts.get("facebook") and not contacts.get("whatsapp") and not contacts.get("email"):
                                web_opportunity_reasons.append("Falta redes/contactos en web")
                    except Exception:
                        web_opportunity_reasons.append("Error de conexion / Web caida")
                
                if web_opportunity_reasons:
                    web_opportunity = True

            # Generar Tags automaticas de dolor/oportunidad
            tags_list = []
            if instagram_link:
                tags_list.append("Instagram Detectado")
            else:
                tags_list.append("Sin Instagram")

            if whatsapp_link or contacts.get("whatsapp"):
                tags_list.append("WhatsApp Detectado")
            if contacts.get("whatsapp"):
                tags_list.append("WhatsApp Directo")

            if contacts.get("email"):
                tags_list.append("Email Detectado")

            # Aplicar reglas dinámicas de Lead Scoring
            for rule_name, rule_criteria in scoring.items():
                matches = True
                for criterion, val in rule_criteria.items():
                    if criterion == "min_rating" and rating < val:
                        matches = False
                    elif criterion == "max_rating" and rating > val:
                        matches = False
                    elif criterion == "min_reviews" and total_ratings < val:
                        matches = False
                    elif criterion == "max_reviews" and total_ratings > val:
                        matches = False
                if matches:
                    formatted_rule = rule_name.replace("_", " ").title()
                    tags_list.append(formatted_rule)

            if website and not instagram_link and not contacts.get("whatsapp"):
                tags_list.append("Web Poco Optima")
            elif not website and not instagram_from_map and not facebook_from_map:
                tags_list.append("Sin Sitio Web")

            if raw_phone and whatsapp_link:
                tags_list.append("Celular Detectado")

            if web_opportunity:
                tags_list.append("Oportunidad Web")

            tags_str = ", ".join(tags_list)

            # Construir el registro del prospecto completo
            prospect = {
                "place_id": place_id,
                "name": name,
                "city": address.split(",")[-2].strip() if len(address.split(",")) > 1 else "",
                "business_type": "", # Obtenido dinámicamente en queries libres
                "address": address,
                "phone": raw_phone,
                "website": website or instagram_from_map or facebook_from_map,
                "google_maps_url": details.get("google_maps_url"),
                "instagram": instagram_link,
                "facebook": facebook_from_map or contacts.get("facebook"),
                "whatsapp": whatsapp_link or contacts.get("whatsapp"),
                "email": contacts.get("email"),
                "rating": rating,
                "total_ratings": total_ratings,
                "tags": tags_str,
                "search_query": query,
                "web_opportunity": 1 if web_opportunity else 0,
                "web_opportunity_reasons": ", ".join(web_opportunity_reasons) if web_opportunity_reasons else ""
            }

            # Guardar en la base de datos
            inserted = db_manager.insert_prospect(prospect)
            if inserted:
                total_new += 1
                saved_in_this_run += 1
                new_prospects.append(prospect)

            # Delay entre locales para no saturar
            time.sleep(delay)

        print()

    # Resumen final
    print("=" * 60)
    print("  RESUMEN")
    print("=" * 60)
    print(f"  Nuevos prospectos guardados: {total_new}")
    print(f"  Duplicados omitidos:         {total_skipped}")
    print(f"  Enriquecidos con contactos:  {total_enriched}")
    print()

    # Estadísticas de la base completa
    print_stats()

    # Exportar a Excel
    if do_export:
        print("[EXPORT] Exportando a Excel...")
        output_path = resolve_output_path(config, cli_dir, cli_name)
        if excel_mode == "new_only":
            path = db_manager.export_to_excel(output_path=output_path, prospects_list=new_prospects, lang=export_lang)
            if path:
                print(f"  [OK] Archivo generado (solo nuevos): {path}")
            elif total_new == 0:
                print("  [--] No hay prospectos nuevos para exportar.")
        else:
            path = db_manager.export_to_excel(output_path=output_path, lang=export_lang)
            if path:
                print(f"  [OK] Archivo generado (base completa): {path}")
    print()
    print("[DONE] Proceso finalizado.")
    print()


def main():
    """Punto de entrada principal."""
    parser = argparse.ArgumentParser(description="noddo Prospector - Busqueda de prospectos")
    parser.add_argument("--stats", action="store_true", help="Mostrar estadisticas de la base")
    parser.add_argument("--export", action="store_true", help="Solo exportar a Excel")
    parser.add_argument("--output-dir", "-o", type=str, default=None, help="Carpeta de salida para el Excel")
    parser.add_argument("--output-name", "-n", type=str, default=None, help="Nombre del archivo Excel de salida")
    parser.add_argument("--db", "-d", type=str, default=None, help="Nombre del archivo de la base de datos SQLite")
    parser.add_argument("--db-dir", "-r", type=str, default=None, help="Carpeta de almacenamiento para la base de datos")
    args = parser.parse_args()

    print_banner()

    if args.stats:
        config = {}
        try:
            config = load_config()
        except Exception:
            pass
        db_path = resolve_db_path(config, cli_db_dir=args.db_dir, cli_db_name=args.db)
        db_manager.set_db_path(db_path)
        print_stats()
    elif args.export:
        export_only(cli_dir=args.output_dir, cli_name=args.output_name, cli_db_name=args.db, cli_db_dir=args.db_dir)
    else:
        config = load_config()
        run_search(config, cli_dir=args.output_dir, cli_name=args.output_name, cli_db_name=args.db, cli_db_dir=args.db_dir)


if __name__ == "__main__":
    main()
