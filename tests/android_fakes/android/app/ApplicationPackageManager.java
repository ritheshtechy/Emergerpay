package android.app;
import android.content.pm.*; import java.util.*;
public class ApplicationPackageManager extends PackageManager {
  public static List<String[]> installed = new ArrayList<>();   // {package, label, labelKind}
  public List<ResolveInfo> queryIntentActivities(android.content.Intent i, int flags){
    List<ResolveInfo> out = new ArrayList<>();
    for (String[] a : installed){ ResolveInfo r = new ResolveInfo(); r.activityInfo.packageName=a[0];
      r.label = "builder".equals(a[2]) ? new StringBuilder(a[1]) : a[1]; out.add(r); }
    return out; }
  public android.content.Intent getLaunchIntentForPackage(String p){
    for (String[] a : installed) if (a[0].equals(p)) { android.content.Intent i = new android.content.Intent("main"); i.setPackage(p); return i; }
    return null; }
  public boolean resolves(android.content.Intent i){
    if (i.pkg == null) return !installed.isEmpty();
    for (String[] a : installed) if (a[0].equals(i.pkg)) return true; return false; } }
