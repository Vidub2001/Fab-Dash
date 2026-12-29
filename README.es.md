<div align="center">

<img src="docs/img/icon.png" width="96" height="96" alt="">

# Fab-Dash

**Una sola página web para tu máquina de IA local: GPU, modelos de llama-swap y servicios Docker.**<br>
Un único archivo Python sin dependencias, una interfaz en español, francés e inglés.

[![Licencia: GPL-3.0-or-later](https://img.shields.io/badge/licencia-GPL--3.0--or--later-3cc48a)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20·%20solo%20stdlib-3776ab)
![Linux | NVIDIA](https://img.shields.io/badge/plataforma-Linux%20·%20NVIDIA-0b2545)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ed)

[Primeros pasos](#primeros-pasos) · [Configuración](#configuración) · [Seguridad](#seguridad) · [Contribuir](#contribuir) · [Guía completa](docs/GUIDE.es.md)

[Français](README.fr.md) · [English](README.md) · **Español**

<br>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/theme-neon.webp"><img src="docs/img/theme-technical-light.webp" alt="Fab-Dash: estado de las GPU, servicios, tarjetas GPU y máquina, modelos de llama-swap" width="100%"></picture>

</div>

## Por qué Fab-Dash

- **Todo en una pantalla.** Carga, VRAM, temperatura y potencia de cada GPU NVIDIA, CPU por hilo, RAM, swap, discos y sus caudales, con curvas de 2 minutos actualizadas cada segundo.
- **Tus modelos en un clic.** Carga, descarga y mide (bench) los modelos de [llama-swap](https://github.com/mostlygeek/llama-swap); la velocidad medida (tok/s) se conserva entre reinicios.
- **Tus servicios Docker a mano.** Inicia, detén y abre tus proyectos Docker Compose. El **modo exclusivo** libera las GPU antes de que arranque un modelo o un servicio GPU: dos trabajos pesados nunca se disputan la VRAM.
- **Actualizaciones sin sorpresas.** Una vez por semana, Fab-Dash compara tus imágenes Docker con su registro (y comprueba los repositorios git y paquetes npm de las imágenes construidas localmente), y luego muestra los comandos exactos que hay que lanzar. Nunca los ejecuta por ti.
- **El espacio en disco vigilado.** Un análisis cada noche muestra la evolución de cada volumen y cuándo alcanzará el umbral de alerta, las carpetas más grandes, los archivos de modelos que ninguna configuración cita (huérfanos) o duplicados, y las imágenes, volúmenes y caché Docker recuperables, con los comandos para copiar.
- **Se configura desde la página.** La pestaña ⚙ Ajustes modifica `config.json` con formularios, propone los proyectos Compose que ya están en la máquina y aplica los cambios sin reiniciar.
- **Ligero y privado.** Sin base de datos, sin telemetría, ninguna llamada externa salvo la comprobación semanal de los registros. Tus otras aplicaciones web pueden integrarse como pestañas.

## Cuatro apariencias

<table>
<tr>
<td width="50%" align="center"><img src="docs/img/theme-classic.webp" alt="Apariencia Clásica"><br><sub>Clásico</sub></td>
<td width="50%" align="center"><img src="docs/img/theme-neon.webp" alt="Apariencia Neón"><br><sub>Neón</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="docs/img/theme-technical-dark.webp" alt="Apariencia Técnica, oscura"><br><sub>Técnico · oscuro</sub></td>
<td width="50%" align="center"><img src="docs/img/theme-technical-light.webp" alt="Apariencia Técnica, clara"><br><sub>Técnico · claro</sub></td>
</tr>
</table>

La apariencia se elige arriba a la derecha de la página y cada navegador recuerda la suya.

<table>
<tr>
<td width="33%" align="center"><img src="docs/img/settings.webp" alt="Pestaña Ajustes"><br><sub>Ajustes</sub></td>
<td width="33%" align="center"><img src="docs/img/updates.webp" alt="Pestaña Actualizaciones"><br><sub>Actualizaciones</sub></td>
<td width="33%" align="center"><img src="docs/img/help.webp" alt="Pestaña Ayuda"><br><sub>Ayuda</sub></td>
</tr>
</table>

## Funciones

<details>
<summary><strong>Lista completa</strong></summary>

**Supervisión**
- Una tarjeta por GPU NVIDIA: indicador de carga, VRAM, temperatura, potencia, curvas de carga y de VRAM, procesos que usan la tarjeta (con su contenedor Docker).
- Tarjeta de la máquina: indicador y temperatura de la CPU, carga media, una barra por hilo, RAM, swap, discos (ocupación, caudales de lectura y escritura), intercambios de swap.
- Alerta cuando hay un modelo cargado pero las GPU están casi vacías (modelo que funciona en la CPU por error).
- Medidas solo cuando hay un navegador abierto: ninguna llamada a `nvidia-smi` si nadie mira.

**llama-swap**
- Modelos de chat en tarjetas (archivo, contexto, reparto, insignias vision y draft, última velocidad medida), modelos auxiliares (embeddings, voz) en una línea.
- Cargar, descargar, **Bench**: una respuesta larga, una prueba de calentamiento y luego la prueba medida; resultados guardados en `data/` con un historial y un informe Markdown.
- Opcional: deja vacía la URL de llama-swap y el bloque desaparece.

**Servicios**
- Iniciar, detener, abrir (↗) cualquier proyecto Docker Compose; URL de salud para saber cuándo está listo.
- Modo exclusivo para los servicios GPU; servicios que controlan otros; servicios con varios motores.
- Registros de Fab-Dash, de llama-swap y de cada servicio en la pestaña **Registros**.

**Actualizaciones**
- Comprobación semanal de cada imagen (petición HEAD anónima, sin descarga ni cuota de Docker Hub), comprobación cada hora de las imágenes aparecidas desde entonces.
- Imágenes construidas localmente: repositorios git, imagen base y paquetes npm del build.
- Imágenes fijadas en una etiqueta con fecha o con versión: se señalan las etiquetas más recientes de la misma serie.
- **Actualizar** vuelve a comprobar al momento solo las imágenes que acabas de actualizar.
- Comandos listos para copiar: pull, reinicio solo si el servicio estaba en marcha, limpieza de la imagen anterior.

**Interfaz**
- Pestaña Ajustes con formularios o en JSON, comprobación antes de guardar, contraseña por defecto.
- Pestañas integradas para tus otras aplicaciones web (o enlaces que abren una pestaña nueva del navegador).
- Confirmación en dos clics para cada acción, una acción a la vez, **Cancelar** en cualquier momento.
- Cuatro apariencias, tres idiomas, cabe en una pantalla de 1920 × 1000 sin desplazamiento.

</details>

## Requisitos

- Linux con Python 3.9 o posterior (solo la biblioteca estándar, nada que instalar con pip).
- GPU NVIDIA y `nvidia-smi` para las tarjetas GPU (el resto funciona sin ellas).
- Docker con el plugin Compose para los servicios y las actualizaciones; la cuenta que ejecuta Fab-Dash debe estar en el grupo `docker`.
- [llama-swap](https://github.com/mostlygeek/llama-swap), opcional.

## Primeros pasos

```bash
git clone https://github.com/Vidub2001/Fab-Dash.git ~/fab-dash
cd ~/fab-dash
./install.sh
```

`install.sh` crea `config.json` a partir de `config.example.json`, un archivo `.env` con una contraseña aleatoria para la pestaña Ajustes (se muestra una sola vez) y un servicio systemd `fab-dash` que se ejecuta con tu cuenta. Después abre <http://127.0.0.1:8095>.

Sin systemd, para una prueba rápida:

```bash
cp config.example.json config.json
DASH_SETTINGS_OPEN=1 python3 fabdash.py
```

Para actualizar Fab-Dash: `git pull` y luego `sudo systemctl restart fab-dash` (un cambio solo en `index.html` basta con recargar la página).

## Configuración

La [guía completa](docs/GUIDE.es.md) detalla cada función, cada clave y la API.

Todo se ajusta en la pestaña ⚙ **Ajustes**: escribe `config.json`, guarda la versión anterior en `config.json.bak-ui` y aplica los cambios al momento (salvo `bind`, `port` y `data_dir`, que se leen al arrancar).

| Clave | Por defecto | Función |
|---|---|---|
| `lang` | `fr` | `fr`, `en` o `es`: interfaz, mensajes y pestaña Ayuda |
| `title`, `subtitle` | nombre de la máquina, ninguno | nombre y subtítulo arriba a la izquierda |
| `bind`, `port` | `127.0.0.1`, `8095` | dirección y puerto de escucha |
| `llama_swap.url` | `http://127.0.0.1:8080` | dirección de llama-swap; vacía = sin bloque LLM |
| `llama_swap.config`, `.container`, `.dir` | | `config.yaml` leído para el detalle de los modelos, nombre del contenedor, carpeta compose |
| `services` | `[]` | servicios Docker Compose: `id`, `name`, `dir`, `port`, `health`, `gpu`, `start_timeout`…; `compose_service` y `compose_profiles` para apuntar a un servicio de un proyecto que contiene varios; `variants` para un menú en la casilla que inicia uno u otro servicio compose (por ejemplo dos modelos de un mismo motor), cada una mostrada como tarjeta en su propio bloque con su tamaño de contexto (`ctx`, o la variable `CONTEXT` del servicio compose) |
| `disks` | `["/"]` | puntos de montaje mostrados en la tarjeta de la máquina |
| `tabs` | llama-swap | aplicaciones web integradas: `id`, `name`, `port` + `path` o `url`, `external` |
| `aux_models` | embed, bge, whisper… | patrones de los modelos auxiliares (sin botones) |
| `bench_prompt`, `bench_max_tokens`, `bench_runs` | | ajustes del bench |

Variables de entorno, en `.env` (se leen al arrancar):

| Variable | Función |
|---|---|
| `DASH_PASSWORD` | contraseña de toda la página (HTTP Basic, cualquier nombre de usuario) |
| `DASH_ALLOW_OPEN=1` | permite escuchar en la red sin `DASH_PASSWORD` |
| `DASH_SETTINGS_PASSWORD` | contraseña pedida para guardar en la pestaña Ajustes |
| `DASH_SETTINGS_OPEN=1` | guarda en la pestaña Ajustes sin contraseña |
| `LLAMA_SWAP_KEY` | clave API de llama-swap, si está activada |

La pestaña Ayuda muestra `aide.<idioma>.md`; coloca tu propio `aide.md` junto a `index.html` para sustituirlo (se relee cada vez que se abre la pestaña).

## Seguridad

- Por defecto, Fab-Dash solo escucha en `127.0.0.1`. Para abrirlo a tu red (`"bind": "0.0.0.0"`), define `DASH_PASSWORD`, o `DASH_ALLOW_OPEN=1` si aceptas una página abierta en una red de confianza.
- La cuenta que ejecuta Fab-Dash está en el grupo `docker`, lo que equivale a un acceso root. Un servicio puede declarar sus propios comandos (`start_cmd`, `stop_cmd`, `update_steps`): por eso guardar los ajustes exige `DASH_SETTINGS_PASSWORD`, salvo si defines `DASH_SETTINGS_OPEN=1`.
- No hay TLS: las contraseñas viajan en claro por HTTP. No expongas nunca Fab-Dash en Internet; para un acceso remoto, usa una VPN o un túnel.
- Las peticiones POST exigen una cabecera `X-Requested-With` (protección CSRF), el tamaño de los cuerpos está limitado y ningún valor que venga del navegador llega a un shell.

## Organización del proyecto

| Archivo | Función |
|---|---|
| `fabdash.py` | servidor: métricas, llama-swap, Docker Compose, actualizaciones, API HTTP |
| `index.html` | toda la interfaz (HTML, CSS y JavaScript, sin CDN) |
| `locales/en.json`, `locales/es.json` | traducciones (el francés es el idioma de origen) |
| `aide.fr.md`, `aide.en.md`, `aide.es.md` | pestaña Ayuda |
| `config.example.json` | ejemplo de configuración |
| `fab-dash.service`, `install.sh` | servicio systemd e instalador |

## Limitaciones conocidas

- Solo GPU NVIDIA (`nvidia-smi`); las tarjetas AMD e Intel aún no se miden.
- Solo Linux (`/proc` y `/sys` se leen directamente).
- Los endpoints de llama-swap usados (`/running`, `/upstream/<id>/health`, `/unload`, `/logs`) son los de su documentación actual.
- Una acción a la vez; la página no está pensada para que varias personas controlen la máquina al mismo tiempo.

## Contribuir

Las incidencias y las pull requests son bienvenidas. El francés es el idioma de origen: los mensajes del servidor pasan por `_("…")` en `fabdash.py`, con sus entradas en la sección `server` de `locales/en.json` y `locales/es.json`; los textos de la interfaz se traducen a partir de la sección `ui` de los mismos archivos.

## Desarrollo con IA

Fab-Dash se desarrolla con una ayuda importante de la IA generativa: gran parte del código y de la documentación se escribe con Claude (Anthropic). El mantenedor decide qué se construye, revisa y prueba cada cambio en su propia máquina antes de publicarlo, y responde del resultado.

## Agradecimientos

Inspirado en [RigUp](https://github.com/guscanales/rigup), de guscanales (MIT). Construido en torno a [llama-swap](https://github.com/mostlygeek/llama-swap), de mostlygeek.

## Créditos

Icono de la aplicación: [«Deep Learning» de Icons8](https://icons8.com/icons/set/deep-learning--style-stickers), usado según la [licencia gratuita de Icons8](https://icons8.com/license) (enlace de atribución).

## Autor

Fab-Dash está desarrollado por Fabrice Joffre: [joffre.me](https://joffre.me).

## Licencia

Fab-Dash es software libre, publicado bajo la Licencia Pública General de GNU, versión 3 o (a tu elección) cualquier versión posterior: ver [LICENSE](LICENSE). El icono no está cubierto por esta licencia (ver Créditos).
