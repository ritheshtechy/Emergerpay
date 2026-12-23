package org.emerger.helpers;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import java.io.File;

/**
 * One-tap update: hands an APK EMerger downloaded (cache/updates/) to Android's installer.
 * Android shows its own "Install" button and installs only if the file is signed with the same
 * key as the installed EMerger.
 */
public class UpdateInstaller {
    public static final String STARTED = "started";
    public static final String NEED_PERMISSION = "need_permission";
    public static final String FAILED = "failed";

    /** Android 8+: has the person allowed EMerger to install apps? */
    public static boolean canInstall(Activity activity) {
        if (Build.VERSION.SDK_INT < 26) return true;
        return activity.getPackageManager().canRequestPackageInstalls();
    }

    /** Opens the "Install unknown apps" switch for EMerger. */
    public static void openPermission(Activity activity) {
        Intent i = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:" + activity.getPackageName()));
        activity.startActivity(i);
    }

    public static String install(Activity activity, String path) {
        try {
            File f = new File(path);
            File dir = new File(activity.getCacheDir(), "updates");
            if (!f.isFile() || !f.getCanonicalFile().getParentFile().equals(dir.getCanonicalFile())) {
                return FAILED;                      // only our own downloads
            }
            if (!canInstall(activity)) {
                openPermission(activity);
                return NEED_PERMISSION;
            }
            Uri uri = ExportProvider.uriFor(activity, path);
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return STARTED;
        } catch (Exception e) {
            return FAILED;
        }
    }
}
