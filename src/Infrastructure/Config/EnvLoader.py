"""
Cargador centralizado de variables de entorno.

Este módulo maneja la selección y carga del archivo .env apropiado
según el ambiente de ejecución (development/production).

Variables:
    APP_ENVIRONMENT: Ambiente actual ('development' o 'production')
    ENV_FILE: Ruta al archivo .env seleccionado
    logger: Logger para mensajes de configuración
"""

import os
import logging

# ==============================================================================
# SELECCIÓN DE ARCHIVO .env SEGÚN AMBIENTE
# ==============================================================================
# El archivo .env se selecciona dinámicamente según la variable APP_ENV:
# - APP_ENV=development -> Usa .env.development (DEFAULT)
# - APP_ENV=production  -> Usa .env.production
# 
# DESARROLLO (local):
#   Windows PowerShell: $env:APP_ENV='development'; python -m uvicorn src.WebApi.Main:app --reload
#   Linux/Mac: APP_ENV=development python -m uvicorn src.WebApi.Main:app --reload
#   Sin definir: usa .env.development por defecto
#
# PRODUCCIÓN (contenedor Docker):
#   1. Build imagen: docker build -t img_ws_validadordocumentosia:1.0.0 .
#   2. Deploy con .env específico:
#      docker run -d -p 8000:8000 \
#        -e APP_ENV=production \
#        -v /path/to/.env.production:/app/.env.production \
#        img_ws_validadordocumentosia:1.0.0
# ==============================================================================

# Obtener ambiente desde variable de entorno o usar 'development' por defecto
APP_ENVIRONMENT = os.getenv('APP_ENV', 'development')
ENV_FILE = f'.env.{APP_ENVIRONMENT}'

# Validar que el archivo .env existe
if not os.path.exists(ENV_FILE):
    print(f"\n  WARNING: Archivo '{ENV_FILE}' no encontrado.")
    print(" Archivos .env disponibles:")
    for f in os.listdir('.'):
        if f.startswith('.env.'):
            print(f"   {f}")
    
    # Fallback a .env.development si existe
    if os.path.exists('.env.development'):
        ENV_FILE = '.env.development'
        APP_ENVIRONMENT = 'development'
        print(f"\n Usando fallback: {ENV_FILE}")
    else:
        print("\n ERROR CRÍTICO: No se encontró ningún archivo .env válido")
        ENV_FILE = None
        raise FileNotFoundError("No se encontró archivo .env.development ni .env.production")

if ENV_FILE:
    print(f"\n Ambiente: {APP_ENVIRONMENT.upper()}")
    print(f" Config: {ENV_FILE}")
    print("="*60 + "\n")
    
    # Cargar variables de entorno desde el archivo para que otros módulos las usen
    # Esto permite que todas las configuraciones BaseSettings usen os.environ
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE, override=False)  # No sobrescribir variables ya definidas

# ==============================================================================
# CONFIGURACIÓN SEGURA DE LOGGING
# ==============================================================================
# SEGURIDAD: Logging configurado para prevenir Log Injection (OWASP A09:2021)
# - Formato estructurado sin interpolación directa de datos de usuario
# - Solo campos controlados: timestamp, nombre, nivel, mensaje
# - Los mensajes de usuario DEBEN ser sanitizados antes de loguearse
# - CVE-2018-0285, CVE-2000-1127, CVE-2017-15113, CVE-2015-5742
# Referencias: https://owasp.org/www-community/attacks/Log_Injection
# ==============================================================================
# Obtener LOG_LEVEL desde variable de entorno (default=INFO)
_log_level_env = os.getenv("LOG_LEVEL", "INFO").upper()
_log_level = getattr(logging, _log_level_env, logging.INFO)

logging.basicConfig(
    level=_log_level,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)
