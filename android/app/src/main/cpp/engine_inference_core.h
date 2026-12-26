// Lille engine inference glue core (v1.0.57).
// dlopen/dlsym resolution of llama.cpp / whisper.cpp
// entry points from the per-ABI download pack — no
// link-time dependency, no vendored .so, no model in
// the APK. Missing library/symbol/model is honest
// ENGINE_UNAVAILABLE; a resolved symbol set is still
// ENGINE_UNPROVEN until Galaxy A12 inference proof.
// Host fake-.so tests include this header directly.
#pragma once
#include <dlfcn.h>
#include <string>
#include <vector>

namespace lille_engine {

inline const std::vector<std::string>& llama_symbols() {
  static const std::vector<std::string> s = {
      "llama_model_load_from_file",
      "llama_load_model_from_file",
      "llama_init_from_model",
      "llama_new_context_with_model",
      "llama_tokenize", "llama_decode"};
  return s;
}
inline const std::vector<std::string>& whisper_symbols() {
  static const std::vector<std::string> s = {
      "whisper_init_from_file", "whisper_full",
      "whisper_full_get_segment_text"};
  return s;
}

// Symbols actually present in the library at `path`
// (empty when the library cannot be loaded).
inline std::vector<std::string> present_symbols(
    const std::string& path,
    const std::vector<std::string>& wanted) {
  std::vector<std::string> found;
  if (path.empty()) return found;
  void* handle = dlopen(path.c_str(), RTLD_NOW | RTLD_LOCAL);
  if (!handle) return found;
  for (const auto& name : wanted) {
    dlerror();
    if (dlsym(handle, name.c_str())) found.push_back(name);
  }
  dlclose(handle);
  return found;
}

inline std::string join(const std::vector<std::string>& v) {
  std::string out;
  for (size_t i = 0; i < v.size(); ++i) {
    if (i) out += ",";
    out += v[i];
  }
  return out;
}

// Honest status line; never claims a local answer.
inline std::string inference_status(
    const std::string& llama_path,
    const std::string& whisper_path, bool model_installed) {
  auto llama = present_symbols(llama_path, llama_symbols());
  auto whisper =
      present_symbols(whisper_path, whisper_symbols());
  if (llama.empty() && whisper.empty()) {
    return "ENGINE_UNAVAILABLE: pack libraries loaded "
           "no llama/whisper symbols; no local model "
           "answer claimed.";
  }
  if (!model_installed) {
    return "ENGINE_UNAVAILABLE: inference glue resolved "
           "llama symbols [" + join(llama) +
           "] and whisper symbols [" + join(whisper) +
           "], but no checksum-verified model is "
           "installed; no local model answer claimed.";
  }
  return "ENGINE_UNPROVEN: inference glue resolved llama "
         "symbols [" + join(llama) +
         "] and whisper symbols [" + join(whisper) +
         "] with a model installed, but inference on "
         "the Galaxy A12 is phone-unproven; no local "
         "model answer claimed until that proof.";
}

}  // namespace lille_engine
