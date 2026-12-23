package org.emerger.helpers;
/** Stand-in: status and the answer are set by the test. */
public class BiometricGate {
  public interface Listener { void onResult(int code, String message); }
  public static int nextStatus = 0; public static int nextCode = 0; public static int shown = 0;
  public static int status(android.content.Context c){ return nextStatus; }
  public static void authenticate(android.content.Context a, String title, String sub, Listener l){ shown++; l.onResult(nextCode, "x"); }
}
