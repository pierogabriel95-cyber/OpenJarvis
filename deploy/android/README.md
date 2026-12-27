# Móvil Android como satélite de Jarvis

Convierte un móvil antiguo en sensores para Jarvis: batería, ubicación, voz,
avisos, linterna y fotos. No necesita root ni desbloquear el teléfono.
Pensado para un OPPO A9 2020 (CPH1941, Android 10).

## 1. Preparar el móvil

1. Si la batería está hinchada (tapa o pantalla levantada), no lo uses ni lo enchufes.
2. Instala Tailscale y entra con la misma cuenta que en el ordenador.
3. Instala **Termux**, **Termux:API** y **Termux:Boot**, las tres desde
   [F-Droid](https://f-droid.org/en/packages/com.termux/). Si mezclas orígenes no
   funcionan juntas, porque cada uno usa una firma distinta.
4. Abre Termux:Boot una vez para que Android le permita arrancar solo.
5. En Ajustes, para Tailscale y las tres apps de Termux: permite el inicio
   automático y quita la optimización de batería. ColorOS las cierra si no.
6. Da a Termux:API los permisos de cámara y ubicación.

## 2. Instalar el servidor

Copia `phone_server.py` e `install.sh` a la carpeta Descargas del móvil. En Termux:

```bash
termux-setup-storage
bash ~/storage/downloads/install.sh
~/.termux/boot/jarvis-phone &
```

## 3. Conectarlo a Jarvis

En el ordenador, crea `mcp-servers.json` junto a `config.toml` (en `~/.openjarvis`):

```json
[
  {
    "name": "movil",
    "url": "http://IP-DE-TAILSCALE-DEL-MOVIL:8765/mcp",
    "token": "EL-TOKEN-DEL-MOVIL"
  }
]
```

Y en `config.toml`:

```toml
[tools.mcp]
enabled = true
servers = "mcp-servers.json"
```

El token se ve en el móvil con `cat ~/jarvis-phone/env`. Es una contraseña: no la
pegues en chats ni la subas a git. Reinicia Jarvis y pregúntale por la batería del móvil.

## Seguridad

- Solo acepta conexiones de Tailscale y del propio móvil, y siempre con el token.
- Quien tenga el token puede hacer fotos y ver la ubicación. Para quitarle una
  herramienta a Jarvis, añade `"exclude_tools": ["phone_photo"]` en `mcp-servers.json`.
- No lee mensajes ni notificaciones, no envía SMS y no ejecuta comandos libres.

## Límites

- Las fotos se quedan en el móvil, en `Jarvis/fotos`. Jarvis recibe la ruta, no la
  imagen. Con Syncthing puedes copiar esa carpeta al ordenador.
- Jarvis busca las herramientas al arrancar. Si el móvil estaba apagado, reinícialo.
