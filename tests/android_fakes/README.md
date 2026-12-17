Stand-ins for the Android classes `emergerpay/platform/android.py` uses, with the
same names, inheritance and declared return types as the Android SDK (for example
`ResolveInfo.loadLabel` returns `CharSequence`, `Bundle.get` returns `Object`).
`tests/test_android_platform.py` compiles them and runs `android.py` through the real
pyjnius on a desktop JVM, so mistakes in how Python values cross to and from Java
(the cause of the Settings / Confirm crashes) show up in tests instead of on a phone.
