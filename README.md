# Apollo Virtual Display for Linux

[Español](#español) · [English](#english) · [Hardware](#hardware) · [GPL-3.0-only](LICENSE)

Virtual display for **Apollo + Artemis / Moonlight** on KDE Plasma Wayland.
Pantalla virtual para **Apollo + Artemis / Moonlight** en KDE Plasma Wayland.

## Español

El complemento agrega **Desktop virtual (Linux)** al catálogo de Apollo. Al abrirlo desde el cliente crea una pantalla con la resolución y los Hz solicitados, usando una salida DisplayPort libre. No requiere un adaptador ficticio ni recompilar Apollo. Al salir intenta restaurar la disposición de KDE.

> [!WARNING]
> Durante la transmisión se apagan las pantallas físicas. El cliente ve tu sesión de escritorio actual, con sus ventanas y notificaciones. Guardá el trabajo antes de probar. Para transmitir el escritorio habitual seguí usando **Desktop**.

### Requisitos y alcance

- Apollo 0.4.8 nativo con captura KMS funcionando. Probá primero **Desktop**. El instalador espera `~/.config/sunshine/apps.json` versión 2 y `sunshine.conf` en el mismo directorio.
- Plasma 6 en Wayland, un monitor físico activo, un DisplayPort libre y un controlador que permita modificar el EDID temporalmente mediante DRM. Se necesita acceso de escritura a debugfs desde el servicio de sistema.
- Bash, Python 3.11 o posterior, systemd de sistema y de usuario, sudo y `kscreen-doctor`. El programa espera `/usr/bin/python3` y `/usr/bin/kscreen-doctor`.
- Una sesión a la vez. Salida SDR, incluso si el cliente pide HDR. Sin VRR. El generador acepta de 320 × 200 a 4095 × 4095 y de 24 a 240 Hz, con límite de reloj de 655,35 MHz. La GPU y el controlador pueden reducir ese rango. 4K a 120 Hz excede el límite.

### Instalación

1. Descargá el repositorio con **Code → Download ZIP** o clonalo. Abrí una terminal dentro de la carpeta extraída, en tu sesión de Plasma. Elegí una ruta permanente sin espacios. Apollo usará esa ruta en sus comandos.
2. Ejecutá los dos comandos siguientes. El segundo solo consulta el hardware. Si tu GPU o tus puertos difieren de los predeterminados, seguí [Adaptar a otra PC](#adaptar-a-otra-pc) antes de instalar.

   ```bash
   chmod +x instalar avd.py
   ./avd.py list
   ```

3. Con las transmisiones cerradas, revisá [sistema](sistema) y [drm.py](drm.py). Ejecutá como usuario normal.

   ```bash
   ./instalar
   ./avd.py check
   ```

4. Reiniciá Apollo desde la bandeja. Si lo usás como servicio de usuario ejecutá `systemctl --user restart apollo.service`. Actualizá la lista de aplicaciones en el cliente.
5. Abrí **Desktop virtual (Linux)** con un toque normal. Empezá por 1920 × 1080 a 60 FPS. Salí de la aplicación en el cliente, verificá que vuelvan los monitores y probá la resolución nativa del dispositivo. El complemento entiende tanto `59.940` como `59,940`.

### Adaptar a otra PC

`./avd.py list` muestra cada GPU DRM, su controlador, el nodo de renderizado si existe y los conectores. El asterisco indica un candidato desconectado y deshabilitado. La verificación de permisos y del EDID se realiza al instalar.

1. Buscá la tarjeta que controla el conector libre. Usá el nombre que muestra Linux, por ejemplo `card0` y `DP-2`. No uses el número de monitor de Apollo, el conector de una pantalla conectada ni el panel interno de una portátil.
2. Con una sola GPU `amdgpu` y `DP-1` o `DP-3` libre podés usar los valores predeterminados. Para cambiarlos, ejecutá `cp hardware.example.json hardware.json` y editá el archivo local como en [Hardware](#hardware).
3. En equipos híbridos elegí la tarjeta explícitamente. Compará el nodo de renderizado con `adapter_name` de Apollo si lo configuraste. Comprobá que Apollo pueda capturar esa GPU por KMS y codificar con ella. La numeración de las tarjetas puede cambiar tras reiniciar. Si hay dos GPU con el mismo controlador, `auto` se detiene.
4. En Apollo dejá la captura automática si el registro confirma KMS, o elegí `kms`. Dejá `output_name` vacío o en `0`. El complemento comprueba que la virtual sea la única salida activa antes de autorizar la transmisión. Esta selección afecta a todo el escritorio.
5. Ejecutá `./instalar` después de cada cambio en `hardware.json` y volvé a abrir Apollo. `./avd.py test` hace una prueba local de 1080p60 durante ocho segundos, con apagado temporal de pantallas. No comprueba la transmisión. Para volver a los valores predeterminados, mové el archivo local fuera del repositorio y repetí la instalación.

### Problemas y recuperación

| Síntoma | Qué comprobar |
| --- | --- |
| No aparece la aplicación | Verificá que Apollo haya recargado el catálogo. En Artemis abrí la entrada agregada con un toque normal. |
| No hay conector disponible | Revisá `./avd.py list`, el archivo local y la [comprobación de DRM](#hardware). No fuerces una salida ocupada. |
| Error al iniciar o pantalla negra | Probá Desktop, captura KMS, 1080p60 SDR y el registro de sesión. Si el escritorio habitual falla, resolvé primero la captura de Apollo. |
| Colores extraños | Desactivá HDR en el cliente. El video puede ser SDR de 10 bits. |
| No vuelven los monitores | Cerrá la aplicación en el cliente. Ejecutá `./avd.py stop` desde Plasma. Desde una consola de texto con Ctrl+Alt+F3, iniciá sesión con el mismo usuario y ejecutá `systemctl --user stop apollo-vdisplay-session.service`. Si el controlador quedó bloqueado, reiniciar elimina el EDID temporal. |

Para desinstalar, cerrá la transmisión, ejecutá `./instalar quitar` y reiniciá Apollo. El instalador conserva las otras aplicaciones y guarda una copia de `apps.json` antes de modificarlo. No borres la carpeta del proyecto antes de desinstalar.

## English

This add-on registers **Desktop virtual (Linux)** in Apollo. Launching it creates a temporary display on a spare DisplayPort at the resolution and refresh rate requested by the client. No dummy plug or custom Apollo build is required. On exit, it tries to restore the original KDE layout.

> [!WARNING]
> Physical displays turn off during streaming. The client sees your existing desktop session, including open windows and notifications. Save your work before testing. Use the regular **Desktop** entry for normal streaming.

### Requirements and limits

- Native Apollo 0.4.8 with working KMS capture. Test **Desktop** first. The installer expects a version 2 `~/.config/sunshine/apps.json` and `sunshine.conf` in the same directory.
- Plasma 6 on Wayland, one active physical display, a spare DisplayPort and a DRM driver that supports temporary EDID overrides. The system service needs write access to debugfs.
- Bash, Python 3.11 or later, system and user systemd, sudo and `kscreen-doctor`. The expected paths are `/usr/bin/python3` and `/usr/bin/kscreen-doctor`.
- One session at a time. SDR output even when the client requests HDR. No VRR. The generator accepts 320 × 200 through 4095 × 4095 at 24–240 Hz with a 655.35 MHz pixel clock ceiling. Actual modes depend on the driver and GPU. 4K at 120 Hz exceeds the limit.

### Installation

1. Clone this repository or use **Code → Download ZIP**. Open a terminal in the extracted directory from your Plasma session. Use a permanent path without spaces. Apollo will store it in the start and stop commands.
2. Run the following commands. The second command only reads hardware information. If the defaults do not match your GPU or ports, follow [Using another PC](#using-another-pc) first.

   ```bash
   chmod +x instalar avd.py
   ./avd.py list
   ```

3. Close any streams and review [sistema](sistema) and [drm.py](drm.py). Run as your normal desktop user.

   ```bash
   ./instalar
   ./avd.py check
   ```

4. Restart Apollo from the tray. If you run it as a user service, use `systemctl --user restart apollo.service`. Refresh the client app list.
5. Tap **Desktop virtual (Linux)** normally. Start at 1920 × 1080 and 60 FPS. Quit the app from the client, verify your monitors return, then try the client's native resolution. The add-on accepts both `59.940` and `59,940`.

### Using another PC

`./avd.py list` prints DRM cards, drivers, available render nodes and connectors. An asterisk marks a disconnected, disabled candidate. Installation checks permissions and EDID support.

1. Find the card that owns the spare port. Use the Linux names, for example `card0` and `DP-2`. Avoid Apollo monitor numbers, connected displays and internal laptop panels.
2. A single `amdgpu` card with a free `DP-1` or `DP-3` can use the defaults. Otherwise run `cp hardware.example.json hardware.json` and edit your local copy as shown in [Hardware](#hardware).
3. On hybrid systems, select the card explicitly. Compare its render node with Apollo's `adapter_name` if configured. Verify that Apollo can capture that GPU via KMS and encode on it. Card numbers may change across boots. If multiple cards share the selected driver, `auto` stops.
4. Leave capture on automatic if Apollo logs confirm KMS, or select `kms`. Leave `output_name` empty or set it to `0`. The add-on checks that only the virtual output remains active before allowing streaming. This affects the whole desktop.
5. After each change to `hardware.json`, rerun `./instalar` and restart Apollo. Use `./avd.py test` for an eight-second local 1080p60 test that temporarily disables physical displays. This does not test streaming. To restore defaults, move the local config outside the repository and reinstall.

### Troubleshooting and recovery

| Symptom | What to check |
| --- | --- |
| Missing app | Reload the Apollo catalog. In Artemis, tap the added entry normally. |
| No connector available | Review `./avd.py list`, your local config and the [DRM checks](#hardware). Never force an occupied output. |
| Launch error or black screen | Test Desktop, KMS, 1080p60 SDR and the session log. Fix normal Apollo capture first if Desktop fails. |
| Wrong colors | Disable HDR on the client. The video may be 10-bit SDR. |
| Monitors stay off | Quit the client app. Run `./avd.py stop` from Plasma. From a text console with Ctrl+Alt+F3, sign in as the same user and run `systemctl --user stop apollo-vdisplay-session.service`. If the driver is stuck, rebooting clears the temporary EDID. |

To uninstall, close the stream, run `./instalar quitar` and restart Apollo. The installer preserves other applications and backs up `apps.json` before modifying it. Keep the project directory until uninstall completes.

## Hardware

**ES** · Ejemplo para una GPU que controla dos DisplayPort. Reemplazá los valores según `./avd.py list`. El orden de `ports` define la preferencia. El servicio usa la copia de `hardware.json` instalada por sudo.
**EN** · Example for a GPU with two DisplayPorts. Replace the values with those from `./avd.py list`. The order of `ports` sets priority. The service uses the copy of `hardware.json` installed through sudo.

```json
{
  "driver": "amdgpu",
  "card": "card0",
  "ports": ["DP-2", "DP-4"]
}
```

| GPU / Driver | Español | English |
| --- | --- | --- |
| AMD · `amdgpu` | Probado en Plasma Wayland con KMS y HEVC por VAAPI a 120 Hz. | Tested on Plasma Wayland with KMS and VAAPI HEVC at 120 Hz. |
| Intel · `i915`, `xe` | Experimental. Elegí el controlador detectado y verificá KMS, VAAPI y EDID. Solo se simuló la selección de Intel. | Experimental. Match the reported driver and check KMS, VAAPI and EDID support. Intel selection was only simulated. |
| NVIDIA · `nvidia`, `nouveau` | Sin validar. Verificá los archivos DRM y probá primero Desktop. NVENC por sí solo no garantiza la creación de una salida. | Untested. Check the DRM files and test Desktop first. NVENC alone does not guarantee virtual output support. |
| HDMI, eDP, MST, X11, GNOME | Fuera del alcance actual. Solo se aceptan conectores externos `DP-1` a `DP-99` con KScreen en Wayland. | Outside current scope. Only external `DP-1` through `DP-99` connectors with KScreen on Wayland are accepted. |

**ES** · Comprobación de solo lectura para el ejemplo `card0-DP-2`. Para `card1-DP-3` usá `dri/1/DP-3`. Debe mostrar `disconnected`, `disabled` y `unspecified`. Si falta un archivo o hay un EDID forzado, elegí otra salida. No cambies los permisos de debugfs.
**EN** · Read-only checks for the example `card0-DP-2`. For `card1-DP-3` use `dri/1/DP-3`. Expect `disconnected`, `disabled` and `unspecified`. If a file is missing or an EDID is already forced, choose another output. Keep debugfs permissions intact.

```bash
cat /sys/class/drm/card0-DP-2/{status,enabled}
sudo cat /sys/kernel/debug/dri/0/DP-2/force
sudo wc -c /sys/kernel/debug/dri/0/DP-2/edid_override  # 0 bytes
```

## Privacidad y diagnóstico / Privacy and diagnostics

**ES** · El servicio de sistema se activa por socket y acepta solicitudes locales del usuario instalador. Cualquier proceso de ese usuario puede solicitar una pantalla. El servicio recibe cuatro números y genera el EDID. Usa un número de serie estable derivado del UUID del cliente. El supervisor detecta el cierre de Apollo y la pérdida del canal inicia la limpieza. Una caída del kernel o del servicio privilegiado puede requerir recuperación manual. KDE decide dónde colocar cada ventana.

**EN** · The socket-activated system service accepts local requests from the installing user. Any process running as that user can request a display. The service receives four numbers and builds the EDID. A stable serial number is derived from the client UUID. The supervisor watches Apollo and a closed channel triggers cleanup. A kernel or privileged service crash may require manual recovery. KDE controls individual window placement.

| Ruta / Path | Uso / Purpose |
| --- | --- |
| `/usr/local/lib/apollo-vdisplay/` | Servicio y configuración instalada / Service and installed config |
| `/etc/systemd/system/apollo-vdisplay*` | Unidades de systemd / systemd units |
| `/run/apollo-vdisplay.sock` | Socket local del usuario / User-restricted local socket |
| `~/.config/sunshine/apps.json.avd-*.bak` | Copia del catálogo / Catalog backup |
| `~/.local/state/apollo-vdisplay/` | Estado de recuperación y registro / Recovery state and log |

**ES** · No publiques registros completos, copias de configuración, UUID, números de serie, rutas personales ni credenciales.
**EN** · Keep full logs, config backups, UUIDs, serials, personal paths and credentials private.

```bash
tail -n 20 ~/.local/state/apollo-vdisplay/session.log
journalctl --user -b -u apollo-vdisplay-session.service -n 60 --no-pager
sudo journalctl -b -u 'apollo-vdisplay@*.service' -n 60 --no-pager
```

## Pruebas / Tests

```bash
python3 -B -m unittest discover -s tests -v
```

**ES** · Las pruebas simulan DRM y KScreen. Si `edid-decode` está disponible, también validan los modos generados.
**EN** · Tests simulate DRM and KScreen. When available, `edid-decode` also validates the generated modes.

## Créditos / Credits

Implementación independiente inspirada en el [PR #1477 de AdivonSlav](https://github.com/ClassicOldSong/Apollo/pull/1477).
Independent implementation inspired by [AdivonSlav’s PR #1477](https://github.com/ClassicOldSong/Apollo/pull/1477).

[Apollo prep commands](https://github.com/ClassicOldSong/Apollo/blob/v0.4.8/src/process.cpp) · [Apollo KMS](https://github.com/ClassicOldSong/Apollo/blob/v0.4.8/src/platform/linux/kmsgrab.cpp) · [Linux EDID](https://docs.kernel.org/admin-guide/edid.html) · [DRM debugfs](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/drm_debugfs.c)
