package android.content.pm;
import java.util.*;
public abstract class PackageManager {
  public static final class ResolveInfoFlags {}
  public abstract List<ResolveInfo> queryIntentActivities(android.content.Intent i, int flags);
  public List<ResolveInfo> queryIntentActivities(android.content.Intent i, ResolveInfoFlags f){ throw new RuntimeException("wrong overload"); }
  public abstract boolean resolves(android.content.Intent i);
  public abstract android.content.Intent getLaunchIntentForPackage(String packageName); }
