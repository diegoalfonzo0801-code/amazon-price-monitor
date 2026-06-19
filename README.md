# Amazon Price Monitor 📉🤖

Este proyecto es un **sistema automatizado e inteligente de monitoreo de precios de Amazon** que cuenta con alertas en tiempo real a canales de Telegram y un panel gráfico interactivo de escritorio para el seguimiento del historial de precios.

El bot está diseñado para evitar la detección automatizada de Amazon mediante técnicas avanzadas de evasión, y corre en segundo plano de manera asíncrona respecto a la interfaz gráfica.

---

## 🏗️ Arquitectura y Componentes

El proyecto se divide limpiamente en dos componentes principales:

### 1. El Motor de Monitoreo (`monitor.py`)
*   **Web Scraping Avanzado:** Utiliza **Playwright** (Chromium) para navegar de forma automatizada por la página de Amazon.
*   **Evasión de Anti-Bots:**
    *   Uso de contextos persistentes de navegador (`playwright_profile`) para conservar cookies y estados de sesión reales.
    *   Rotación aleatoria de cabeceras **User-Agent** en cada petición.
    *   Simulación de comportamiento humano ajustando la geolocalización (forzado de código postal a Miami) y configurando intervalos aleatorios de revisión (de 4 a 7 horas con ±15 minutos de variación).
*   **Integración de API de Telegram:**
    *   **Canal de Alertas:** Envía mensajes explosivos con enlaces directos si el precio del producto cae por debajo de tu precio objetivo.
    *   **Canal de Reportes:** Envía reportes silenciosos en cada revisión de rutina para garantizar que el sistema sigue operativo.
    *   **Alertas de Fallos:** Si el monitor falla 3 veces consecutivas, envía una alerta de error para alertar al administrador de un posible bloqueo o cambio de interfaz en Amazon.

### 2. Panel Gráfico de Escritorio (`app.py`)
*   **GUI Moderna:** Desarrollada con **CustomTkinter** bajo un elegante diseño de modo oscuro.
*   **Visualización de Datos:** Integra **Matplotlib** directamente en el canvas de Tkinter para dibujar gráficos interactivos de evolución de precios de múltiples modelos (Azul vs. Negro) y líneas de tendencia objetivo.
*   **Asincronía (Multithreading):** El bucle del monitor de precios se ejecuta en un hilo de fondo (`threading.Thread`) para evitar que la interfaz gráfica principal se congele durante la navegación del scraper.
*   **Countdown en Tiempo Real:** Reloj dinámico de cuenta regresiva que muestra exactamente cuánto tiempo falta para el próximo chequeo del bot.
*   **Historial y Logs:** Tablas interactivas con `ttk.Treeview` que muestran los registros anteriores y un lector en vivo de logs del sistema extraídos de `monitor.log`.

---

## 🛠️ Instalación y Requisitos

### 1. Clonar el repositorio
```bash
git clone https://github.com/tu-usuario/Portafolio_GitHub.git
cd Portafolio_GitHub/BOT
```

### 2. Instalar dependencias de Python
Instala las librerías necesarias mediante `pip`:
```bash
pip install -r requirements.txt
```

### 3. Descargar el motor de Playwright
Este paso es **indispensable** para que Playwright disponga del navegador Chromium:
```bash
playwright install chromium
```

### 4. Configurar Variables de Entorno
Copia el archivo `.env.example` a un nuevo archivo `.env`:
```bash
copy .env.example .env
```
Abre el archivo `.env` recién creado y configura tus tokens de Telegram, ID de chats y las URLs de Amazon de los productos que deseas monitorear.

---

## 🚀 Instrucciones de Uso

*   **Ejecutar solo el Monitor (segundo plano/CLI):**
    ```bash
    python monitor.py
    ```
*   **Ejecutar el Panel Gráfico Completo (Recomendado/GUI):**
    ```bash
    python app.py
    ```
    *Esto iniciará la interfaz visual y, de forma automática, arrancará el monitor asíncrono en segundo plano.*
