package org.emerger.helpers;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Parcelable;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Receives "Share" from Google Pay, PhonePe, the gallery... and opens EMerger as its OWN app.
 *
 * Without this, the share opened EMerger's main screen inside the UPI app's task: after saving,
 * switching to the UPI app showed EMerger again. This invisible screen copies the shared
 * screenshot into EMerger's cache, starts EMerger's main activity in EMerger's own task with the
 * file path, and closes at once, leaving the UPI app as it was.
 */
public class ShareActivity extends Activity {

    public static final String EXTRA_PATH = "org.emerger.SHARED_PATH";
    public static final String EXTRA_ERROR = "org.emerger.SHARED_ERROR";
    private static final long MAX_BYTES = 15L * 1024 * 1024;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Intent in = getIntent();
        Intent out = new Intent(Intent.ACTION_SEND);
        out.setClassName(getPackageName(), "org.kivy.android.PythonActivity");
        out.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (in != null) {
            String text = in.getStringExtra(Intent.EXTRA_TEXT);
            if (text != null) out.putExtra(Intent.EXTRA_TEXT, text.length() > 4000 ? text.substring(0, 4000) : text);
            Uri uri = streamUri(in);
            if (uri != null) {
                try {
                    out.putExtra(EXTRA_PATH, copy(uri).getAbsolutePath());
                } catch (TooBig e) {
                    out.putExtra(EXTRA_ERROR, "This file is too large to be a receipt screenshot.");
                } catch (Exception e) {
                    out.putExtra(EXTRA_ERROR, "Couldn't open the shared file.");
                }
            }
        }
        startActivity(out);
        finish();
        overridePendingTransition(0, 0);
    }

    @SuppressWarnings("deprecation")
    private static Uri streamUri(Intent in) {
        Parcelable p = in.getParcelableExtra(Intent.EXTRA_STREAM);
        if (p instanceof Uri) return (Uri) p;
        ClipData clip = in.getClipData();
        if (clip != null && clip.getItemCount() > 0) return clip.getItemAt(0).getUri();
        return null;
    }

    private static class TooBig extends Exception {
    }

    /**
     * Only content:// links served by another app. A file:// link, or a link to one of EMerger's
     * own providers, could make EMerger copy its own private files (its database, its profile
     * key) as if they were a receipt: refused.
     */
    private boolean foreignContent(Uri uri) {
        if (uri == null || !"content".equalsIgnoreCase(uri.getScheme())) return false;
        String authority = uri.getAuthority();
        if (authority == null || authority.isEmpty()) return false;
        String own = getPackageName();
        if (authority.startsWith(own + ".")) return false;
        try {
            android.content.pm.ProviderInfo info = getPackageManager().resolveContentProvider(authority, 0);
            if (info != null && own.equals(info.packageName)) return false;
        } catch (Exception e) {
            return false;
        }
        return true;
    }

    private File copy(Uri uri) throws Exception {
        if (!foreignContent(uri)) throw new Exception("not another app's file");
        File dir = new File(getCacheDir(), "shared");
        if (!dir.isDirectory() && !dir.mkdirs()) throw new Exception("no cache dir");
        File[] old = dir.listFiles();
        if (old != null) for (File f : old) f.delete();         // keep only the newest share
        File out = new File(dir, "receipt_" + System.currentTimeMillis() + ".img");
        InputStream is = getContentResolver().openInputStream(uri);
        if (is == null) throw new Exception("no stream");
        long total = 0;
        try (OutputStream os = new FileOutputStream(out)) {
            byte[] buf = new byte[65536];
            int n;
            while ((n = is.read(buf)) != -1) {
                total += n;
                if (total > MAX_BYTES) {
                    os.close();
                    out.delete();
                    throw new TooBig();
                }
                os.write(buf, 0, n);
            }
        } finally {
            is.close();
        }
        return out;
    }
}
