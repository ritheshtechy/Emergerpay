package com.google.mlkit.vision.text;
public interface TextRecognizer extends java.io.Closeable {
  com.google.android.gms.tasks.Task<Text> process(com.google.mlkit.vision.common.InputImage image);
  void close(); }
