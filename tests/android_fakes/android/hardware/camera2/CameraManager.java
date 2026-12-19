package android.hardware.camera2;
public class CameraManager { public static boolean torch;
  public String[] getCameraIdList(){ return new String[]{"0"}; }
  public void setTorchMode(String id, boolean on){ torch = on; } }
