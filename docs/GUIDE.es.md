# Fab-Dash — Guía completa

[English](GUIDE.md) · [Français](GUIDE.fr.md) · **Español** · [Volver al README](../README.es.md)

Esta guía describe todas las funciones de Fab-Dash, su configuración y su funcionamiento interno. Para una instalación rápida, consulta el [README](../README.es.md#primeros-pasos).

Las capturas muestran una máquina de ejemplo (dos GPU, llama-swap y algunos servicios Docker Compose) con medidas simuladas.

## Índice

1. [Vista general](#1-vista-general)
2. [Panel](#2-panel)
3. [Servicios con variantes o motores](#3-servicios-con-variantes-o-motores)
4. [Registros](#4-registros)
5. [Pestañas integradas](#5-pestañas-integradas)
6. [Updates](#6-updates)
6 bis. [Espacio en disco (pestaña Discos)](#6-bis-espacio-en-disco-pestaña-discos)
7. [Ayuda](#7-ayuda)
8. [Apariencias](#8-apariencias)
9. [Idiomas](#9-idiomas)
10. [Ajustes](#10-ajustes)
11. [Referencia de configuración](#11-referencia-de-configuración)
12. [Funcionamiento interno](#12-funcionamiento-interno)
13. [Seguridad](#13-seguridad)
14. [Instalación, actualización, solución de problemas](#14-instalación-actualización-solución-de-problemas)

---

## 1. Vista general

Fab-Dash es una única página web para una máquina de IA local. Muestra en tiempo real las GPU NVIDIA, la CPU, la RAM y los discos, controla los modelos de [llama-swap](https://github.com/mostlygeek/llama-swap) y los servicios Docker Compose, e integra tus otras aplicaciones web como pestañas.

- **Componentes**: `fabdash.py` (servidor, solo biblioteca estándar de Python) e `index.html` (interfaz HTML, CSS y JavaScript, sin dependencias ni CDN).
- **Requisitos**: Linux, Python 3.9 o superior; `nvidia-smi` para las GPU; Docker con el plugin Compose para los servicios; llama-swap es opcional.
- **Puerto por defecto**: `8095`, en `127.0.0.1`.

![Panel](img/guide/es-overview.webp)

La página tiene cinco pestañas fijas, luego una pestaña por aplicación integrada y después el botón Ajustes:

| Pestaña | Contenido |
|---|---|
| **Panel** | estado de las GPU, servicios, tarjetas GPU y máquina, modelos de llama-swap, bloques de servicios con variantes |
| **Registros** | registro de acciones de Fab-Dash, registro de llama-swap, registros de cada servicio |
| **Updates** | actualizaciones de imágenes Docker y de fuentes, comandos para copiar |
| **Discos** | espacio en disco: volúmenes, carpetas más grandes, archivos de modelos (huérfanos, duplicados), Docker |
| **Ayuda** | tu propia ayuda (Markdown) o la ayuda incluida con Fab-Dash |
| **Aplicaciones integradas** | la interfaz web de otra aplicación, a toda altura |
| **Ajustes** | toda la configuración, en formularios o en JSON |

La cabecera muestra el logotipo, el nombre (`title`, por defecto el nombre de la máquina) y el subtítulo (`subtitle`), las pestañas, el botón Ajustes, la lista de apariencias y la fecha. El navegador recuerda la pestaña abierta. La página cabe en una pantalla de 1920 × 1000 sin desplazamiento.

## 2. Panel

### 2.1 Estado de las GPU

Una píldora «*N* GPU · *VRAM usada* / *VRAM total* GB», el botón **Liberar las GPU** (descarga el modelo de llama-swap y detiene todos los servicios GPU) y una línea de resumen: GPU libres, GPU ocupadas por *modelo + servicio*, o la acción en curso.

Debajo aparece un aviso rojo en caso de **error de una acción** (se cierra con «×» o desaparece a los 10 minutos) o con la alerta **«GPU vacías con un modelo cargado»**: hay un modelo cargado, pero las GPU usan menos de 1 GB en total durante 20 s, señal de un modelo que se ejecuta en la CPU (un contenedor que perdió el acceso a la GPU). Se ignoran los modelos de embeddings, voz y reranking.

### 2.2 Servicios

Una casilla por servicio, en el orden de la configuración, más una casilla **llama-swap** al principio cuando llama-swap está configurado.

| Estado | Significado |
|---|---|
| detenido | ningún contenedor del proyecto compose está en marcha |
| iniciando… | contenedor en marcha, la URL de salud aún no responde bien |
| listo | contenedor en marcha y URL de salud correcta |
| carpeta no encontrada | la carpeta `dir` no existe |
| error de docker | `docker compose` falló |

Botones: **Iniciar**, **Detener**, **↗** (abre la aplicación en el puerto del servicio, con el host de la barra de direcciones de tu navegador) y **Bench** para un servicio que declara un modelo de bench. La etiqueta «gpu» marca un servicio que participa en el modo exclusivo.

**Casilla llama-swap**: **Iniciar** vuelve a cargar el último modelo principal usado (guardado en `data/last_model.json`, que también se actualiza cuando otro cliente carga un modelo), **Detener** descarga el modelo sin detener el contenedor. Si el contenedor está detenido («inaccesible»), **Iniciar** lo vuelve a levantar (`docker compose up -d` en `llama_swap.dir`) sin cargar ningún modelo.

### 2.3 Tarjetas GPU y tarjeta de máquina

Cada **tarjeta GPU** muestra un indicador de carga, la VRAM, la temperatura, el consumo, dos gráficas de 2 minutos (carga y VRAM con escala automática) y los procesos que usan la tarjeta, con el nombre de su contenedor Docker.

La **tarjeta de máquina** muestra el indicador y la temperatura de la CPU, la carga media, una barra por hilo, la RAM y el swap, la ocupación de los discos configurados, una gráfica de RAM, las velocidades de lectura y escritura de cada disco local y el tráfico de swap (un tráfico de swap constante indica falta de RAM).

Las medidas solo se toman mientras hay una página abierta: sin visitantes, Fab-Dash no llama a `nvidia-smi`.

### 2.4 Modelos de llama-swap

Una tarjeta por modelo de chat declarado en llama-swap: nombre, archivo, contexto, reparto entre tarjetas, etiquetas **visión** y **draft** (leídas del `config.yaml` de llama-swap), última velocidad medida, botones **Cargar** / **Descargar** y **Bench**. Los modelos auxiliares (embeddings, voz, transcripción…) se agrupan en una línea, con un punto verde cuando están cargados. Los modelos «peer» (otros servidores retransmitidos por llama-swap) no tienen tarjeta.

**Bench**: carga el modelo si hace falta y envía dos veces una petición larga («Escribe 1500 palabras sobre la historia de la informática.», 2000 tokens, temperatura 0); la primera pasada sirve de calentamiento, solo cuenta la segunda. La velocidad procede de `timings.predicted_per_second` de llama.cpp. Los resultados van a `data/bench.json`, el historial completo a `data/bench-history.jsonl` y una tabla a `data/bench-report.md`.

El botón **Abrir ↗** del bloque abre `/ui/` de llama-swap. Deja vacía la URL de llama-swap en Ajustes para ocultar todo lo relacionado con él.

### 2.5 Modo exclusivo

Las GPU no pueden alojar a la vez un modelo grande y un servicio GPU. La casilla **Modo exclusivo** (marcada por defecto) evita el conflicto:

| Acción | Modo exclusivo | Sin modo exclusivo |
|---|---|---|
| Cargar un modelo | detiene antes los servicios GPU | carga sin detener nada |
| Iniciar un servicio GPU | descarga el modelo y detiene los otros servicios GPU | inicia sin detener nada |
| Iniciar un servicio no GPU | inicia sin detener nada | igual |
| Liberar las GPU | descarga y detiene todo | igual |

Sin modo exclusivo, te corresponde comprobar que la VRAM es suficiente.

### 2.6 Confirmación, una acción cada vez, cancelar

Toda acción que cambia algo exige un segundo clic en menos de 4 segundos. Solo se ejecuta una acción a la vez; el aviso bajo el estado de las GPU la muestra con un botón **Cancelar**, que interrumpe las esperas, mata un comando `docker compose` en curso y descarga un modelo a medio cargar.

## 3. Servicios con variantes o motores

Una casilla de servicio puede llevar un **menú**, de dos tipos.

**Variantes**: la casilla inicia, a elección, uno de varios servicios compose del mismo proyecto que nunca funcionan juntos (por ejemplo, dos modelos del mismo motor de inferencia, en las mismas GPU).

- El menú de la casilla elige la variante; **Iniciar** arranca su servicio compose (con sus perfiles compose, si los hay), **Detener** detiene el que está en marcha.
- Un **bloque aparte**, a la derecha de los modelos de llama-swap, muestra una tarjeta por variante: nombre, nota, **tamaño de contexto** (el campo `ctx`, o si no la variable `CONTEXT`, `CTX_SIZE` o `CTX` del servicio en `docker-compose.yml`), última velocidad medida, **Iniciar** / **Detener**, **Bench** (si la variante declara un modelo de bench, accesible a través de llama-swap) y **Abrir ↗**.
- Cada variante tiene su propia velocidad medida y su propia fuente en la pestaña Registros.

![Bloque de un servicio con variantes](img/guide/es-variant-block.webp)

**Motores**: la casilla inicia una aplicación (por ejemplo, una interfaz web para Claude Code) conectada al motor elegido. Cada motor tiene un archivo de perfil `<perfil>.env` en la carpeta del servicio y, o bien un **servicio motor** (otro servicio de Fab-Dash, que se inicia si hace falta), o bien un **modelo de llama-swap** (precargado). Al iniciar, Fab-Dash escribe `LLM_PROFILE=<perfil>` en el `.env` del servicio y ejecuta `docker compose up -d`, que recrea el contenedor si el perfil cambió. Con el servicio en marcha, elegir otro motor convierte **Detener** en **Cambiar**. Fab-Dash nunca lee el contenido de los perfiles.

## 4. Registros

Una zona de registros a pantalla completa y un selector de fuente: **acciones** (registro con fecha y hora de Fab-Dash), **llama-swap** (su API `/logs`, o si no `docker logs`), y luego cada servicio (y cada variante): las últimas 120 líneas de `docker compose logs`.

## 5. Pestañas integradas

Cada pestaña declarada muestra la interfaz web de una aplicación en un marco a toda altura. La dirección se construye con el host de la barra de direcciones de tu navegador (`http://<host>:<puerto><ruta>`) o se da completa (`url`). El marco se carga al abrirlo por primera vez y después se mantiene. Una barra ofrece **Recargar** y **Abrir en una pestaña ↗**.

Una aplicación que prohíbe mostrarse dentro de otra página (cabecera `X-Frame-Options` o `frame-ancestors`) queda en blanco. Dos soluciones: marcar **Nueva pestaña** (la pestaña pasa a ser un simple enlace, marcado ↗) o servir la aplicación a través de un pequeño proxy (Caddy, por ejemplo) que quite la restricción. Comprobación:

```bash
curl -sI http://127.0.0.1:<puerto>/ | grep -iE 'x-frame-options|content-security-policy'   # nada = se puede integrar
```

## 6. Updates

Un punto en el nombre de la pestaña lo resume: rojo si hay una actualización disponible o un servicio que reiniciar, verde si no.

- **Alcance**: las imágenes de todos los contenedores de la máquina, en marcha o detenidos.
- **Frecuencia**: una comprobación en el registro como mucho una vez por semana (petición HEAD anónima del digest, sin descarga, sin cuota de Docker Hub), más una comprobación cada hora de las imágenes aparecidas desde entonces.
- **Actualizar** vuelve a leer el estado local y comprueba enseguida en el registro las imágenes que acabas de cambiar.
- **Por reiniciar**: la imagen se descargó, pero el contenedor sigue ejecutando la antigua.
- **Un bloque por proyecto compose**, con **comandos para copiar**: `docker compose pull`, reinicio solo si el servicio estaba en marcha, eliminación de la imagen antigua. Fab-Dash nunca ejecuta estos comandos.
- **Imágenes fijadas a una etiqueta con fecha o con versión** (`unified-cuda-2026-12-04`, `0.2.27-cuda13`): se señalan las etiquetas más recientes de la misma serie (mismo prefijo y sufijo; para una versión, misma versión mayor), con los comandos para cambiar de etiqueta. Solo informativo, no cuenta en el punto rojo.
- **Imágenes construidas localmente**: Fab-Dash comprueba sus fuentes: repositorios git del proyecto, imágenes base del `Dockerfile`, paquetes npm instalados globalmente. Propone `git pull`, una etiqueta `:previous` para volver atrás y `docker compose build --pull`.
- **Procedimiento propio de un servicio**: `update_steps` sustituye los comandos estándar, `update_repos` añade repositorios a vigilar, `build_env` define variables delante de `docker compose build`.

![Pestaña Updates](img/updates.webp)

## 6 bis. Espacio en disco (pestaña Discos)

Un análisis por noche (hora ajustable), o a petición con **Analizar ahora**. Un punto rojo en la pestaña señala un volumen por encima del umbral de alerta (85 % por defecto).

- **Volúmenes** (los de `disks`): ocupación, evolución en 7 días y, si crece, número estimado de días antes del umbral.
- **Reparto** de cada volumen entre las subcarpetas de las «carpetas detalladas» (`~` por defecto), Docker y el resto; carpetas de modelos y Docker en color.
- **Archivos de modelos** de las carpetas declaradas: tamaño, último acceso y estado. **Huérfano**: ningún archivo de configuración cita el archivo ni una de sus carpetas (el `config.yaml` de llama-swap y su carpeta, los archivos de configuración de las carpetas de los servicios y de los modelos, los archivos que añada). **Duplicado**: mismo contenido que otro archivo (mismo tamaño, mismo principio y mismo final); un enlace físico ya existente no cuenta. Desmarque «Señalar huérfanos» para una carpeta cuya aplicación gestiona sus propios modelos (ComfyUI, por ejemplo).
- **Carpetas más grandes**, con su evolución en 7 días. Las carpetas ilegibles (permisos) se señalan y no se cuentan.
- **Docker** (`docker system df -v`): imágenes sin contenedor, imágenes colgantes, volúmenes, caché de build. Se conserva una imagen citada por una línea `image:` activa de un compose en servicio (`docker-compose.yml` o `compose.yaml` de las carpetas de los servicios, de llama-swap y de las subcarpetas de `disk_scan.top_dirs`, sin comentarios ni compose de prueba o de copia de seguridad; tag fijado de un servicio parado), así como la más reciente de las demás imágenes de un repositorio aún en uso (vuelta atrás). Los volúmenes anónimos sin contenedor (restos de contenedores antiguos) se agrupan en una línea y se proponen a `docker volume prune -f`; los volúmenes con nombre sin contenedor se señalan pero nunca se incluyen en los comandos.
- **Comandos para copiar**: `rm -i` para los huérfanos, `ln -f` para los duplicados del mismo disco, `docker image rm`, `docker image prune -f`, `docker builder prune -f --filter until=168h`. Fab-Dash no borra nada por sí mismo.
- Todo se ajusta en **Ajustes**, sección **Pestaña Discos** (claves `disk_scan.*`).

## 7. Ayuda

La pestaña Ayuda muestra `aide.md` si existe junto a `index.html` (tu propio texto: qué modelo para qué tarea, reglas de la casa…), o si no la ayuda incluida en el idioma elegido (`aide.es.md`, `aide.en.md`, `aide.fr.md`). El archivo se vuelve a leer cada vez que se abre la pestaña: una modificación aparece sin reiniciar.

Markdown admitido: `## título` (la primera sección a todo el ancho, las siguientes lado a lado), tablas, listas, `**negrita**` y `` `código` ``. Tras cada Bench, la velocidad medida se escribe automáticamente en `aide.md`, en la fila de la tabla cuya primera celda es exactamente el nombre del modelo (copia `aide.md.bak-auto`). Para un servicio con variantes, la fila buscada lleva el nombre del servicio para la primera variante («Strata») y el nombre del servicio seguido del de la variante para las demás («Strata Qwen4»); el campo `aide_row` de una variante da otro nombre.

**Valores rellenados al mostrar**: `aide.md` puede contener marcadores que se sustituyen cada vez que se abre la pestaña, sin modificar el archivo: `{{tps:CLAVE}}` muestra la velocidad del último Bench (`data/bench.json`; CLAVE: modelo de llama-swap, `strata`, `strata:qwen4`…), `{{fiab:CLAVE}}` y `{{v32:CLAVE}}` muestran una puntuación de `data/bench-scores.json`, un archivo que mantienen al día sus propios bancos de pruebas (`{"fiab": {"CLAVE": {"score": 49, "max": 51}}}`). Un valor no encontrado se muestra como «—».

![Pestaña Ayuda](img/help.webp)

## 8. Apariencias

Cuatro apariencias, a elegir en la lista de arriba a la derecha. Solo cambian el aspecto. Cada navegador guarda la suya (Neón por defecto).

| Apariencia | Aspecto |
|---|---|
| **Clásico** | sobrio, fondo oscuro, zonas de los indicadores discretas |
| **Neón** | fondo azul noche, un color luminoso por bloque, halos |
| **Técnico · oscuro** | estilo banco de pruebas: grafito mate, fuente monoespaciada, ámbar, cuadrícula de osciloscopio, indicadores y barras segmentados |
| **Técnico · claro** | el mismo diseño sobre un gris «papel» que no cansa la vista |

<table>
<tr>
<td width="50%" align="center"><img src="img/theme-classic.webp" alt="Clásico"><br><sub>Clásico</sub></td>
<td width="50%" align="center"><img src="img/theme-neon.webp" alt="Neón"><br><sub>Neón</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="img/theme-technical-dark.webp" alt="Técnico · oscuro"><br><sub>Técnico · oscuro</sub></td>
<td width="50%" align="center"><img src="img/theme-technical-light.webp" alt="Técnico · claro"><br><sub>Técnico · claro</sub></td>
</tr>
</table>

## 9. Idiomas

Interfaz en **francés** (por defecto), **inglés** o **español**: textos de la página, mensajes del servidor, pestañas Updates y Ayuda, fechas. El idioma se elige en Ajustes → General → Idioma (clave `lang`) y se aplica a todos los navegadores. El francés es el idioma de origen; las traducciones están en `locales/en.json` y `locales/es.json`.

## 10. Ajustes

El botón **Ajustes** (arriba a la derecha) abre toda la configuración en formularios. La columna de la izquierda lista las secciones (y cada servicio, que se edita en su propia página); la sección elegida ocupa el resto de la pantalla:

- **General**: idioma, nombre mostrado, subtítulo, dirección de escucha, puerto, carpeta de datos (las tres últimas, marcadas ↻, solo se leen al arrancar).
- **Discos mostrados**: puntos de montaje, en el orden que quieras.
- **llama-swap y bench**: URL (vacía = desactivado), contenedor, carpeta compose, archivo `config.yaml`, patrones de modelos auxiliares, texto, longitud y número de pasadas del bench.
- **Servicios**: las casillas dispuestas como el bloque Servicios del panel (filas y columnas); arrastre una casilla con el ratón (o ← →) para cambiar su lugar, llama-swap incluido (`llama_swap.order`). **Editar** abre el formulario del servicio (id, nombre, carpeta compose, puerto, URL de salud, nota, tiempo máximo de arranque, GPU). **+ Servicio** propone los **proyectos Docker Compose encontrados en la máquina** y aún no declarados. Bajo cada servicio: **+ Variante** o **+ Motor** (sección 3) y **Opciones avanzadas** (comandos de arranque y parada, procedimiento de actualización…).
- **Pestañas integradas**: nombre, puerto y ruta o URL, casilla Nueva pestaña.
- **Pestaña Discos**: análisis nocturno, hora, umbral de alerta, carpetas detalladas, carpetas de modelos, archivos donde se citan los modelos, Docker ([6 bis](#6-bis-espacio-en-disco-pestaña-discos)).
- **Editar el JSON** cambia al archivo en bruto; **Comprobar** valida sin guardar; **Guardar** escribe `config.json`, guarda la versión anterior en `config.json.bak-ui` y aplica los cambios al instante, sin reiniciar.

![Pestaña Ajustes](img/guide/es-settings.webp)

![Servicio con variantes en Ajustes](img/guide/es-settings-variants.webp)

![Servicio con motores en Ajustes](img/guide/es-settings-engines.webp)

Para guardar se pide la contraseña `DASH_SETTINGS_PASSWORD` del archivo `.env` (creada por `install.sh`), salvo con `DASH_SETTINGS_OPEN=1`. Sin ninguna de las dos, la pestaña se puede consultar, pero no guarda.

## 11. Referencia de configuración

`config.json` se combina con los valores por defecto: solo hacen falta las claves que cambias (los objetos se combinan clave a clave, las listas se sustituyen).

| Clave | Por defecto | Función |
|---|---|---|
| `lang` | `fr` | `fr`, `en` o `es` |
| `title` | `""` | nombre arriba a la izquierda y en la pestaña del navegador (vacío = nombre de la máquina) |
| `subtitle` | `""` | subtítulo bajo el nombre |
| `bind` | `127.0.0.1` | dirección de escucha (`0.0.0.0` para la red local) |
| `port` | `8095` | puerto HTTP |
| `data_dir` | `data/` junto al script | bench, último modelo, estado de las actualizaciones |
| `llama_swap.url` | `http://127.0.0.1:8080` | dirección de llama-swap; vacía = desactivado |
| `llama_swap.config` | `~/docker/llama-swap-config/config.yaml` | `config.yaml` leído para los detalles de los modelos |
| `llama_swap.container` | `llama-swap` | contenedor cuyos registros se leen como alternativa |
| `llama_swap.order` | `0` | posición de la casilla llama-swap en el bloque Servicios (0 = primera) |
| `llama_swap.dir` | `~/docker/llama-swap` | carpeta compose, para reiniciar llama-swap |
| `services` | `[]` | servicios Docker Compose (ver abajo) |
| `disks` | `["/"]` | rutas, o `{"path", "label"}` |
| `tabs` | llama-swap | pestañas integradas (ver abajo) |
| `aux_models` | `embed`, `bge`, `whisper`, `rerank`, `tts`, `higgs` | patrones de modelos auxiliares (sin botones) |
| `bench_prompt` | `""` | vacío = texto por defecto en el idioma elegido |
| `bench_max_tokens` | `2000` | longitud pedida |
| `bench_runs` | `2` | número de pasadas (la primera es de calentamiento) |
| `disk_scan.enabled` | `true` | análisis de la pestaña Discos cada noche |
| `disk_scan.hour` | `3` | hora del análisis (0-23) |
| `disk_scan.alert` | `85` | umbral de alerta de un volumen, en % |
| `disk_scan.top_dirs` | `["~"]` | carpetas cuyas subcarpetas se miden una a una |
| `disk_scan.model_dirs` | `[]` | carpetas de modelos: `{"path", "label", "orphans"}` (`orphans`: señalar los archivos no citados en ninguna parte, `true` por defecto) |
| `disk_scan.ref_files` | `[]` | archivos donde se citan los modelos, además de los encontrados automáticamente; sus líneas `image:` activas también conservan imágenes Docker (p. ej. un compose de referencia que se quiere guardar) |
| `disk_scan.min_mb` | `100` | tamaño mínimo de un archivo de modelo (MB) |
| `disk_scan.docker` | `true` | analizar Docker |

**Campos de un servicio**:

| Campo | Función |
|---|---|
| `id`, `name` | identificador único, nombre mostrado (obligatorios) |
| `dir` | carpeta del `docker-compose.yml` (obligatoria, `~` admitido) |
| `port` | puerto del enlace ↗ |
| `health` | URL que indica si el servicio está listo (código < 500; un JSON con `"loaded": false` cuenta como no listo) |
| `gpu` | `true`: el servicio participa en el modo exclusivo |
| `note` | texto secundario en la casilla |
| `start_timeout` | espera máxima del estado listo (300 s por defecto) |
| `compose_service`, `compose_profiles` | apuntar a un solo servicio de un proyecto que tiene varios; activar perfiles compose |
| `variants` | variantes: `id`, `name`, `compose_service`, `compose_profiles`, `port`, `health`, `note`, `ctx`, `vision`, `draft`, `bench_model`, `aide_row` |
| `engines` | motores: `id`, `name`, `profile`, y `service` o `model` |
| `bench_model` | modelo (del lado de llama-swap) medido por el botón Bench de la casilla |
| `includes` | servicios controlados junto con este (el modo exclusivo no los detiene entre sí) |
| `start_cmd`, `stop_cmd` | comandos de sustitución (lista de argumentos, o cadena ejecutada por `bash -lc` en `dir`) |
| `update_steps`, `update_note`, `update_repos`, `update_replace`, `build_env` | procedimiento de actualización propio (sección 6) |
| `update_hold` | servicios compose cuya etiqueta fijada solo se cambia a mano (por ejemplo tras sus propias pruebas): la pestaña Updates muestra la versión más reciente, pero sus comandos no los tocan |
| `web` | `false` si el servicio no tiene página web: sin botón «Abrir» (por defecto `true`) |

**Campos de una pestaña**: `id`, `name`, `port` y `path` (en el host del navegador) o una `url` completa, `external` (`true` = enlace a una nueva pestaña del navegador).

**Variables de entorno** (archivo `.env`, leído al arrancar):

| Variable | Función |
|---|---|
| `DASH_PASSWORD` | contraseña de toda la página (HTTP Basic, cualquier nombre de usuario) |
| `DASH_ALLOW_OPEN=1` | permite escuchar en la red sin `DASH_PASSWORD` |
| `DASH_SETTINGS_PASSWORD` | contraseña para guardar los Ajustes |
| `DASH_SETTINGS_OPEN=1` | guardar los Ajustes sin contraseña |
| `LLAMA_SWAP_KEY` | clave de API de llama-swap, si está activada |
| `DASH_CONFIG` | otra ruta para `config.json` |

## 12. Funcionamiento interno

```
Navegador ── HTTP ──► fabdash.py ──┬─► nvidia-smi        (GPU, procesos)
(index.html) 1 s / 4 s             ├─► /proc, /sys        (CPU, RAM, discos, temperaturas)
                                   ├─► llama-swap (HTTP)  (modelos, carga, registros)
                                   └─► docker compose     (servicios, actualizaciones)
Navegador ── iframe ──► aplicaciones integradas (directo, sin pasar por fabdash.py)
```

- Un único proceso Python, servidor HTTP multihilo, sin base de datos: el estado se lee bajo demanda y se guarda en caché unos segundos; el historial de las gráficas (300 muestras) se guarda en memoria.
- **Métricas**: una muestra por segundo, solo si una página pidió métricas en los últimos 30 segundos. GPU con `nvidia-smi --query-gpu`, procesos con `--query-compute-apps` (contenedor encontrado en `/proc/<pid>/cgroup`), CPU con `/proc/stat`, RAM con `/proc/meminfo`, velocidades con `/proc/diskstats` y `/proc/vmstat`.
- **llama-swap**: `/v1/models`, `/running`, `/upstream/<id>/health` (carga), `/api/models/unload` (descarga), `/logs`, `/v1/chat/completions` (bench); `config.yaml` se lee sin biblioteca YAML para obtener el archivo, el contexto, el reparto, visión y draft de cada modelo.
- **Servicios**: `docker compose ps --all --format json` en la carpeta (con `--profile` y el servicio objetivo cuando hace falta), `docker compose up -d` / `stop`, o los comandos de la configuración.
- **Acciones**: una a la vez (`409` si no), en un hilo; la página las sigue mediante `/api/state`.

**API** (JSON):

| Ruta | Función |
|---|---|
| `GET /api/state` | estado completo: nombre, idioma, acción en curso, registro, llama-swap, servicios (con variantes y motores), discos, pestañas |
| `GET /api/metrics?since=<t>` | última muestra, procesos GPU, historial desde `t` |
| `GET /api/updates`, `POST /api/updates/refresh` | estado de las actualizaciones |
| `GET /api/disks`, `POST /api/disks/scan` | espacio en disco, análisis a petición |
| `GET /api/config`, `POST /api/config` | leer, comprobar (`"check": true`) o guardar la configuración |
| `GET /api/compose-projects` | proyectos Docker Compose de la máquina |
| `GET /api/logs?src=<fuente>` | registros |
| `POST /api/load`, `/api/unload`, `/api/bench`, `/api/free` | modelos, bench, liberar las GPU |
| `POST /api/svc/start`, `/api/svc/stop` | servicios (`service`, y `engine` o `variant`) |
| `POST /api/cancel`, `/api/dismiss` | cancelar la acción, cerrar el error |

## 13. Seguridad

- Por defecto, escucha solo en `127.0.0.1`. Fuera del loopback, Fab-Dash se niega a arrancar sin `DASH_PASSWORD`, salvo con `DASH_ALLOW_OPEN=1` (página abierta en una red de confianza).
- La cuenta que ejecuta Fab-Dash pertenece al grupo `docker`, lo que equivale a un acceso root. Como un servicio puede declarar sus propios comandos, guardar los Ajustes exige `DASH_SETTINGS_PASSWORD` (espera creciente tras cada intento fallido).
- Peticiones POST: cabecera `X-Requested-With: fab-dash` obligatoria (protección CSRF), tamaño del cuerpo limitado (10 KB, 64 KB para la configuración), identificadores comprobados; ningún valor que venga del navegador llega nunca a un shell.
- Content-Security-Policy estricta en la página, sin recursos externos.
- Sin TLS: no expongas nunca Fab-Dash a Internet; para un acceso remoto, usa una VPN o un túnel.

## 14. Instalación, actualización, solución de problemas

**Instalación**:

```bash
git clone https://github.com/Vidub2001/Fab-Dash.git ~/fab-dash
cd ~/fab-dash
./install.sh
```

`install.sh` crea `config.json` (a partir de `config.example.json`), un `.env` con una contraseña aleatoria para los Ajustes (mostrada una sola vez) y el servicio systemd `fab-dash` con tu cuenta. Después abre <http://127.0.0.1:8095> y Ajustes para declarar tus servicios, discos y pestañas. Para abrir la página a tu red local: `"bind": "0.0.0.0"`, `DASH_PASSWORD` (o `DASH_ALLOW_OPEN=1`) y, si el cortafuegos está activo, `sudo ufw allow from 192.168.1.0/24 to any port 8095 proto tcp`.

**Actualización**: `git pull` y luego `sudo systemctl restart fab-dash`. Un cambio solo en `index.html` o `aide.md` basta con recargar la página.

**Solución de problemas**:

| Síntoma | Causa probable | Acción |
|---|---|---|
| «nvidia-smi no disponible» | `nvidia-smi` fuera del `PATH` del servicio, o controlador averiado | ejecutar `nvidia-smi` con la misma cuenta |
| «llama-swap inaccesible» | URL o clave incorrecta, contenedor detenido | `curl <url>/v1/models`; comprobar `LLAMA_SWAP_KEY` |
| Alerta «GPU vacías» | el contenedor perdió el acceso a la GPU (tras `systemctl daemon-reload` con el driver de cgroup `systemd` de Docker) | `docker compose up -d --force-recreate`; solución duradera: `"exec-opts": ["native.cgroupdriver=cgroupfs"]` en `/etc/docker/daemon.json` |
| Servicio «carpeta no encontrada» o «error de docker» | `dir` incorrecto, o `docker compose` falla | `docker compose ps` en la carpeta, con la misma cuenta |
| Pestaña integrada en blanco | la aplicación prohíbe los iframes | sección 5 |
| Ajustes: guardado desactivado | ni `DASH_SETTINGS_PASSWORD` ni `DASH_SETTINGS_OPEN` | añadir una de ellas a `.env` y luego `sudo systemctl restart fab-dash` |
| El servicio ya no arranca | configuración no válida (id duplicado, motor o variante incorrectos) | `journalctl -u fab-dash -n 20 --no-pager` |

**Controlador NVIDIA actualizado pero aún no cargado**: tras una actualización del controlador por apt, `nvidia-smi` responde «Driver/library version mismatch» hasta el próximo reinicio (el núcleo conserva el módulo antiguo). Fab-Dash lo muestra en el bloque Estado GPU con las dos versiones y propone reiniciar. Para tener el botón **Reiniciar la máquina** (propuesto solo en este caso), permita a su cuenta ejecutar `systemctl reboot` con sudo, sin contraseña y solo para este comando:

```bash
printf '%s\n' "$USER ALL=(root) NOPASSWD: /usr/bin/systemctl reboot" > /tmp/fab-dash-reboot
sudo visudo -cf /tmp/fab-dash-reboot && sudo install -m 0440 -o root -g root /tmp/fab-dash-reboot /etc/sudoers.d/fab-dash-reboot
sudo -l | grep reboot   # debe mostrar : (root) NOPASSWD: /usr/bin/systemctl reboot
```

Sin esta regla, el botón responde que el reinicio no está permitido y Fab-Dash da el comando `sudo reboot` para copiar. Para evitar que las actualizaciones automáticas cambien el controlador: `Unattended-Upgrade::Package-Blacklist { "nvidia-"; "libnvidia-"; };` en un archivo de `/etc/apt/apt.conf.d/`.

**Límites**: solo GPU NVIDIA y Linux; una acción a la vez; no está pensado para que varias personas controlen la máquina al mismo tiempo; los endpoints de la API de llama-swap usados son los de su documentación actual.
