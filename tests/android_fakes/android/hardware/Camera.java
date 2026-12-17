package android.hardware;
import java.util.*;
public class Camera {
  public static class CameraInfo { public int orientation = 90; }
  public static void getCameraInfo(int id, CameraInfo info){ info.orientation = 90; }
  public static class Parameters { public String flash = "off";
    public List<String> getSupportedFlashModes(){ return Arrays.asList("off", "torch"); }
    public void setFlashMode(String m){ flash = m; } }
  public Parameters params = new Parameters();
  public Parameters getParameters(){ return params; }
  public void setParameters(Parameters p){ params = p; } }
