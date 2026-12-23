package org.emerger.helpers;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Notifications that fire while the app is closed (daily "tag your spends"
 * reminder, "did your payment go through?" re-asks).
 *
 * Python schedules them through AlarmManager; this receiver posts them. The
 * schedule is also kept in SharedPreferences so it survives a reboot.
 */
public class Reminders extends BroadcastReceiver {
    static final String CHANNEL = "reminders";
    static final String PREFS = "emp_reminders";
    static final String ACTION_FIRE = "org.emerger.helpers.REMINDER";
    // Background "is there a new version?" check (0.0.6): every 12 hours, even with the app closed.
    static final String ACTION_UPDATE_CHECK = "org.emerger.helpers.UPDATE_CHECK";
    static final String UPDATE_PREFS = "emp_update_check";
    static final long UPDATE_EVERY = 12L * 3600 * 1000;
    static final int UPDATE_NOTIFICATION_ID = 20;
    static final int UPDATE_ALARM_ID = 900000;

    @Override
    public void onReceive(Context ctx, Intent intent) {
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            reschedule(ctx);
            armUpdateCheck(ctx, System.currentTimeMillis() + 15 * 60_000L);
            return;
        }
        if (ACTION_UPDATE_CHECK.equals(action)) {
            final PendingResult done = goAsync();
            final Context app = ctx.getApplicationContext();
            new Thread(new Runnable() {
                @Override
                public void run() {
                    try {
                        checkForUpdate(app);
                    } finally {
                        armUpdateCheck(app, System.currentTimeMillis() + UPDATE_EVERY);
                        done.finish();
                    }
                }
            }).start();
            return;
        }
        int id = intent.getIntExtra("id", 0);
        notifyNow(ctx, id, intent.getStringExtra("title"), intent.getStringExtra("body"));
        forget(ctx, id);
    }

    static void ensureChannel(Context ctx) {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm.getNotificationChannel(CHANNEL) == null) {
                NotificationChannel ch = new NotificationChannel(CHANNEL, "Reminders",
                        NotificationManager.IMPORTANCE_DEFAULT);
                ch.setDescription("Uncategorized payments and payments waiting for a status");
                nm.createNotificationChannel(ch);
            }
        }
    }

    /** Post a notification now. Tapping it opens the app. */
    public static void notifyNow(Context ctx, int id, String title, String body) {
        ensureChannel(ctx);
        Intent open = ctx.getPackageManager().getLaunchIntentForPackage(ctx.getPackageName());
        PendingIntent pi = null;
        if (open != null) {
            open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            pi = PendingIntent.getActivity(ctx, id, open,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        }
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(ctx, CHANNEL) : new Notification.Builder(ctx);
        b.setSmallIcon(ctx.getApplicationInfo().icon)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setAutoCancel(true)
                // Amounts and payee names stay hidden on a secured lock screen.
                .setVisibility(Notification.VISIBILITY_PRIVATE);
        Notification.Builder pub = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(ctx, CHANNEL) : new Notification.Builder(ctx);
        pub.setSmallIcon(ctx.getApplicationInfo().icon)
                .setContentTitle("EMerger")
                .setContentText("You have a reminder");
        b.setPublicVersion(pub.build());
        if (pi != null) b.setContentIntent(pi);
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        try {
            nm.notify(id, b.build());
        } catch (SecurityException e) {
            // POST_NOTIFICATIONS not granted (Android 13+): nothing to show.
        }
    }

    static PendingIntent alarmIntent(Context ctx, int id, String title, String body) {
        Intent i = new Intent(ctx, Reminders.class).setAction(ACTION_FIRE)
                .putExtra("id", id).putExtra("title", title).putExtra("body", body);
        return PendingIntent.getBroadcast(ctx, id, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    /** Schedule (or replace) reminder ``id`` at ``atMillis`` (wall clock, ms). */
    public static void schedule(Context ctx, int id, long atMillis, String title, String body) {
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        // Inexact but Doze-safe; needs no exact-alarm permission.
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, alarmIntent(ctx, id, title, body));
        try {
            SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
            JSONObject o = new JSONObject().put("at", atMillis).put("title", title).put("body", body);
            p.edit().putString(String.valueOf(id), o.toString()).apply();
        } catch (Exception ignored) {
        }
    }

    /** Cancel every scheduled reminder (Python then schedules the current set). */
    public static void cancelAll(Context ctx) {
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        for (String key : p.getAll().keySet()) {
            int id = Integer.parseInt(key);
            am.cancel(alarmIntent(ctx, id, "", ""));
        }
        p.edit().clear().apply();
    }

    static void forget(Context ctx, int id) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().remove(String.valueOf(id)).apply();
    }

    // ------------------------------------------------------------ update check
    /** Python (on each app start) stores where to look and the notification text, in the app's language. */
    public static void configureUpdateCheck(Context ctx, String url, String key, String titleTemplate, String body) {
        ctx.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE).edit()
                .putString("url", url).putString("key", key)
                .putString("title", titleTemplate).putString("body", body).apply();
        armUpdateCheck(ctx, System.currentTimeMillis() + UPDATE_EVERY);
    }

    static void armUpdateCheck(Context ctx, long atMillis) {
        SharedPreferences p = ctx.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE);
        if (p.getString("url", "").isEmpty()) return;
        Intent i = new Intent(ctx, Reminders.class).setAction(ACTION_UPDATE_CHECK);
        PendingIntent pi = PendingIntent.getBroadcast(ctx, UPDATE_ALARM_ID, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pi);
    }

    /** Newer than the installed version? "0.0.10" > "0.0.9". */
    static boolean newer(String latest, String current) {
        String[] a = latest.split("\\."), b = current.split("\\.");
        for (int k = 0; k < Math.max(a.length, b.length); k++) {
            int x = k < a.length ? Integer.parseInt(a[k].replaceAll("[^0-9]", "0")) : 0;
            int y = k < b.length ? Integer.parseInt(b[k].replaceAll("[^0-9]", "0")) : 0;
            if (x != y) return x > y;
        }
        return false;
    }

    static void checkForUpdate(Context ctx) {
        SharedPreferences p = ctx.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE);
        String base = p.getString("url", "");
        if (!base.startsWith("https://")) return;
        java.net.HttpURLConnection c = null;
        try {
            c = (java.net.HttpURLConnection) new java.net.URL(
                    base + "/rest/v1/app_release?select=latest_version").openConnection();
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.setInstanceFollowRedirects(false);
            String key = p.getString("key", "");
            c.setRequestProperty("apikey", key);
            if (key.split("\\.").length == 3) c.setRequestProperty("Authorization", "Bearer " + key);
            c.setRequestProperty("Accept", "application/json");
            if (c.getResponseCode() != 200) return;
            StringBuilder sb = new StringBuilder();
            try (java.io.BufferedReader r = new java.io.BufferedReader(
                    new java.io.InputStreamReader(c.getInputStream(), "UTF-8"))) {
                String line;
                while ((line = r.readLine()) != null && sb.length() < 10_000) sb.append(line);
            }
            JSONArray rows = new JSONArray(sb.toString());
            if (rows.length() == 0) return;
            String latest = rows.getJSONObject(0).optString("latest_version", "");
            if (!latest.matches("\\d+\\.\\d+\\.\\d+")) return;
            String current = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0).versionName;
            if (current == null || !newer(latest, current)) return;
            if (latest.equals(p.getString("notified", ""))) return;          // once per version
            String title = p.getString("title", "EMerger {version} is ready").replace("{version}", latest);
            notifyNow(ctx, UPDATE_NOTIFICATION_ID, title, p.getString("body", "Tap to update."));
            p.edit().putString("notified", latest).apply();
        } catch (Exception ignored) {
            // offline or Supabase unreachable: try again next time
        } finally {
            if (c != null) c.disconnect();
        }
    }

    static void reschedule(Context ctx) {
        SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        long now = System.currentTimeMillis();
        for (java.util.Map.Entry<String, ?> e : p.getAll().entrySet()) {
            try {
                JSONObject o = new JSONObject((String) e.getValue());
                long at = Math.max(o.getLong("at"), now + 60_000);
                schedule(ctx, Integer.parseInt(e.getKey()), at, o.getString("title"), o.getString("body"));
            } catch (Exception ignored) {
            }
        }
    }
}
