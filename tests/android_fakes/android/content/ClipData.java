package android.content;
public class ClipData { public CharSequence label; public android.net.Uri uri;
  public static ClipData newRawUri(CharSequence l, android.net.Uri u){ ClipData c=new ClipData(); c.label=l; c.uri=u; return c; } }
