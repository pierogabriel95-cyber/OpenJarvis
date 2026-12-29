# Voz, móvil y Pilot

Tres funciones opcionales, adaptadas de
[Open Ultron](https://github.com/codeWithNitish01/OpenUltron) (Apache-2.0).
Necesitan `jarvis serve` en marcha y se ejecutan en la sesión del usuario, no como
servicio: un servicio de Windows no tiene micrófono ni escritorio.

```bash
uv sync --extra server --extra hands-free --extra phone --extra pilot
```

`uv sync` quita los extras que no se nombran: añade también los que ya uses.

## Hablar con Jarvis

En `~/.openjarvis/config.toml`:

```toml
[speech]
language = "es"
model = "base"                      # "small" acierta más y tarda más
tts_backend = "edge_tts"            # voz natural de Microsoft, en línea
voice_id = "es-ES-AlvaroNeural"     # o es-ES-ElviraNeural
wake_words = "jarvis"
```

```bash
jarvis voice enroll    # opcional: aprende tu voz con tres frases
jarvis voice listen
```

Di «Jarvis, ¿qué tiempo hace?». Tras cada respuesta escucha 8 segundos más sin
que repitas su nombre. «Para» o «gracias» terminan la conversación. Mientras habla,
el micrófono está apagado y no se le puede interrumpir.

**Qué sale del ordenador.** La palabra de activación y tu huella de voz se procesan
aquí. El texto de la petición va al modelo que tengas configurado y, con
`edge_tts`, el texto de la respuesta va a Microsoft. Si `backend` de `[speech]` es
un servicio en la nube, también recibe el audio de cada petición.

La huella de voz filtra la tele y a otras personas. No es una medida de seguridad:
una grabación tuya la supera, y los sonidos muy cortos se aceptan.

## Jarvis en el móvil

1. Instala [Tailscale](https://tailscale.com/download) en el ordenador y en el móvil,
   con la misma cuenta.
2. `jarvis auth create-key` y reinicia el servidor. Desde entonces todo pide clave.
   Si usas la variable `OPENJARVIS_API_KEY`, manda ella.
3. `jarvis phone pair` y escanea el código con la cámara.
4. En este ordenador, entra con `jarvis phone link`.

El código contiene la clave: no compartas una foto. `jarvis phone unpair` deja de
publicar el servidor. Para anular la clave de un móvil perdido, crea otra y reinicia.
El servidor sigue escuchando solo en `127.0.0.1` y no hace falta abrir puertos.

## Pilot

Maneja el ratón y el teclado en Windows. Está apagado hasta que lo actives:

```toml
[pilot]
enabled = true
blocked_windows = ""     # más palabras de títulos prohibidos, separadas por comas
```

```bash
jarvis pilot "abre la calculadora y suma 12 y 30"
```

Por voz: «Jarvis, modo piloto, abre la calculadora».

- Pulsa **Esc dos veces** o mueve el ratón para pararlo.
- Pide permiso con una ventana antes de enviar, comprar, borrar, instalar, aceptar o
  cerrar algo, y antes de abrir una web que no has nombrado.
- Nunca actúa en bancos, gestores de contraseñas, terminales ni avisos de Windows, ni
  escribe donde se pide una clave.
- Solo se puede iniciar en el propio ordenador. El servidor no lo ofrece, así que
  desde el móvil no se puede usar.
- Los nombres y textos de la ventana de delante se envían al modelo. Cierra antes lo
  que no quieras que lea.

Las reglas se basan en los nombres de los botones, y un botón con un nombre raro puede
escaparse. Quédate delante mientras trabaja.
