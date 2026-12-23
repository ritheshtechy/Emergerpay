package org.kivy.android;
import android.content.*; import android.content.pm.*; import java.io.File;
public class PythonActivity extends Context {
  public static PythonActivity mActivity = new PythonActivity();
  public Intent lastStarted; public int lastRequest = -1; public boolean inBackground;
  public android.view.Window window = new android.view.Window();
  public android.app.KeyguardManager keyguard = new android.app.KeyguardManager();
  public android.hardware.camera2.CameraManager cameras = new android.hardware.camera2.CameraManager();
  public String getPackageName(){ return "org.emerger.emergerpay"; }
  public PackageManager getPackageManager(){ return new android.app.ApplicationPackageManager(); }
  public File getFilesDir(){ return new File(System.getProperty("java.io.tmpdir"), "emp_files"); }
  public File getCacheDir(){ return new File(System.getProperty("java.io.tmpdir"), "emp_cache"); }
  public File getExternalFilesDir(String t){ return new File(System.getProperty("java.io.tmpdir"), "emp_ext"); }
  public void startActivityForResult(Intent i, int code){ lastStarted=i; lastRequest=code; }
  public void startActivity(Intent i){ lastStarted=i; }
  public ContentResolver getContentResolver(){ return new ContentResolver(); }
  public Object getSystemService(String n){ return "keyguard".equals(n) ? (Object) keyguard : (Object) cameras; }
  public android.view.Window getWindow(){ return window; }
  public android.view.WindowManager getWindowManager(){ return new android.view.WindowManager(){
    public android.view.Display getDefaultDisplay(){ return new android.view.Display(); } }; }
  public boolean moveTaskToBack(boolean b){ inBackground = true; return true; }
  public Intent intent = new Intent("android.intent.action.MAIN");
  public Intent getIntent(){ return intent; }
  public void setIntent(Intent i){ intent = i; } }
