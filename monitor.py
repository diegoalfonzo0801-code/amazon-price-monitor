"""
monitor.py — Motor principal del monitor de precios de Amazon.

Verifica el precio de un producto en condición "Bueno", guarda el historial
en price_history.json, y envía una alerta por Telegram solo cuando el precio
cae por debajo del objetivo. Los intervalos entre revisiones son aleatorios
(4-7 horas) para evitar detección como bot.
"""

import sys
import json
import os
import random
import time
import logging
import re

# Configure logging
logging.basicConfig(
    filename='monitor.log',
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

# Fix Windows console encoding for emoji/unicode output
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from datetime import datetime, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

# --- Cargar variables de entorno ---
load_dotenv()

TELEGRAM_TOKEN_ALERTA = os.getenv("TELEGRAM_TOKEN_ALERTA")
TELEGRAM_CHAT_ID_ALERTA = os.getenv("TELEGRAM_CHAT_ID_ALERTA")
TELEGRAM_TOKEN_REPORTE = os.getenv("TELEGRAM_TOKEN_REPORTE")
TELEGRAM_CHAT_ID_REPORTE = os.getenv("TELEGRAM_CHAT_ID_REPORTE")

AMAZON_URLS = {
    "Azul": os.getenv("AMAZON_URL_AZUL", "https://www.amazon.com/dp/B0CMYXFK3R"),
    "Negro": os.getenv("AMAZON_URL_NEGRO", "https://www.amazon.com/dp/B0CMYXFK3R") # Usa el mismo de fallback si falta
}

PRECIO_OBJETIVO = float(os.getenv("PRECIO_OBJETIVO", "500.00"))

HISTORY_FILE = Path(__file__).parent / "price_history.json"

# --- Pool de User-Agents para rotación ---
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
]

# Variable global para el estado compartido con el dashboard
estado_monitor = {
    "ultima_revision": None,
    "proxima_revision": None,
    "ultimo_precio": {"Azul": None, "Negro": None},
    "activo": True,
    "errores_consecutivos": 0,
}


def cargar_historial():
    """Carga el historial de precios desde el archivo JSON."""
    if HISTORY_FILE.exists():
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return []
    return []


def guardar_historial(historial):
    """Guarda el historial de precios en el archivo JSON."""
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(historial, f, ensure_ascii=False, indent=2)


def enviar_alerta_telegram(mensaje, token, chat_id):
    """Envía un mensaje a un bot específico de Telegram."""
    if not token or not chat_id or "pega_aqui" in token:
        print("  ⚠️ Bot no configurado. Mensaje ignorado.")
        return
        
    url_api = f"https://api.telegram.org/bot{token}/sendMessage"
    datos = {
        "chat_id": chat_id,
        "text": mensaje,
        "parse_mode": "Markdown",
    }
    try:
        respuesta = requests.post(url_api, data=datos, timeout=15)
        if respuesta.status_code == 200:
            print("  ✅ Notificación enviada a Telegram.")
        else:
            print(f"  ❌ Error Telegram: {respuesta.text}")
    except requests.RequestException as e:
        print(f"  ❌ Error de conexión con Telegram: {e}")


def verificar_precio():
    """
    Abre Amazon con Playwright, selecciona condición 'Bueno',
    extrae el precio, lo guarda en el historial y evalúa si
    debe enviar alerta por Telegram.

    Returns:
        float | None: El precio encontrado, o None si hubo error.
    """
    ua = random.choice(USER_AGENTS)
    msg = f"Verificando precio... (UA: {ua[-40:]})"
    print(f"\n{'='*60}\n  [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n{'='*60}")
    logging.info(msg)

    precio_final = None

    with sync_playwright() as p:
        user_data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "playwright_profile")
        try:
            context = p.chromium.launch_persistent_context(
                user_data_dir=user_data_dir,
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
                user_agent=ua,
                locale="es-ES",
                viewport={"width": 1920, "height": 1080},
            )
        except Exception:
            context = p.chromium.launch_persistent_context(
                user_data_dir=user_data_dir,
                headless=True,
                user_agent=ua,
                locale="es-ES",
                viewport={"width": 1920, "height": 1080},
            )
            
        page = context.pages[0] if context.pages else context.new_page()

        try:
            precios_actuales = {"Azul": None, "Negro": None}
            zip_ajustado = False

            for color, url_actual in AMAZON_URLS.items():
                logging.info(f"Navegando a ({color}): {url_actual}")
                page.goto(url_actual, wait_until="domcontentloaded", timeout=30000)

                # --- Forzar código postal a Miami (33132) solo la primera vez ---
                if not zip_ajustado:
                    try:
                        logging.info("Ajustando ubicación a Miami...")
                        try:
                            dismiss = page.locator("input[data-action-type='DISMISS']").first
                            if dismiss.is_visible(timeout=3000):
                                dismiss.click()
                                page.wait_for_timeout(1000)
                        except: pass

                        page.click("#nav-global-location-popover-link", timeout=5000)
                        
                        page.wait_for_selector("#GLUXZipUpdateInput", timeout=5000)
                        page.fill("#GLUXZipUpdateInput", "33132")
                        page.wait_for_timeout(500)
                        page.click("#GLUXZipUpdate-announce")
                        page.wait_for_timeout(3000) # Esperar a que el AJAX termine
                        
                        done_btn = page.locator("[name='glowDoneButton'], #GLUXConfirmClose").first
                        if done_btn.is_visible():
                            done_btn.click()
                            
                        page.wait_for_timeout(2000)
                        page.reload(wait_until="domcontentloaded")
                        logging.info("Ubicación ajustada.")
                        zip_ajustado = True
                    except Exception as loc_e:
                        logging.warning(f"No se pudo cambiar ubicación: {loc_e}")
                # ---------------------------------------------

                # Extraer precio 
                page.wait_for_timeout(2000)
                body_text = page.locator("body").inner_text()
                
                match = re.search(r'(?:Reacondicionado\s*-\s*Bueno|Renewed\s*-\s*Good).{0,150}?(?:US)?\$\s*([0-9,]+(?:\.[0-9]{2})?)', body_text, re.IGNORECASE | re.DOTALL)
                
                if match:
                    precio_limpio = match.group(1).replace(",", "")
                    precio_final_url = float(precio_limpio)
                    precios_actuales[color] = precio_final_url
                    logging.info(f"Precio 'Bueno' encontrado en {color}: ${precio_final_url}")
                else:
                    logging.warning(f"No se encontró el precio Bueno en {color}")
            
            if precios_actuales["Azul"] is None and precios_actuales["Negro"] is None:
                page.screenshot(path="error_screenshot.png")
                raise Exception("No se encontró la opción 'Reacondicionado - Bueno' en ninguno de los colores.")

            print(f"  💰 Precios 'Bueno' -> Azul: ${precios_actuales['Azul']} | Negro: ${precios_actuales['Negro']}")

            # Guardar en historial
            historial = cargar_historial()
            registro = {
                "timestamp": datetime.now().isoformat(),
                "precio": precios_actuales,
                "condicion": "Bueno",
                "objetivo": PRECIO_OBJETIVO,
            }
            historial.append(registro)
            guardar_historial(historial)

            # Actualizar estado global
            estado_monitor["ultimo_precio"] = precios_actuales
            estado_monitor["ultima_revision"] = datetime.now().isoformat()
            estado_monitor["errores_consecutivos"] = 0

            # Enviar Reporte de Rutina (al bot de reportes)
            precio_azul_str = f"${precios_actuales['Azul']}" if precios_actuales["Azul"] is not None else "Error"
            precio_negro_str = f"${precios_actuales['Negro']}" if precios_actuales["Negro"] is not None else "Error"
            
            mensaje_reporte = (
                f"📊 *Reporte de Monitoreo*\n\n"
                f"🔵 iPhone Azul: {precio_azul_str}\n"
                f"⚫ iPhone Negro: {precio_negro_str}\n\n"
                f"🕒 Siguiente chequeo programado."
            )
            enviar_alerta_telegram(mensaje_reporte, TELEGRAM_TOKEN_REPORTE, TELEGRAM_CHAT_ID_REPORTE)

            # Evaluar si enviar Alerta Explosiva (al bot de alertas)
            for color, precio in precios_actuales.items():
                if precio is not None and precio <= PRECIO_OBJETIVO:
                    mensaje_alerta = (
                        f"🚨 *¡OFERTA DETECTADA EN AMAZON!* 🚨\n\n"
                        f"📦 *Producto:* iPhone 15 Pro (Renovado)\n"
                        f"🎨 *Color:* {color}\n"
                        f"🔧 *Condición:* Bueno\n"
                        f"💰 *Precio Actual:* ${precio}\n"
                        f"🎯 *Precio Objetivo:* ${PRECIO_OBJETIVO}\n\n"
                        f"🔗 [Ver producto en Amazon]({AMAZON_URLS[color]})"
                    )
                    enviar_alerta_telegram(mensaje_alerta, TELEGRAM_TOKEN_ALERTA, TELEGRAM_CHAT_ID_ALERTA)
            
            # Print if no alert
            if (precios_actuales["Azul"] is None or precios_actuales["Azul"] > PRECIO_OBJETIVO) and \
               (precios_actuales["Negro"] is None or precios_actuales["Negro"] > PRECIO_OBJETIVO):
                print(f"  📊 Precios por encima del objetivo ${PRECIO_OBJETIVO}. Sin alerta explosiva.")

        except Exception as e:
            estado_monitor["errores_consecutivos"] += 1
            error_msg = f"Error durante la verificación: {str(e)}"
            print(f"  ❌ {error_msg}")
            logging.error(error_msg)
            
            # Take screenshot for debugging
            try:
                page.screenshot(path="error_screenshot.png")
                logging.info("Captura de pantalla guardada en error_screenshot.png")
            except Exception as ss_e:
                logging.error(f"No se pudo tomar captura: {ss_e}")

            # Guardar error en historial
            historial = cargar_historial()
            historial.append({
                "timestamp": datetime.now().isoformat(),
                "precio": None,
                "condicion": "Bueno",
                "objetivo": PRECIO_OBJETIVO,
                "error": str(e),
            })
            guardar_historial(historial)

            # Si hay 3 errores consecutivos, notificar
            if estado_monitor["errores_consecutivos"] >= 3:
                mensaje_error = (
                    "⚠️ *ALERTA DE ERROR DEL MONITOR*\n\n"
                    f"El monitor ha fallado {estado_monitor['errores_consecutivos']} "
                    "veces consecutivas. Puede que Amazon haya cambiado la página "
                    "o estés siendo bloqueado.\n\n"
                    f"Último error: `{str(e)[:200]}`"
                )
                enviar_alerta_telegram(mensaje_error, TELEGRAM_TOKEN_ALERTA, TELEGRAM_CHAT_ID_ALERTA)
        finally:
            if 'context' in locals():
                context.close()

    return precios_actuales


def calcular_siguiente_intervalo():
    """
    Calcula un intervalo aleatorio entre 4 y 7 horas (en segundos).
    Añade variación adicional de ±15 minutos para mayor naturalidad.
    """
    horas_base = random.uniform(4.0, 7.0)
    variacion_minutos = random.uniform(-15, 15)
    total_segundos = (horas_base * 3600) + (variacion_minutos * 60)
    return max(total_segundos, 3600)  # Mínimo 1 hora por seguridad


def iniciar_monitor():
    """
    Bucle principal del monitor. Ejecuta la verificación inmediatamente
    y luego repite en intervalos aleatorios.
    """
    print("\n🟢 Monitor de precios iniciado.")
    print(f"   URLs monitoreadas: {len(AMAZON_URLS)}")
    print(f"   Precio objetivo: ${PRECIO_OBJETIVO}")
    print(f"   Intervalo: 4-7 horas (aleatorio)\n")

    while estado_monitor["activo"]:
        verificar_precio()

        intervalo = calcular_siguiente_intervalo()
        horas = intervalo / 3600
        proxima = datetime.now() + timedelta(seconds=intervalo)
        estado_monitor["proxima_revision"] = proxima.isoformat()

        print(f"\n  ⏰ Próxima revisión: {proxima.strftime('%H:%M:%S')} "
              f"(en {horas:.1f} horas)")

        # Dormir en intervalos cortos para poder reaccionar a shutdown
        tiempo_dormido = 0
        while tiempo_dormido < intervalo and estado_monitor["activo"]:
            time.sleep(min(30, intervalo - tiempo_dormido))
            tiempo_dormido += 30

    print("\n🔴 Monitor detenido.")
    logging.info("Monitor detenido.")

if __name__ == "__main__":
    try:
        iniciar_monitor()
    except KeyboardInterrupt:
        estado_monitor["activo"] = False
        print("\nMonitor detenido por el usuario.")
