// Lille engine inference JNI glue (v1.0.57).
// Compiled ONLY in the pinned native lane into
// liblille_engine_inference.so inside the per-ABI
// engine download pack — never vendored, never in
// the APK. Loads llama/whisper from the pack by
// dlopen/dlsym (engine_inference_core.h); generate /
// transcribe stay honest ENGINE_UNAVAILABLE /
// ENGINE_UNPROVEN until a checksum-verified model
// and Galaxy A12 inference proof exist.
#include <jni.h>
#include <string>
#include "engine_inference_core.h"

static std::string jstr(JNIEnv* env, jstring s) {
  if (!s) return "";
  const char* chars = env->GetStringUTFChars(s, nullptr);
  std::string out = chars ? chars : "";
  if (chars) env->ReleaseStringUTFChars(s, chars);
  return out;
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_freeagent_app_EngineInference_nativeInferenceVersion(
    JNIEnv* env, jobject /*thiz*/) {
  return env->NewStringUTF(
      "lille-engine-inference/1 "
      "llama=6db3c5787faacdde60a9701c62ee6f317bb6f673 "
      "whisper=c331e9ca30b539cb5104150cabd654b6d6cd011c");
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_freeagent_app_EngineInference_nativeInferenceStatus(
    JNIEnv* env, jobject /*thiz*/, jstring llama_path,
    jstring whisper_path, jboolean model_installed) {
  std::string line = lille_engine::inference_status(
      jstr(env, llama_path), jstr(env, whisper_path),
      model_installed == JNI_TRUE);
  return env->NewStringUTF(line.c_str());
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_freeagent_app_EngineInference_nativeGenerate(
    JNIEnv* env, jobject /*thiz*/, jstring llama_path,
    jstring whisper_path, jstring /*model_path*/,
    jstring /*prompt*/) {
  // No fake generation: symbol resolution only, until
  // A12 proof with a checksum-verified model.
  std::string line = lille_engine::inference_status(
      jstr(env, llama_path), jstr(env, whisper_path),
      false);
  return env->NewStringUTF(line.c_str());
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_freeagent_app_EngineInference_nativeTranscribe(
    JNIEnv* env, jobject /*thiz*/, jstring llama_path,
    jstring whisper_path, jstring /*model_path*/,
    jstring /*audio_path*/) {
  std::string line = lille_engine::inference_status(
      jstr(env, llama_path), jstr(env, whisper_path),
      false);
  return env->NewStringUTF(line.c_str());
}
