package org.emerger.helpers;

import android.content.ContentProvider;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Build;
import android.os.ParcelFileDescriptor;
import android.provider.MediaStore;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Shares exported CSV/PDF files with other apps (WhatsApp, Gmail, Drive...).
 *
 * Since Android 7 a file:// link can't be handed to another app, and since
 * Android 11 other apps can't read this app's folders at all, so exports are
 * served through this read-only content provider. Only files directly inside
 * the app's "exports" folders are served.
 */
public class ExportProvider extends ContentProvider {

    public static String authority(Context ctx) {
        return ctx.getPackageName() + ".exports";
    }

    public static Uri uriFor(Context ctx, String path) {
        return new Uri.Builder().scheme("content").authority(authority(ctx))
                .appendPath(new File(path).getName()).build();
    }

    File resolve(Uri uri) throws FileNotFoundException {
        String name = uri.getLastPathSegment();
        if (name == null || name.contains("/") || name.startsWith(".")) throw new FileNotFoundException();
        Context ctx = getContext();
        File[] dirs = {new File(ctx.getExternalFilesDir(null), "exports"), new File(ctx.getFilesDir(), "exports"),
                       new File(ctx.getCacheDir(), "updates")};      // one-tap update APKs
        for (File d : dirs) {
            File f = new File(d, name);
            if (f.isFile()) return f;
        }
        throw new FileNotFoundException(name);
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        return ParcelFileDescriptor.open(resolve(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] args, String sort) {
        File f;
        try {
            f = resolve(uri);
        } catch (FileNotFoundException e) {
            return null;
        }
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{f.getName(), f.length()});
        return c;
    }

    @Override
    public String getType(Uri uri) {
        String n = uri.getLastPathSegment() == null ? "" : uri.getLastPathSegment().toLowerCase();
        if (n.endsWith(".pdf")) return "application/pdf";
        if (n.endsWith(".csv")) return "text/csv";
        if (n.endsWith(".txt")) return "text/plain";
        if (n.endsWith(".apk")) return "application/vnd.android.package-archive";
        return "application/octet-stream";
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String s, String[] a) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues v, String s, String[] a) {
        throw new UnsupportedOperationException();
    }

    /** Copy a file into the public Downloads folder (Android 10+). Returns its name, or null. */
    public static String saveToDownloads(Context ctx, String path, String mime) {
        if (Build.VERSION.SDK_INT < 29) return null;
        File src = new File(path);
        ContentResolver cr = ctx.getContentResolver();
        ContentValues v = new ContentValues();
        v.put(MediaStore.MediaColumns.DISPLAY_NAME, src.getName());
        v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        v.put(MediaStore.MediaColumns.RELATIVE_PATH, "Download/EMerger");
        Uri dest = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
        if (dest == null) return null;
        try (InputStream in = new FileInputStream(src); OutputStream out = cr.openOutputStream(dest)) {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return src.getName();
        } catch (Exception e) {
            cr.delete(dest, null, null);
            return null;
        }
    }
}
