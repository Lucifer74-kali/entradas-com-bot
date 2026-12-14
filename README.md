# Bot de Telegram: eventos de entradas.com en Castellón y Valencia («EntradasCom Lucifer»)

Funciona como los bots del Roig Arena y del Teatre Principal (repositorios `roig-arena-bot` y `entradas-teatro-bot`),
pero para **todos los eventos de entradas.com en las provincias de Castellón y Valencia** (conciertos, teatro,
musicales, deportes, ópera…).

## Qué avisos recibes

| Aviso | Cuándo llega |
|---|---|
| 🆕 NUEVO EVENTO en entradas.com | Aparece un evento nuevo en Castellón o Valencia (con todas sus fechas y el enlace **Comprar**) |
| ❌ Evento cancelado | entradas.com marca una fecha como cancelada |
| 🔄 Información actualizada | Cambia la lista de próximos eventos (fecha nueva, fecha quitada de la web, cambio de hora o de recinto, cambio de estado): te manda lo que ha cambiado y la lista completa |

El bot mira entradas.com **cada 2 minutos**, las 24 horas, en GitHub Actions (workflow *Vigilar eventos de entradas.com…*).
La primera vez manda la lista de los próximos eventos y no repite lo que ya estaba publicado.
Es **privado**: solo te escribe a ti (chat_id 854134820), aunque otra persona encuentre el bot.

### Por qué no hay aviso «1 hora antes»

entradas.com solo dice la hora de apertura de la venta dentro de la página de cada evento
(«La venta para … empieza el 17/12/2026 a las 12:00»), y esas páginas están protegidas contra robots. El bot no las
lee: usa solo la **API pública de búsqueda de Eventim** (la empresa de entradas.com), que da los eventos, sus fechas,
recintos, estado y enlaces, pero no la hora de venta. La hora la lee la **app EntradasCom** cuando abres el enlace,
igual que un navegador normal.

Las ciudades se descubren solas: cada 30 minutos el bot mira en qué ciudades hay eventos en entradas.com y vigila
las que tienen código postal de Castellón (12…) o Valencia (46…). Para vigilar otras provincias, pon la variable
`PROVINCIAS` (por ejemplo `12,46,03` para añadir Alicante).

## Puesta en marcha (una sola vez)

1. En Telegram, abre **@BotFather**, escribe `/newbot`, ponle de nombre `EntradasCom Lucifer` y un usuario
   que acabe en `bot`. Copia el **token** que te da.
2. Abre tu bot nuevo y pulsa **Iniciar**.
3. En este repositorio de GitHub: **Settings → Secrets and variables → Actions → New repository secret**
   - Nombre: `TELEGRAM_BOT_TOKEN` · Valor: el token de BotFather.
4. Pestaña **Actions → Vigilar eventos de entradas.com… → Run workflow**. En un par de minutos llega la lista de
   bienvenida.

## Apps EntradasCom (Android y Windows)

- **Android:** https://github.com/Lucifer74-kali/entradas-com-bot/releases/download/apk/EntradasCom.apk
- **Windows:** https://github.com/Lucifer74-kali/entradas-com-bot/releases/download/windows/EntradasCom.exe

Recogen solas el enlace del aviso «NUEVO EVENTO» (en el móvil, leyendo la notificación de Telegram; en el PC,
vigilando el chat del bot en una ventana de Telegram Web dentro de la app) y te avisan: en el móvil con una
notificación con el botón **ENTRAR A COMPRAR**, y en el PC con un aviso junto al reloj. **No se abren solas** con cada
evento nuevo, porque llegan muchos (hay eventos con decenas de fechas).

Al pulsar **ENTRAR A COMPRAR**, la app abre el evento y:

- Si la venta **aún no ha abierto**, lee la hora de apertura de la página («La venta abre el 17/12 a las 12:00,
  faltan 2 d 13 h»), espera **sin recargar** y, a esa hora, recarga (como mucho cada 5 s) hasta que salen las entradas.
- Si ya está a la venta, se para en la **elección de entradas** (categorías y cantidad, o plano de butacas), con
  pitido y vibración.
- Si hay sala de espera, espera sin tocar nada; si está agotado, recarga cada 15 s por si se liberan entradas.

La categoría, la cantidad y el pago los haces tú. Inicia sesión una vez en entradas.com desde la app (botón
«Abrir entradas.com» → Mi cuenta) y queda guardada para pagar más rápido.

Las apps solo hacen caso a los avisos que dicen «entradas.com», así que no se confunden con EntradasRM,
EntradasTeatro o EntradasRoig aunque las tengas instaladas a la vez.

Para probarlas: **Actions → Reenviar aviso o resumen → Run workflow → reenviar**.

## En tu PC (opcional)

```bash
pip install requests
export TELEGRAM_BOT_TOKEN="123456789:AAH..."
python entradascom_bot.py --test        # mensaje de prueba
python entradascom_bot.py --status      # lista de los próximos eventos
python entradascom_bot.py --dry-run     # muestra los avisos sin enviarlos
python entradascom_bot.py --loop 120    # vigila cada 2 minutos
```

## Límites conocidos

- Sin aviso 1 hora antes de la venta (ver arriba): la hora la lee la app al abrir el evento.
- La API de Eventim no dice si un evento está agotado; eso lo ve la app al abrirlo.
- Si entradas.com cambia el diseño de la página del evento, puede que haya que ajustar `auto.js`.
- `municipios.txt` (lista del INE, vía codeforspain) solo se usa para las ciudades cuyos eventos no traen código postal.
