package android.net;
public class Uri implements android.os.Parcelable {
  public final String s; Uri(String s){this.s=s;}
  public static Uri parse(String s){ return new Uri(s); }
  public static Uri fromFile(java.io.File f){ return new Uri("file://"+f.getPath()); }
  public String getScheme(){ int i = s.indexOf(':'); return i < 0 ? null : s.substring(0, i); }
  public String getAuthority(){ if (!s.contains("://")) return null; String r = s.substring(s.indexOf("://") + 3);
    int j = r.indexOf('/'); return j < 0 ? r : r.substring(0, j); }
  public String toString(){ return s; } }
