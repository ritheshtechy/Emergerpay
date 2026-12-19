package android.app;
public class KeyguardManager { public boolean secure = true;
  public boolean isDeviceSecure(){ return secure; }
  public android.content.Intent createConfirmDeviceCredentialIntent(CharSequence t, CharSequence d){ return new android.content.Intent("confirm"); } }
