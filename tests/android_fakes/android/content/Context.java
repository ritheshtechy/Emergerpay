package android.content;
public abstract class Context { public static final String CAMERA_SERVICE="camera", KEYGUARD_SERVICE="keyguard";
  public abstract Object getSystemService(String name); }
