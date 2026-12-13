<p align="center"><img src="app/static/icon.png" width="120" alt="Repro"></p>

<h1 align="center">Repro - CD player companion</h1>

<p align="center">
Lo que suena en tu CD, con carátula, letra sincronizada y lista de pistas.<br>
<i>What's playing on your CD, with artwork, synced lyrics and the track list.</i>
</p>

<p align="center"><a href="#español">Español</a> · <a href="#english">English</a></p>

---

## Español

> [!WARNING]
> **Proyecto personal, probado solo en mi PC.** Repro está hecho para mi montaje concreto (ver
> [Mi montaje](#mi-montaje)). Puede que en otro equipo haga falta ajustar el dispositivo de entrada o el umbral.
>
> **Hecho con *vibe coding*.** El código lo escribió una IA (Claude Code) siguiendo mis indicaciones. Lo he
> probado usándolo, pero no he revisado cada línea. Úsalo bajo tu responsabilidad.

Repro es una app de escritorio para Windows pensada para quien escucha CDs en un reproductor independiente
(lector de CD, Blu-ray o DVD) que no muestra qué canción suena. Repro escucha la salida de audio del
reproductor por la entrada de línea del PC, reconoce la canción y muestra:

- la carátula en alta resolución, con un fondo de colores sacado de ella;
- título, artista, álbum, año y número de pista, con barra de progreso;
- la letra sincronizada línea a línea;
- la lista completa del disco;
- un historial que se guarda entre sesiones. Una canción entra cuando escuchas la mitad (o 4 minutos).

Además publica la canción en el panel multimedia de Windows (el que sale al cambiar el volumen) y puede
registrar lo que escuchas en [ListenBrainz](https://listenbrainz.org). La interfaz está en español e inglés.

### Requisitos

**Audio: lo importante**

Repro no lee el disco: **escucha** el audio del reproductor. Solo necesita que ese audio llegue a Windows como
un **dispositivo de grabación**, da igual el camino. Cualquier reproductor de CD, DVD o Blu-ray sirve si
puedes llevar su sonido al PC:

| Salida del reproductor | Cómo llega al PC |
|---|---|
| **Analógica** (RCA rojo/blanco o minijack) | A la **entrada de línea** del PC (en muchas placas base, el jack **azul**) o a una tarjeta de sonido USB con entrada de línea. Es lo más barato y es [mi montaje](#mi-montaje). |
| **Óptica o coaxial** (S/PDIF) | A una tarjeta de sonido o interfaz USB con entrada S/PDIF. |
| **HDMI** | Con una capturadora HDMI USB. Solo funciona si el reproductor permite enviar PCM por HDMI y la protección HDCP no lo bloquea. |

> [!IMPORTANT]
> - **La señal tiene que ser PCM estéreo.** Si usas una salida digital (óptica, coaxial o HDMI), elige **PCM**
>   en el menú de audio del reproductor, no *Bitstream*. Repro no entiende Dolby Digital ni DTS sin decodificar.
> - **Repro busca por defecto una entrada llamada "Line In".** Si tu dispositivo se llama distinto, arráncalo
>   con `--device "parte del nombre"`, por ejemplo `--device "USB Audio"`. El nombre aparece en
>   **Sonido → Grabar** de Windows.
> - **No uses la entrada de micrófono** (el jack rosa): es mono y distorsiona con la señal de un reproductor.

**Software**

- Windows 10 u 11 de 64 bits. Solo se ha probado en Windows 11.
- Microsoft Edge WebView2 (viene con Windows 11; en Windows 10 se instala con Edge).
- Conexión a internet: el reconocimiento, la lista del disco y las letras se consultan en línea.
- Para usarlo desde el código: Python 3.11 o superior.

### Mi montaje

Este es el único montaje en el que lo he probado:

```
LG BD560 ──(óptico)──────────► Fosi K5 Pro ──► auriculares / altavoces   (lo que escucho)
   │
   └──(AUDIO OUT, RCA)──► cable 2 RCA → jack 3,5 mm ──► entrada de línea azul del PC
                                                        "Line In (Realtek(R) Audio)"
                                                                 │
                                                                 ▼
                                                        Repro (solo escucha)
```

- **Reproductor:** LG BD560 (Blu-ray). Su pantalla no muestra los títulos de las canciones.
- **DAC/amplificador:** Fosi K5 Pro. El BD560 llega por óptico y el PC por USB; cambio de entrada en el K5 Pro.
- **Cable:** Amazon Basics de jack 3,5 mm a 2 RCA.
- **PC:** Windows 11 Pro, entrada de línea Realtek de la placa base.

El BD560 envía el audio a la vez por la salida digital y por la analógica. Por eso puedo escuchar por el
K5 Pro mientras el PC recibe una copia solo para reconocer la canción. El audio que escuchas **no pasa por el PC**.

### Instalación

**Opción A: la app empaquetada (no necesita Python)**

1. Descarga `Repro.zip` desde [Releases](https://github.com/runty834/Repro/releases/latest) y descomprímelo donde quieras.
2. Abre `Repro.exe`. Puedes anclarlo a la barra de tareas o al menú Inicio.

**Opción B: desde el código**

```powershell
git clone https://github.com/runty834/Repro.git
cd Repro
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\pythonw main.py
```

Para generar tú mismo `Repro.exe`:

```powershell
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python tools\build_exe.py
```

Queda en `dist\Repro\`. Para compartirlo, comprime la carpeta entera: el `.exe` necesita la carpeta `_internal`.

### Preparar Windows

1. Pulsa `Win + R`, escribe `mmsys.cpl` y pulsa Enter.
2. En la pestaña **Grabar**, comprueba que **Entrada de línea** está activada y que su barra se mueve
   cuando suena un CD.
3. En **Propiedades → Escuchar**, deja desmarcado **Escuchar este dispositivo**.
4. Si la señal es débil, súbele el nivel en **Propiedades → Niveles**.

### Uso

Abre Repro y reproduce un CD: en unos segundos aparece la canción.

- **Letra / Disco / Historial** y **Ajustes** (idioma, ListenBrainz y borrar historial): arriba a la derecha.
- **Pantalla completa:** F11, doble clic en la carátula o el botón de abajo a la derecha.
- Los controles y el cursor se ocultan solos a los 3 s sin mover el ratón.

Opciones (al final de `Repro.exe` o de `main.py`, por ejemplo en un acceso directo):

| Opción | Para qué |
|---|---|
| `--fullscreen` | Arrancar en pantalla completa. |
| `--threshold -70` | Umbral de silencio en dBFS (por defecto -70). Bájalo si la señal es muy débil. |
| `--device "Line In"` | Parte del nombre del dispositivo de entrada, si el tuyo se llama distinto. |
| `--levels` | Solo muestra el nivel de entrada, para calibrar (con `.venv\Scripts\python main.py`). |
| `--browser` | Usar el navegador en lugar de la ventana propia. |
| `--port 8765` | Puerto del servidor local. |

Los ajustes, el historial y el registro se guardan en `%LOCALAPPDATA%\Repro` (desde el código, en la
carpeta del proyecto).

**ListenBrainz (opcional):** en **Ajustes**, pega tu token de usuario de
[listenbrainz.org/settings](https://listenbrainz.org/settings/) y pulsa **Conectar**. Cada canción se registra
cuando la escuchas la mitad (o 4 minutos). El token se guarda solo en tu equipo, en `config.json`.

### Cómo funciona

| Archivo | Qué hace |
|---|---|
| `app/audio.py` | Captura la entrada de línea en un búfer circular. |
| `app/tracker.py` | Detecta música y silencios, decide cuándo reconocer, sigue el disco pista a pista y lleva el historial. |
| `app/lookup.py` | Reconocimiento con Shazam ([ShazamIO](https://github.com/shazamio/ShazamIO)) y lista del disco en [MusicBrainz](https://musicbrainz.org). |
| `app/lyrics.py` | Letras sincronizadas de [LRCLIB](https://lrclib.net). |
| `app/integrations.py` | Panel multimedia de Windows (SMTC) y ListenBrainz. |
| `app/server.py`, `app/static/` | Interfaz web local. |
| `main.py` | La abre en una ventana propia con [pywebview](https://pywebview.flowrl.com). |
| `tools/make_icon.py` | Genera el logo (`pip install pillow`). |
| `tools/build_exe.py` | Empaqueta `Repro.exe` con PyInstaller. |

### Limitaciones

- ShazamIO es una librería **no oficial**: si Shazam cambia su servicio, el reconocimiento puede dejar de
  funcionar hasta que la librería se actualice.
- Solo funciona en Windows.
- Desde el código, en el panel multimedia de Windows la app aparece como `pythonw`.

### Funciones futuras

Ideas para que Repro sirva a más gente, no solo a mi montaje:

- [ ] **Elegir el dispositivo de entrada desde Ajustes**, sin tener que usar `--device`.
- [ ] **Asistente de primera configuración:** detectar las entradas de audio, pedir que suene un CD, comprobar
      que llega señal y ajustar solo el umbral de silencio.
- [ ] **Más tipos de señal además de PCM estéreo**, como Dolby Digital o DTS, para reproductores que no
      pueden enviar PCM.
- [ ] **Versión para Mac y para Linux.**
- [ ] **Más idiomas** en la interfaz.
- [ ] **Instalador** con acceso directo, **`.exe` firmado** para que Windows no muestre el aviso de SmartScreen,
      y **aviso de actualizaciones** cuando haya una versión nueva.

### Licencia

[MIT](LICENSE).

---

## English

> [!WARNING]
> **Personal project, tested only on my PC.** Repro is built for my specific setup (see [My setup](#my-setup)).
> On another computer you may need to adjust the input device or the silence threshold.
>
> **Vibe coded.** The code was written by an AI (Claude Code) following my instructions. I've tested it by
> using it, but I haven't reviewed every line. Use it at your own risk.

Repro is a Windows desktop app for people who listen to CDs on a standalone player (CD, DVD or Blu-ray)
that doesn't show what's playing. Repro listens to the player's audio output through the PC's line input,
recognizes the song and shows:

- the artwork in high resolution, with a background colored from it;
- title, artist, album, year and track number, with a progress bar;
- line-by-line synced lyrics;
- the disc's full track list;
- a history that's kept between sessions. A song is added once you've heard half of it (or 4 minutes).

It also shows the song in the Windows media flyout (the one that appears when you change the volume) and can
log what you listen to on [ListenBrainz](https://listenbrainz.org). The interface is in Spanish and English.

### Requirements

**Audio: what matters**

Repro doesn't read the disc: it **listens** to the player's audio. All it needs is for that audio to reach
Windows as a **recording device**, however it gets there. Any CD, DVD or Blu-ray player works if you can get
its sound into the PC:

| Player output | How it reaches the PC |
|---|---|
| **Analog** (red/white RCA or minijack) | Into the PC's **line input** (on many motherboards, the **blue** jack) or a USB sound card with a line input. The cheapest option, and [my setup](#my-setup). |
| **Optical or coaxial** (S/PDIF) | Into a USB sound card or audio interface with an S/PDIF input. |
| **HDMI** | Through a USB HDMI capture card. Only works if the player can send PCM over HDMI and HDCP protection doesn't block it. |

> [!IMPORTANT]
> - **The signal must be stereo PCM.** If you use a digital output (optical, coaxial or HDMI), choose **PCM**
>   in the player's audio menu, not *Bitstream*. Repro can't handle undecoded Dolby Digital or DTS.
> - **By default Repro looks for an input named "Line In".** If your device has a different name, start it with
>   `--device "part of the name"`, for example `--device "USB Audio"`. The name is shown under
>   **Sound → Recording** in Windows.
> - **Don't use the microphone input** (the pink jack): it's mono and distorts with a player's signal.

**Software**

- 64-bit Windows 10 or 11. Only tested on Windows 11.
- Microsoft Edge WebView2 (included in Windows 11; on Windows 10 it comes with Edge).
- An internet connection: recognition, track lists and lyrics are looked up online.
- To run from source: Python 3.11 or later.

### My setup

This is the only setup I've tested it on:

```
LG BD560 ──(optical)─────────► Fosi K5 Pro ──► headphones / speakers   (what I listen to)
   │
   └──(AUDIO OUT, RCA)──► 2 RCA → 3.5 mm jack cable ──► PC's blue line input
                                                        "Line In (Realtek(R) Audio)"
                                                                 │
                                                                 ▼
                                                        Repro (listens only)
```

- **Player:** LG BD560 (Blu-ray). Its display doesn't show song titles.
- **DAC/amp:** Fosi K5 Pro. The BD560 comes in over optical and the PC over USB; I switch inputs on the K5 Pro.
- **Cable:** Amazon Basics 3.5 mm to 2 RCA.
- **PC:** Windows 11 Pro, Realtek line input on the motherboard.

The BD560 sends audio through its digital and analog outputs at the same time. So I listen through the
K5 Pro while the PC gets a copy only to recognize the song. The audio you listen to **doesn't go through the PC**.

### Installation

**Option A: the packaged app (no Python needed)**

1. Download `Repro.zip` from [Releases](https://github.com/runty834/Repro/releases/latest) and unzip it anywhere.
2. Open `Repro.exe`. You can pin it to the taskbar or the Start menu.

**Option B: from source**

```powershell
git clone https://github.com/runty834/Repro.git
cd Repro
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\pythonw main.py
```

To build `Repro.exe` yourself:

```powershell
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python tools\build_exe.py
```

It ends up in `dist\Repro\`. To share it, zip the whole folder: the `.exe` needs the `_internal` folder.

### Setting up Windows

1. Press `Win + R`, type `mmsys.cpl` and press Enter.
2. On the **Recording** tab, check that **Line In** is enabled and that its meter moves while a CD plays.
3. Under **Properties → Listen**, leave **Listen to this device** unchecked.
4. If the signal is weak, raise its level under **Properties → Levels**.

### Usage

Open Repro and play a CD: the song shows up within a few seconds.

- **Lyrics / Disc / History** and **Settings** (language, ListenBrainz and clear history): top right.
- **Full screen:** F11, double-click the artwork, or the button at the bottom right.
- Controls and the cursor hide after 3 s without moving the mouse.

Options (after `Repro.exe` or `main.py`, for example in a shortcut):

| Option | What it does |
|---|---|
| `--fullscreen` | Start in full screen. |
| `--threshold -70` | Silence threshold in dBFS (default -70). Lower it if the signal is very weak. |
| `--device "Line In"` | Part of the input device's name, if yours is named differently. |
| `--levels` | Only print the input level, for calibration (with `.venv\Scripts\python main.py`). |
| `--browser` | Use the browser instead of its own window. |
| `--port 8765` | Local server port. |

Settings, history and the log are stored in `%LOCALAPPDATA%\Repro` (from source, in the project folder).

**ListenBrainz (optional):** in **Settings**, paste your user token from
[listenbrainz.org/settings](https://listenbrainz.org/settings/) and click **Connect**. Each song is logged once
you've heard half of it (or 4 minutes). The token is stored only on your computer, in `config.json`.

### How it works

| File | What it does |
|---|---|
| `app/audio.py` | Captures the line input into a ring buffer. |
| `app/tracker.py` | Detects music and silence, decides when to recognize, follows the disc track by track and keeps the history. |
| `app/lookup.py` | Recognition with Shazam ([ShazamIO](https://github.com/shazamio/ShazamIO)) and track lists from [MusicBrainz](https://musicbrainz.org). |
| `app/lyrics.py` | Synced lyrics from [LRCLIB](https://lrclib.net). |
| `app/integrations.py` | Windows media flyout (SMTC) and ListenBrainz. |
| `app/server.py`, `app/static/` | Local web interface. |
| `main.py` | Opens it in its own window with [pywebview](https://pywebview.flowrl.com). |
| `tools/make_icon.py` | Generates the logo (`pip install pillow`). |
| `tools/build_exe.py` | Packages `Repro.exe` with PyInstaller. |

### Limitations

- ShazamIO is an **unofficial** library: if Shazam changes its service, recognition may stop working until
  the library is updated.
- Windows only.
- When run from source, the app shows up as `pythonw` in the Windows media flyout.

### Roadmap

Ideas to make Repro useful to more people, not just my setup:

- [ ] **Choose the input device in Settings**, without needing `--device`.
- [ ] **First-run setup wizard:** detect audio inputs, ask you to play a CD, check that the signal arrives and
      set the silence threshold automatically.
- [ ] **More signal types besides stereo PCM**, such as Dolby Digital or DTS, for players that can't output PCM.
- [ ] **macOS and Linux versions.**
- [ ] **More interface languages.**
- [ ] **Installer** with a shortcut, a **signed `.exe`** so Windows doesn't show the SmartScreen warning,
      and an **update notice** when a new version is out.

### License

[MIT](LICENSE).
