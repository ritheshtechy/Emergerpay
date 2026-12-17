package android.content;
import android.net.Uri; import android.os.*;
public class Intent implements Parcelable {
  public static final String ACTION_VIEW="android.intent.action.VIEW", ACTION_GET_CONTENT="g", ACTION_SEND="android.intent.action.SEND", EXTRA_STREAM="android.intent.extra.STREAM", EXTRA_TEXT="android.intent.extra.TEXT";
  public static final int FLAG_GRANT_READ_URI_PERMISSION=1, FLAG_ACTIVITY_NEW_TASK=0x10000000;
  public String action, pkg, type; public Uri data; public Bundle extras; public int flags; public Object chooserOf; public ClipData clip;
  public Object streamExtra;
  public Intent(){} public Intent(String a){ action=a; }
  public Intent setData(Uri u){ data=u; return this; }
  public Intent setPackage(String p){ pkg=p; return this; }
  public Intent setType(String t){ type=t; return this; }
  public Intent addFlags(int f){ flags|=f; return this; }
  public void setClipData(ClipData c){ clip=c; }
  public Intent putExtra(String k, android.os.Parcelable v){ streamExtra=v; return this; }
  public Intent putExtra(String k, String v){ if(extras==null) extras=new Bundle(); extras.putString(k,v); return this; }
  public Intent putExtra(String k, int v){ if(extras==null) extras=new Bundle(); extras.putInt(k,v); return this; }
  public ComponentName resolveActivity(android.content.pm.PackageManager pm){ return pm.resolves(this) ? new ComponentName() : null; }
  public static Intent createChooser(Intent target, CharSequence title){ Intent i=new Intent("chooser"); i.chooserOf=target; return i; }
  public String getStringExtra(String k){ return extras==null ? null : (String) (extras.get(k) instanceof String ? extras.get(k) : null); }
  public Bundle getExtras(){ return extras; }
  public Uri getData(){ return data; }
  public String getAction(){ return action; }
  public String getType(){ return type; }
  public <T extends android.os.Parcelable> T getParcelableExtra(String k){ return (T) streamExtra; }
  public ClipData getClipData(){ return clip; } }
