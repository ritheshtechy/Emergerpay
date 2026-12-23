package org.emerger.helpers;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.Context;
import android.content.pm.PackageManager;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.hardware.fingerprint.FingerprintManager;
import android.os.Build;
import android.os.CancellationSignal;

/**
 * Fingerprint lock for EMerger: the system fingerprint prompt (BiometricPrompt, Android 9+).
 *
 * When the fingerprint is not recognised, the person can use their phone's own screen lock
 * (PIN, pattern or password) from the same prompt (Android 10+), so they are never locked out.
 * Android 9 has no such button: there the prompt offers "Use phone lock", which the app opens
 * as the phone's confirm-credential screen.
 */
public class BiometricGate {

    public interface Listener {
        /** code: 0 = unlocked, 1 = cancelled, 2 = "use phone lock" chosen (Android 9), 3 = error. */
        void onResult(int code, String message);
    }

    public static final int STATUS_OK = 0, STATUS_NONE_ENROLLED = 1, STATUS_NO_HARDWARE = 2,
            STATUS_UNSUPPORTED = 3, STATUS_NO_SCREEN_LOCK = 4;

    /** Can this phone unlock EMerger with a fingerprint right now? One of the STATUS_ values. */
    @SuppressWarnings("deprecation")
    public static int status(Context ctx) {
        if (Build.VERSION.SDK_INT < 28) return STATUS_UNSUPPORTED;
        KeyguardManager km = (KeyguardManager) ctx.getSystemService(Context.KEYGUARD_SERVICE);
        if (km == null || !km.isDeviceSecure()) return STATUS_NO_SCREEN_LOCK;
        if (Build.VERSION.SDK_INT >= 29) {
            BiometricManager bm = (BiometricManager) ctx.getSystemService(Context.BIOMETRIC_SERVICE);
            if (bm == null) return STATUS_NO_HARDWARE;
            int r = Build.VERSION.SDK_INT >= 30
                    ? bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_WEAK)
                    : bm.canAuthenticate();
            if (r == BiometricManager.BIOMETRIC_SUCCESS) return STATUS_OK;
            if (r == BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED) return STATUS_NONE_ENROLLED;
            return STATUS_NO_HARDWARE;
        }
        if (!ctx.getPackageManager().hasSystemFeature(PackageManager.FEATURE_FINGERPRINT)) return STATUS_NO_HARDWARE;
        FingerprintManager fm = (FingerprintManager) ctx.getSystemService(Context.FINGERPRINT_SERVICE);
        if (fm == null || !fm.isHardwareDetected()) return STATUS_NO_HARDWARE;
        return fm.hasEnrolledFingerprints() ? STATUS_OK : STATUS_NONE_ENROLLED;
    }

    /** Show the fingerprint prompt. The listener is called on the main thread. */
    @SuppressWarnings("deprecation")
    public static void authenticate(final Activity activity, final String title, final String subtitle,
                                    final Listener listener) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (Build.VERSION.SDK_INT < 28) {
                    listener.onResult(3, "unsupported");
                    return;
                }
                BiometricPrompt.Builder b = new BiometricPrompt.Builder(activity).setTitle(title);
                if (subtitle != null && subtitle.length() > 0) b.setSubtitle(subtitle);
                if (Build.VERSION.SDK_INT >= 30) {
                    b.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK
                            | BiometricManager.Authenticators.DEVICE_CREDENTIAL);
                } else if (Build.VERSION.SDK_INT == 29) {
                    b.setDeviceCredentialAllowed(true);
                } else {
                    b.setNegativeButton("Use phone lock", activity.getMainExecutor(),
                            new android.content.DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(android.content.DialogInterface d, int which) {
                                    listener.onResult(2, "phone lock");
                                }
                            });
                }
                try {
                    b.build().authenticate(new CancellationSignal(), activity.getMainExecutor(),
                            new BiometricPrompt.AuthenticationCallback() {
                                @Override
                                public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult r) {
                                    listener.onResult(0, "ok");
                                }

                                @Override
                                public void onAuthenticationError(int code, CharSequence msg) {
                                    boolean cancelled = code == BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED
                                            || code == BiometricPrompt.BIOMETRIC_ERROR_CANCELED;
                                    listener.onResult(cancelled ? 1 : 3, msg == null ? "" : msg.toString());
                                }
                            });
                } catch (Exception e) {
                    listener.onResult(3, String.valueOf(e.getMessage()));
                }
            }
        });
    }
}
