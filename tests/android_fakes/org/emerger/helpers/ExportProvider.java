package org.emerger.helpers;
public class ExportProvider {
  public static android.net.Uri uriFor(android.content.Context c, String path){ return android.net.Uri.parse("content://x.exports/" + new java.io.File(path).getName()); }
  public static String saveToDownloads(android.content.Context c, String path, String mime){ return new java.io.File(path).getName(); } }
