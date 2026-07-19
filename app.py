import os
import sys
import time
import subprocess
import threading
from flask import Flask, jsonify, request, render_template, Response

import db_manager
import main

app = Flask(__name__)

# Control variables for search process
search_process = None
process_thread = None
log_lines = []
log_lock = threading.Lock()


def read_process_output(proc):
    """Reads output line-by-line from the subprocess and adds it to the global buffer."""
    global search_process, log_lines
    for line in iter(proc.stdout.readline, ''):
        cleaned_line = line.strip('\r\n')
        with log_lock:
            log_lines.append(cleaned_line)
    proc.stdout.close()
    return_code = proc.wait()
    with log_lock:
        if return_code == 0:
            log_lines.append("[DONE]")
        else:
            log_lines.append(f"[ERR_SYS] El proceso finalizo con codigo de error {return_code}")
        search_process = None


@app.route('/')
def index():
    """Serves the dashboard home page populated with current config."""
    try:
        config = main.load_config()
    except Exception:
        config = {}
    return render_template('index.html', config=config)


@app.route('/api/config', methods=['GET'])
def get_config():
    """Returns the current config.json settings."""
    try:
        config = main.load_config()
        return jsonify(config)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/config', methods=['POST'])
def save_config():
    """Saves the config.json settings."""
    try:
        new_config = request.json
        if not new_config:
            return jsonify({"error": "No se recibieron datos"}), 400

        # Validate that required keys are present
        required_keys = [
            "google_places_api_key",
            "queries",
            "max_results_per_search",
            "enrich_contacts",
            "instagram_search_provider",
            "detect_web_opportunities",
            "database_filename",
            "database_directory"
        ]
        for key in required_keys:
            if key not in new_config:
                return jsonify({"error": f"Falta la clave requerida: {key}"}), 400

        # Save to file
        config_path = main.CONFIG_PATH
        import json
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(new_config, f, indent=4, ensure_ascii=False)

        # Update db path based on new configuration
        db_path = main.resolve_db_path(new_config)
        db_manager.set_db_path(db_path)
        db_manager.init_db()

        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/prospects', methods=['GET'])
def get_prospects():
    """Retrieves all prospects and general stats from the current SQLite database."""
    try:
        config = main.load_config()
        db_path = main.resolve_db_path(config)
        db_manager.set_db_path(db_path)
        db_manager.init_db()

        prospects = db_manager.get_all_prospects()
        stats = db_manager.get_stats()
        
        return jsonify({
            "prospects": prospects,
            "stats": stats
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/prospects/<int:prospect_id>', methods=['POST'])
def update_prospect(prospect_id):
    """Updates status, tags, or notes of a prospect by ID."""
    try:
        config = main.load_config()
        db_path = main.resolve_db_path(config)
        db_manager.set_db_path(db_path)
        db_manager.init_db()

        data = request.json or {}
        status = data.get("status", "Nuevo")
        tags = data.get("tags", "")
        notes = data.get("notes", "")

        db_manager.update_prospect_details(prospect_id, status, tags, notes)
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/run-search', methods=['POST'])
def run_search():
    """Launches main.py in a background process."""
    global search_process, log_lines, process_thread
    if search_process and search_process.poll() is None:
        return jsonify({"error": "La busqueda ya esta en ejecucion"}), 400

    # Reset log buffer
    with log_lock:
        log_lines.clear()
        log_lines.append("[SISTEMA] Iniciando subproceso de búsqueda...")

    # Spawn process using Python executable of the virtual environment if available, or fall back to sys.executable
    python_exe = sys.executable
    # Check if we are running in .venv
    venv_python = os.path.join(os.path.dirname(__file__), ".venv", "Scripts", "python.exe")
    if os.path.exists(venv_python):
        python_exe = venv_python

    try:
        search_process = subprocess.Popen(
            [python_exe, 'main.py'],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )
        
        # Start output reading thread
        process_thread = threading.Thread(target=read_process_output, args=(search_process,))
        process_thread.daemon = True
        process_thread.start()
        
        return jsonify({"status": "started"})
    except Exception as e:
        return jsonify({"error": f"Error al lanzar subproceso: {str(e)}"}), 500


@app.route('/api/stop-search', methods=['POST'])
def stop_search():
    """Stops the running search process."""
    global search_process
    proc = search_process
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            # Wait a moment for graceful termination
            for _ in range(10):
                if proc.poll() is not None:
                    break
                time.sleep(0.1)
            else:
                proc.kill()
            
            with log_lock:
                log_lines.append("[SISTEMA] Busqueda interrumpida por el usuario.")
            search_process = None
            return jsonify({"status": "stopped"})
        except Exception as e:
            return jsonify({"error": f"Error al detener el proceso: {str(e)}"}), 500
    return jsonify({"error": "No hay busqueda activa"}), 400


@app.route('/api/search-status', methods=['GET'])
def get_search_status():
    """Returns the running status of the search script."""
    is_running = search_process is not None and search_process.poll() is None
    return jsonify({"is_running": is_running})


@app.route('/api/search-logs/stream')
def stream_search_logs():
    """Server-Sent Events endpoint to stream stdout from the main.py execution."""
    def event_stream():
        client_idx = 0
        while True:
            new_lines = []
            with log_lock:
                if client_idx < len(log_lines):
                    new_lines = log_lines[client_idx:]
                    client_idx = len(log_lines)
            
            for line in new_lines:
                yield f"data: {line}\n\n"
                if line == "[DONE]" or line.startswith("[ERR_SYS]"):
                    return
            
            # Stop if the process ended and we consumed all logs
            if not search_process and client_idx >= len(log_lines):
                break
                
            time.sleep(0.25)
            
    return Response(event_stream(), mimetype="text/event-stream")


@app.route('/api/export', methods=['POST'])
def run_export():
    """Triggers the Excel export manual process."""
    try:
        config = main.load_config()
        db_path = main.resolve_db_path(config)
        db_manager.set_db_path(db_path)
        db_manager.init_db()

        output_path = main.resolve_output_path(config)
        lang = config.get("export_language", "es")
        
        path = db_manager.export_to_excel(output_path=output_path, lang=lang)
        if path:
            return jsonify({"path": path})
        else:
            return jsonify({"error": "No se pudo exportar (¿base de datos vacía o excel abierto?)"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/clear-db', methods=['POST'])
def run_clear_db():
    """Clears the SQLite database."""
    try:
        config = main.load_config()
        db_path = main.resolve_db_path(config)
        db_manager.set_db_path(db_path)
        db_manager.init_db()

        db_manager.clear_all()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == '__main__':
    # Start on port 5000 by default
    print("*" * 60)
    print("  noddo Prospector - Servidor Web Dashboard")
    print("  Abrir en tu navegador: http://localhost:5000")
    print("*" * 60)
    app.run(host='0.0.0.0', port=5000, debug=True)
