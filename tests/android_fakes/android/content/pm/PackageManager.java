package android.content.pm;
import java.util.*;
public abstract class PackageManager {
  public static final class ResolveInfoFlags {}
  public abstract List<ResolveInfo> queryIntentActivities(android.content.Intent i, int flags);
  public List<ResolveInfo> queryIntentActivities(android.content.Intent i, ResolveInfoFlags f){ throw new RuntimeException("wrong overload"); }
  public abstract boolean resolves(android.content.Intent i);
  public abstract android.content.Intent getLaunchIntentForPackage(String packageName);
  public static Map<String, String> providers = new HashMap<>();   // authority -> package
  public ProviderInfo resolveContentProvider(String authority, int flags){
    String pkg = providers.get(authority); if (pkg == null) return null;
    ProviderInfo i = new ProviderInfo(); i.packageName = pkg; return i; } }
