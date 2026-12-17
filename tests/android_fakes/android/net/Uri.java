package android.net;
public class Uri implements android.os.Parcelable {
  public final String s; Uri(String s){this.s=s;}
  public static Uri parse(String s){ return new Uri(s); }
  public static Uri fromFile(java.io.File f){ return new Uri("file://"+f.getPath()); }
  public String toString(){ return s; } }
