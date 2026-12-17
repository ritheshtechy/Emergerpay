package android.os;
import java.util.*;
public class Bundle { public final Map<String,Object> m = new LinkedHashMap<>();
  public Set<String> keySet(){ return m.keySet(); }
  public Object get(String k){ return m.get(k); }
  public void putString(String k, String v){ m.put(k, v); }
  public void putInt(String k, int v){ m.put(k, Integer.valueOf(v)); } }
