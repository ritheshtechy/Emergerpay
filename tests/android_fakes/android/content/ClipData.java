package android.content;
public class ClipData { public CharSequence label; public android.net.Uri uri;
  public int getItemCount(){ return uri == null ? 0 : 1; }
  public Item getItemAt(int i){ return new Item(uri); }
  public static class Item { android.net.Uri u; Item(android.net.Uri u){ this.u=u; } public android.net.Uri getUri(){ return u; } }
  public static ClipData newRawUri(CharSequence l, android.net.Uri u){ ClipData c=new ClipData(); c.label=l; c.uri=u; return c; } }
