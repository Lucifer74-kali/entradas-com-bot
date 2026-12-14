package es.lucifer74.entradascom;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Lee las notificaciones de Telegram en el móvil. Cuando llega el aviso «NUEVO EVENTO en entradas.com» (o «¡VUELVE A
 * HABER ENTRADAS!») del bot de entradas.com, copia el enlace «Comprar» en la app y pone una notificación con el botón
 * «ENTRAR A COMPRAR». Al pulsarlo, la app abre el evento y, si la venta aún no ha abierto, espera a la hora de
 * apertura y entra sola hasta la elección de entradas. No se abre sola con cada evento nuevo (llegan muchos).
 * No guarda ningún otro mensaje.
 */
public class AvisoListener extends NotificationListenerService {
    static final String CANAL = "avisos";
    static final int ID_NOTIF = 76;
    static final Pattern AVISO = Pattern.compile("NUEVO EVENTO|VUELVE A HABER ENTRADAS|YA A LA VENTA",
            Pattern.CASE_INSENSITIVE);
    static final Pattern NOMBRE = Pattern.compile("🎫\\s*([^\\n]+)");
    static final Pattern CUANDO = Pattern.compile("📅\\s*([^\\n]+)");
    private static final long DUPLICADO_MS = 3 * 3600 * 1000L;

    /** Si Android desconecta el lector de avisos (ahorro de energía, actualización…), se vuelve a conectar. */
    @Override
    public void onListenerDisconnected() {
        super.onListenerDisconnected();
        try { requestRebind(new ComponentName(this, AvisoListener.class)); } catch (Exception ignored) { }
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (sbn == null || getPackageName().equals(sbn.getPackageName())) return;
        boolean telegram = sbn.getPackageName().contains("telegram") || sbn.getPackageName().contains("challegram");
        if (telegram) Prefs.get(this).edit().putLong("visto_ts", System.currentTimeMillis()).apply();
        String texto = textos(sbn.getNotification());
        String url = Prefs.buscarUrl(texto);
        if (!AVISO.matcher(texto).find() || !Prefs.FILTRO.matcher(texto).find() || url == null) return;

        Matcher n = NOMBRE.matcher(texto);
        String nombre = n.find() ? n.group(1).trim() : evento(url);
        Matcher c = CUANDO.matcher(texto);
        String cuando = c.find() ? c.group(1).trim() : "";
        long ahora = System.currentTimeMillis();
        if (url.equals(Prefs.s(this, "aviso_url")) && ahora - Prefs.get(this).getLong("aviso_ts", 0) < DUPLICADO_MS) return;

        Prefs.get(this).edit()
                .putString("aviso_url", url)
                .putString("aviso_evento", nombre)
                .putString("aviso_cuando", cuando)
                .putLong("aviso_ts", ahora)
                .putBoolean("aviso_usado", false)
                .putString("ultimo", url)
                .apply();
        notificar(this, url, nombre, cuando);
    }

    static Intent intentEntrar(Context c, String url) {
        return new Intent(c, BrowserActivity.class)
                .putExtra("url", url).putExtra("auto", true).putExtra("desdeAviso", true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
    }

    /** Junta todo el texto de la notificación (Telegram usa el estilo de mensajes). */
    private static String textos(Notification n) {
        if (n == null || n.extras == null) return "";
        Bundle e = n.extras;
        StringBuilder sb = new StringBuilder();
        for (String k : new String[]{Notification.EXTRA_TITLE, Notification.EXTRA_TEXT, Notification.EXTRA_BIG_TEXT}) {
            CharSequence c = e.getCharSequence(k);
            if (c != null) sb.append(c).append('\n');
        }
        CharSequence[] lineas = e.getCharSequenceArray(Notification.EXTRA_TEXT_LINES);
        if (lineas != null) for (CharSequence c : lineas) sb.append(c).append('\n');
        Parcelable[] msgs = e.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (msgs != null) for (Parcelable p : msgs) {
            if (p instanceof Bundle) {
                CharSequence c = ((Bundle) p).getCharSequence("text");
                if (c != null) sb.append(c).append('\n');
            }
        }
        return sb.toString();
    }

    /** Nombre del evento sacado del enlace (…/event/carlos-ares-roig-arena-21699011/ -> Carlos Ares Roig Arena). */
    static String evento(String url) {
        if (!url.contains("/event/") && !url.contains("/artist/")) return "Evento de entradas.com";
        String s = url.replaceAll("[?#].*$", "").replaceAll("^.*/(event|artist)/", "").replaceAll("/.*$", "")
                .replaceAll("-\\d+$", "");
        StringBuilder sb = new StringBuilder();
        for (String p : s.split("-")) {
            if (p.isEmpty()) continue;
            if (sb.length() > 0) sb.append(' ');
            sb.append(Character.toUpperCase(p.charAt(0))).append(p.substring(1));
        }
        return sb.length() == 0 ? "Evento de entradas.com" : sb.toString();
    }

    static void crearCanal(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationChannel ch = new NotificationChannel(CANAL, "Enlace de compra", NotificationManager.IMPORTANCE_HIGH);
        ch.setDescription("Aviso cuando EntradasCom recoge el enlace de un evento");
        ch.enableVibration(true);
        c.getSystemService(NotificationManager.class).createNotificationChannel(ch);
    }

    /** Notificación del aviso con el botón «ENTRAR A COMPRAR» (al tocarla también entra). */
    static void notificar(Context c, String url, String nombre, String cuando) {
        crearCanal(c);
        int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        PendingIntent piEntrar = PendingIntent.getActivity(c, 1, intentEntrar(c, url), fl);

        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CANAL) : new Notification.Builder(c);
        b.setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("🎟️ Enlace copiado en EntradasCom")
                .setContentText(nombre + (cuando.isEmpty() ? "" : " · " + cuando))
                .setContentIntent(piEntrar)
                .setAutoCancel(true)
                .setCategory(Notification.CATEGORY_EVENT)
                .addAction(new Notification.Action.Builder(null, "ENTRAR A COMPRAR", piEntrar).build());
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        try {
            c.getSystemService(NotificationManager.class).notify(ID_NOTIF, b.build());
        } catch (SecurityException ignored) { /* sin permiso de notificaciones: el enlace queda igualmente en la app */ }
    }
}
