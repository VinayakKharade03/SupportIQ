/// Says when another screen is using the microphone or speaker.
class MicGuard {
  static int calls = 0;
  static bool chatRecording = false;
  static bool chatSpeaking = false;
  static bool get busy => calls > 0 || chatRecording || chatSpeaking;
}
