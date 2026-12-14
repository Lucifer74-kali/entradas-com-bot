package es.lucifer74.entradascom;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Datos guardados SOLO en el móvil (almacenamiento privado de la app, sin copias de seguridad). */
final class Prefs {
    /** Eventos de entradas.com en Valencia. */
    static final String HOME = "https://www.entradas.com/city/valencia-375/";

    /** Enlace «Comprar» de los avisos del bot: página del evento (o del artista) en www.entradas.com. */
    static final Pattern URL = Pattern.compile("https://www\\.entradas\\.com/(?:event|artist)/[^\\s<>\"']*");

    /** Solo cuentan los avisos del bot de entradas.com (los de EntradasRM, EntradasTeatro o EntradasRoig no). */
    static final Pattern FILTRO = Pattern.compile("entradas\\.com", Pattern.CASE_INSENSITIVE);

    static String buscarUrl(String s) {
        if (s == null) return null;
        Matcher m = URL.matcher(s);
        return m.find() ? m.group().replaceAll("[).,;]+$", "") : null;
    }

    static SharedPreferences get(Context c) {
        return c.getSharedPreferences("entradascom", Context.MODE_PRIVATE);
    }

    static String s(Context c, String k) { return get(c).getString(k, ""); }

    private Prefs() {}
}
