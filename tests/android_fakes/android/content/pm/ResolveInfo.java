package android.content.pm;
public class ResolveInfo { public ActivityInfo activityInfo = new ActivityInfo(); public CharSequence label;
  public CharSequence loadLabel(PackageManager pm){ return label; } }
