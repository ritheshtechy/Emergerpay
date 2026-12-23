package org.emerger.helpers;
import java.util.*;
public class Reminders { public static List<String> log = new ArrayList<>();
  public static void notifyNow(android.content.Context c, int id, String title, String body){ log.add("notify:"+id+":"+title); }
  public static void schedule(android.content.Context c, int id, long at, String title, String body){ log.add("schedule:"+id+":"+at); }
  public static void cancelAll(android.content.Context c){ log.add("cancelAll"); }
  public static void configureUpdateCheck(android.content.Context c, String url, String key, String title, String body){
    log.add("update:"+url+":"+title); } }
