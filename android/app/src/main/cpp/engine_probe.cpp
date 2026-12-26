// Lille engine JNI probe glue (v1.0.56).
// Compiled ONLY in the pinned native lane
// (.forgejo/workflows/native-lane.yml) into
// liblille_engine_probe.so inside the per-ABI engine
// download pack — never vendored, never in the APK.
// Version/self-test only: no inference, no model
// claim. Loading on the Galaxy A12 is phone-unproven.
#include <jni.h>
#include <cstdint>

extern "C" JNIEXPORT jstring JNICALL
Java_org_freeagent_app_EngineProbe_nativeVersion(
    JNIEnv* env, jobject /*thiz*/) {
  return env->NewStringUTF(
      "lille-engine-probe/1 "
      "llama=6db3c5787faacdde60a9701c62ee6f317bb6f673 "
      "whisper=c331e9ca30b539cb5104150cabd654b6d6cd011c");
}

extern "C" JNIEXPORT jint JNICALL
Java_org_freeagent_app_EngineProbe_nativeSelfTest(
    JNIEnv* /*env*/, jobject /*thiz*/) {
  // Deterministic arithmetic self-test: 0 = pass.
  volatile int32_t acc = 0;
  for (int32_t i = 1; i <= 100; ++i) acc += i;
  return acc == 5050 ? 0 : 1;
}
