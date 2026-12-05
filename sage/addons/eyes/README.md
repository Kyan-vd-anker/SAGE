# Eyes for Sage

A USB webcam on the Sage PC gives Sage awareness of the room. Off by default.

## What it does
- **Always (cheap, OpenCV only):** is anyone there, is it you, are you busy (sustained movement), did you pause or leave. About two frames a second.
- **Rarely (the local vision model, `SAGE_VISION_MODEL`):** one look when you start something, one at a natural pause (at most every 10 minutes), and whenever you ask "what do you see?". Never more than `SAGE_EYES_LOOKS_PER_HOUR` (default 6) an hour, never while you are chatting, never while quiet.
- **Speaks up** only about a problem it can see or an idea for a sketch, and asks at most one learning question per activity. It speaks through the speaker when only you are in the room, otherwise it sends a Telegram message.
- **Quiet mode:** say "I'm learning" (at least an hour) or "be quiet for 20 minutes". No comments, questions or looks until it ends; "you can talk again" ends it.
- **Guests:** with the camera on, a voice that is not yours gets "You're not Kyan, so I can only do limited things" (at most once a minute) and a plain answer with no tools and none of your projects, memories, files or calendar. This also applies when someone uses the wake word. A borderline voice score counts as you only when your face is the only face in view.

## Privacy
Everything runs on this computer. No frame is saved or sent anywhere; the newest frame lives in memory and is encoded in memory only for a vision look. What is stored: your face template (a small vector, like the voiceprint) and short text notes such as "Observed soldering for about 30 minutes". "Forget my face" deletes the template; "stop looking" turns the camera off.

## Setup
1. Plug in the webcam. Check it appears (`ls /dev/video*`); set `SAGE_CAMERA_INDEX` if it is not `0`.
2. Install OpenCV into Sage's environment: `~/.local/share/sage/venv/bin/pip install -r requirements-eyes.txt` (the venv is the one `scripts/setup-kali-runtime.sh` created).
3. In Sage's systemd override set `SAGE_EYES=1`, then restart Sage. The first start downloads two small face models (YuNet and SFace, a few MB) into `SAGE_EYES_MODELS` (default `data/eyes/`). If the PC is offline, copy `face_detection_yunet_2023mar.onnx` and `face_recognition_sface_2021dec.onnx` from https://github.com/opencv/opencv_zoo there by hand.
4. Sit alone in front of the camera and say "Sage, learn my face" (asks for approval; it takes about four seconds).
5. Check `GET /api/eyes/status` (camera, presence, activity, quiet until).

## Limits
- A desk webcam can spot big problems (a part the wrong way round, an obvious solder bridge, an iron left on); it cannot judge fine solder-joint quality unless it is mounted close over the bench.
- The vision model takes several seconds per look and can be wrong. Treat its comments as hints.
- Face matching depends on light and angle. If it does not know you, re-enrol in the light you usually work in.
- Not verified on real hardware yet: the camera, model download URLs, thresholds (`FACE_MIN` 0.363, motion 0.02) and the speed of the vision model on your GPU.
