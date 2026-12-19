package org.emerger.helpers;
public class ReceiptOcr {
  public interface Callback { void onResult(String text, String layout, String error); }
  public static String nextText = "Paid to\nTest Shop\n₹10";
  public static String nextError = null;
  public static String nextLayout = "";
  public static String lastPath;
  public static void read(android.content.Context ctx, String path, Callback cb) {
    lastPath = path;
    if (nextError != null) cb.onResult("", "", nextError); else cb.onResult(nextText, nextLayout, "");  // never null (see app helper)
  }
}
