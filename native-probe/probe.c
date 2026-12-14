/* Native-lane probe (v1.0.53): proves the pinned-NDK
 * Forgejo job can build a .so for both phone ABIs
 * inside the 10-minute hosted cap, before any real
 * llama.cpp/whisper.cpp source is pinned in. This
 * file is NOT in the APK. */
int lille_native_probe(void) { return 153; }
