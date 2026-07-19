"""
db_manager.py – Gestión de la base de datos SQLite de prospectos.

Maneja la creación de tablas, inserción de prospectos (evitando duplicados),
consultas y exportación a Excel.
"""

import sqlite3
import os
from datetime import datetime

import pandas as pd


DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, "prospects.db")


def set_db_path(db_filename_or_path: str):
    """Establece dinámicamente la ruta del archivo de base de datos SQLite."""
    global DB_PATH
    if not db_filename_or_path:
        db_filename_or_path = "prospects.db"
    if os.path.isabs(db_filename_or_path):
        DB_PATH = db_filename_or_path
    else:
        DB_PATH = os.path.join(DB_DIR, db_filename_or_path)
        
    # Crear el directorio de la base de datos si no existe
    db_dir = os.path.dirname(DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)


def get_connection():
    """Crea y devuelve una conexión a la base de datos SQLite."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Crea la tabla de prospectos si no existe."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS prospects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            place_id TEXT UNIQUE,
            name TEXT NOT NULL,
            city TEXT,
            business_type TEXT,
            address TEXT,
            phone TEXT,
            website TEXT,
            google_maps_url TEXT,
            instagram TEXT,
            facebook TEXT,
            whatsapp TEXT,
            email TEXT,
            rating REAL,
            total_ratings INTEGER,
            status TEXT DEFAULT 'Nuevo',
            notes TEXT,
            tags TEXT,
            search_query TEXT,
            web_opportunity INTEGER DEFAULT 0,
            web_opportunity_reasons TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)
    # Check if we need to add columns to an existing table
    cursor.execute("PRAGMA table_info(prospects)")
    columns = [row['name'] for row in cursor.fetchall()]
    if columns:
        if 'web_opportunity' not in columns:
            cursor.execute("ALTER TABLE prospects ADD COLUMN web_opportunity INTEGER DEFAULT 0")
        if 'web_opportunity_reasons' not in columns:
            cursor.execute("ALTER TABLE prospects ADD COLUMN web_opportunity_reasons TEXT")
    conn.commit()
    conn.close()


def prospect_exists(place_id: str) -> bool:
    """Verifica si un prospecto ya existe en la base de datos por su place_id."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM prospects WHERE place_id = ?", (place_id,))
    exists = cursor.fetchone() is not None
    conn.close()
    return exists


def insert_prospect(data: dict) -> bool:
    """
    Inserta un nuevo prospecto. Retorna True si se insertó, False si ya existía.
    
    data debe contener al menos: place_id, name.
    Campos opcionales: city, business_type, address, phone, website,
    google_maps_url, instagram, facebook, whatsapp, email, rating,
    total_ratings, search_query, notes, tags, web_opportunity, web_opportunity_reasons.
    """
    if prospect_exists(data.get("place_id", "")):
        return False

    now = datetime.now().isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO prospects (
            place_id, name, city, business_type, address, phone, website,
            google_maps_url, instagram, facebook, whatsapp, email, rating,
            total_ratings, status, notes, tags, search_query, created_at, updated_at,
            web_opportunity, web_opportunity_reasons
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("place_id"),
        data.get("name"),
        data.get("city"),
        data.get("business_type"),
        data.get("address"),
        data.get("phone"),
        data.get("website"),
        data.get("google_maps_url"),
        data.get("instagram"),
        data.get("facebook"),
        data.get("whatsapp"),
        data.get("email"),
        data.get("rating"),
        data.get("total_ratings"),
        "Nuevo",
        data.get("notes"),
        data.get("tags"),
        data.get("search_query"),
        now,
        now,
        1 if data.get("web_opportunity") else 0,
        data.get("web_opportunity_reasons"),
    ))
    conn.commit()
    conn.close()
    return True


def update_prospect_contacts(place_id: str, contacts: dict):
    """
    Actualiza los campos de contacto (instagram, facebook, whatsapp, email)
    de un prospecto existente.
    """
    now = datetime.now().isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE prospects
        SET instagram = COALESCE(?, instagram),
            facebook = COALESCE(?, facebook),
            whatsapp = COALESCE(?, whatsapp),
            email = COALESCE(?, email),
            updated_at = ?
        WHERE place_id = ?
    """, (
        contacts.get("instagram"),
        contacts.get("facebook"),
        contacts.get("whatsapp"),
        contacts.get("email"),
        now,
        place_id,
    ))
    conn.commit()
    conn.close()


def get_all_prospects() -> list:
    """Devuelve todos los prospectos como lista de diccionarios."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM prospects ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_stats() -> dict:
    """Devuelve estadísticas generales de la base de datos."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM prospects")
    total = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM prospects WHERE instagram IS NOT NULL AND instagram != ''")
    with_ig = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM prospects WHERE whatsapp IS NOT NULL AND whatsapp != ''")
    with_wa = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM prospects WHERE phone IS NOT NULL AND phone != ''")
    with_phone = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM prospects WHERE website IS NOT NULL AND website != ''")
    with_web = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM prospects WHERE email IS NOT NULL AND email != ''")
    with_email = cursor.fetchone()[0]

    conn.close()
    return {
        "total": total,
        "con_instagram": with_ig,
        "con_whatsapp": with_wa,
        "con_telefono": with_phone,
        "con_sitio_web": with_web,
        "con_email": with_email,
    }


def export_to_excel(output_path: str = None, prospects_list: list = None, lang: str = "es"):
    """
    Exporta prospectos a un archivo Excel.
    
    Si prospects_list se proporciona, exporta solo esos prospectos (modo "new_only").
    Si no, exporta toda la base de datos (modo "all").
    """
    if output_path is None:
        output_path = os.path.join(DB_DIR, "prospects.xlsx")

    if prospects_list is not None:
        prospects = prospects_list
    else:
        prospects = get_all_prospects()

    if not prospects:
        return None

    df = pd.DataFrame(prospects)

    # Definir traducciones según idioma
    column_names_es = {
        "id": "ID",
        "place_id": "Google Place ID",
        "name": "Nombre",
        "city": "Ciudad",
        "business_type": "Tipo",
        "address": "Direccion",
        "phone": "Telefono",
        "website": "Sitio Web",
        "google_maps_url": "Google Maps",
        "instagram": "Instagram",
        "facebook": "Facebook",
        "whatsapp": "WhatsApp",
        "email": "Email",
        "rating": "Rating",
        "total_ratings": "Cantidad Resenas",
        "status": "Estado",
        "notes": "Notas",
        "tags": "Tags",
        "search_query": "Busqueda",
        "web_opportunity": "Oportunidad Web",
        "web_opportunity_reasons": "Motivos Oportunidad Web",
        "created_at": "Fecha Creacion",
        "updated_at": "Fecha Actualizacion",
    }

    column_names_en = {
        "id": "ID",
        "place_id": "Google Place ID",
        "name": "Name",
        "city": "City",
        "business_type": "Type",
        "address": "Address",
        "phone": "Phone",
        "website": "Website",
        "google_maps_url": "Google Maps Link",
        "instagram": "Instagram",
        "facebook": "Facebook",
        "whatsapp": "WhatsApp",
        "email": "Email",
        "rating": "Rating",
        "total_ratings": "Reviews Count",
        "status": "Status",
        "notes": "Notes",
        "tags": "Tags",
        "search_query": "Search Query",
        "web_opportunity": "Web Opportunity",
        "web_opportunity_reasons": "Web Opportunity Reasons",
        "created_at": "Created At",
        "updated_at": "Updated At",
    }

    column_names = column_names_en if lang.lower() == "en" else column_names_es
    
    # Filtrar columnas que existan en el DataFrame para renombrar
    rename_dict = {k: v for k, v in column_names.items() if k in df.columns}
    df.rename(columns=rename_dict, inplace=True)

    try:
        # Asegurar que el directorio de destino exista
        export_dir = os.path.dirname(output_path)
        if export_dir and not os.path.exists(export_dir):
            os.makedirs(export_dir, exist_ok=True)
            
        df.to_excel(output_path, index=False, sheet_name="Prospectos")
        return output_path
    except PermissionError:
        filename = os.path.basename(output_path)
        print()
        print(f"[ERR] No se pudo guardar el archivo Excel porque '{filename}' esta abierto.")
        print("      Por favor, cerra el archivo en Excel y volve a ejecutar el script o ejecuta: python main.py --export")
        print()
        return None


def clear_all():
    """Elimina todos los prospectos de la base de datos."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM prospects")
    conn.commit()
    conn.close()


def update_prospect_details(prospect_id: int, status: str, tags: str, notes: str):
    """Actualiza estado, etiquetas y notas de un prospecto por su ID."""
    now = datetime.now().isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE prospects
        SET status = ?,
            tags = ?,
            notes = ?,
            updated_at = ?
        WHERE id = ?
    """, (status, tags, notes, now, prospect_id))
    conn.commit()
    conn.close()

