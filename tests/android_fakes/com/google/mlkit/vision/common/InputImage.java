package com.google.mlkit.vision.common;
public class InputImage { public String path;
  public static InputImage fromFilePath(android.content.Context c, android.net.Uri u) throws java.io.IOException {
    InputImage i = new InputImage(); i.path = u.toString(); return i; } }
