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

    @Override
    public void onReceive(Context ctx, Intent intent) {
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            reschedule(ctx);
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
