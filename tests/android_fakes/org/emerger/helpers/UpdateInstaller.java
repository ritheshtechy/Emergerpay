package org.emerger.helpers;
/** Stand-in: remembers the file and returns the answer set by the test. */
public class UpdateInstaller {
  public static String next = "started"; public static String lastPath = "";
  public static String install(Object a, String path){ lastPath = path; return next; }
}
