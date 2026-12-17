package com.google.android.gms.tasks;
public final class Tasks { public static <T> T await(Task<T> t) throws java.util.concurrent.ExecutionException, InterruptedException {
  return t.result; } }
