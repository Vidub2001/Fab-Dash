## Primeros pasos

| Bloque | Para qué sirve | Conviene saber |
|---|---|---|
| **Estado GPU** | Ocupación de las tarjetas y botón **Liberar las GPU** | Descarga el modelo y detiene todos los servicios GPU |
| **Servicios** | Iniciar, detener y abrir tus servicios Docker Compose | Añádelos en ⚙ **Ajustes**; ahí se proponen los proyectos presentes en la máquina |
| **Tarjetas GPU y máquina** | Carga, VRAM, temperatura, potencia, CPU, RAM, discos, caudales | Curvas de 2 minutos, actualizadas cada segundo |
| **LLM · llama-swap** | Cargar, descargar y medir (**Bench**) los modelos de llama-swap | Deja la URL vacía en los Ajustes si no usas llama-swap |
| **Actualizaciones** | Actualizaciones de las imágenes Docker, una vez por semana | fab-dash muestra los comandos, nunca los ejecuta |

## Modo exclusivo

- Activado: cargar un modelo detiene primero los servicios GPU, e iniciar un servicio GPU descarga el modelo.
- Desactivado: no se detiene nada, te toca comprobar que hay VRAM suficiente.
- Un servicio cuenta como servicio GPU si la casilla **GPU (modo exclusivo)** está marcada en sus ajustes.

## Buenas prácticas

- Cada acción se confirma con un segundo clic (4 s para confirmar).
- Una sola acción a la vez; **Cancelar** la interrumpe.
- Los registros de cada servicio están en la pestaña **Registros**.
- Este texto es el archivo `aide.es.md`: crea un `aide.md` junto a `index.html` para escribir tu propia ayuda (se relee cada vez que se abre la pestaña).
