package com.google.mlkit.vision.text;
public class TextRecognition { public static String nextText = "Paid to\nTest Shop\n₹10";
  public static boolean closed;
  public static TextRecognizer getClient(TextRecognizerOptionsInterface o){
    return new TextRecognizer(){
      public com.google.android.gms.tasks.Task<Text> process(com.google.mlkit.vision.common.InputImage i){
        return new com.google.android.gms.tasks.Task<Text>(new Text(nextText)); }
      public void close(){ closed = true; } }; } }
