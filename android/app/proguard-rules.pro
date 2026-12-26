# Lille R8 rules (v1.0.46 lightweight pass). Library
# consumer rules ride with each AAR; these cover the
# reflection surfaces the consumer rules do not:
# WalletConnect's serialisation + JCE provider
# registration, Tink (security-crypto), AppAuth,
# Play services auth, WorkManager workers named in
# the manifest/code, and Kotlin metadata for
# reflection-based serialisers.

# WalletConnect + its crypto/serialisation stack.
-keep class com.walletconnect.** { *; }
-keep class org.bouncycastle.** { *; }
-keep class org.spongycastle.** { *; }
-keep class org.web3j.** { *; }
-keep class com.fasterxml.jackson.** { *; }
-keep class com.squareup.moshi.** { *; }
-keep class io.reactivex.** { *; }
-keep class org.koin.** { *; }
-keep class com.tinder.** { *; }

# Vault: security-crypto / Tink keysets are reflective.
-keep class androidx.security.crypto.** { *; }
-keep class com.google.crypto.tink.** { *; }

# Gmail OAuth via AppAuth; Drive sign-in via Play services.
-keep class net.openid.appauth.** { *; }
-keep class com.google.android.gms.** { *; }

# WorkManager instantiates workers by class name.
-keep class * extends androidx.work.ListenableWorker {
    <init>(android.content.Context,
           androidx.work.WorkerParameters);
}

# Kotlin metadata + coroutines debug machinery.
-keepattributes Signature, InnerClasses, EnclosingMethod
-keepattributes RuntimeVisibleAnnotations,
                RuntimeVisibleParameterAnnotations
-keep class kotlin.Metadata { *; }
-dontwarn org.bouncycastle.**
-dontwarn org.spongycastle.**
-dontwarn com.walletconnect.**
-dontwarn io.reactivex.**
-dontwarn org.koin.**
# Optional dependencies of kept libraries (Tink's
# KeysDownloader, Jackson's Java7 support, slf4j
# binding) are absent by design; R8 must not fail
# the build demanding them.
-dontwarn com.google.api.client.**
-dontwarn java.beans.**
-dontwarn org.joda.time.**
-dontwarn org.slf4j.**
-dontwarn com.google.crypto.tink.**
-dontwarn com.fasterxml.jackson.**

# (v1.0.47 R8 runtime audit) App enums are persisted by
# name and read back with valueOf (ToolClass.valueOf on
# stored task records): constant names must survive
# minification or old records stop parsing.
-keepclassmembers enum org.freeagent.app.** {
    public static **[] values();
    public static ** valueOf(java.lang.String);
}
-keep enum org.freeagent.app.** { *; }

# No @JavascriptInterface exists today (FluidSheetActivity
# bans it); pin the annotation surface so a future bridge
# cannot be silently renamed out from under the WebView.
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}

# Manifest-declared components are kept by the manifest
# merger's generated rules; receivers/services named in
# code (BootReceiver, TaskWorker's foreground service)
# get the same guarantee explicitly.
-keep class * extends android.content.BroadcastReceiver { *; }
-keep class * extends android.app.Service { *; }
