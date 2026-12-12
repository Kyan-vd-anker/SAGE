import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip() if (ROOT / 'VERSION').exists() else 'development'
DATA = Path(os.getenv("SAGE_DATA", ROOT / "data"))
DB_PATH = Path(os.getenv("SAGE_DB", DATA / "sage.db"))
VAULT = Path(os.getenv("SAGE_VAULT", DATA / "vault"))
WORKSPACE = Path(os.getenv("SAGE_WORKSPACE", DATA / "workspace"))
PLUGIN_DIR = Path(os.getenv("SAGE_PLUGINS", ROOT / "plugins"))
STATIC_DIR = Path(__file__).parent / "static"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_KEEP_ALIVE = os.getenv("SAGE_OLLAMA_KEEP_ALIVE", "30m")  # set to 0 to unload each model after a request
LLM_BACKEND = os.getenv("SAGE_LLM_BACKEND", "ollama").strip().lower()
if LLM_BACKEND not in {"ollama", "llama_cpp"}:
    raise ValueError("SAGE_LLM_BACKEND must be 'ollama' or 'llama_cpp'")
LLAMA_CPP_URL = os.getenv("SAGE_LLAMA_CPP_URL", "http://127.0.0.1:8080").rstrip("/")
LLAMA_CPP_MODEL = os.getenv("SAGE_LLAMA_CPP_MODEL", "sage")
LLAMA_CPP_SLOT = int(os.getenv("SAGE_LLAMA_CPP_SLOT", "0"))
if LLAMA_CPP_SLOT < 0:
    raise ValueError("SAGE_LLAMA_CPP_SLOT must be zero or greater")
LLAMA_CPP_CACHE_DIR = Path(os.getenv("SAGE_LLAMA_CPP_CACHE_DIR", DATA / "kv-cache"))
LLAMA_CPP_CACHE_FILE = os.getenv("SAGE_LLAMA_CPP_CACHE_FILE", "sage-session.bin")
if Path(LLAMA_CPP_CACHE_FILE).name != LLAMA_CPP_CACHE_FILE or LLAMA_CPP_CACHE_FILE in {"", ".", ".."}:
    raise ValueError("SAGE_LLAMA_CPP_CACHE_FILE must be a filename, not a path")
LLAMA_CPP_API_KEY = os.getenv("SAGE_LLAMA_CPP_API_KEY", "")
LLAMA_CPP_FAST_URL = os.getenv("SAGE_LLAMA_CPP_FAST_URL", "").strip().rstrip("/")
LLAMA_CPP_FAST_MODEL = os.getenv("SAGE_LLAMA_CPP_FAST_MODEL", "sage-fast")
LLAMA_CPP_FAST_SLOT = int(os.getenv("SAGE_LLAMA_CPP_FAST_SLOT", "0"))
if LLAMA_CPP_FAST_SLOT < 0:
    raise ValueError("SAGE_LLAMA_CPP_FAST_SLOT must be zero or greater")
LLAMA_CPP_FAST_CACHE_DIR = Path(os.getenv("SAGE_LLAMA_CPP_FAST_CACHE_DIR", DATA / "kv-cache-fast"))
LLAMA_CPP_FAST_CACHE_FILE = os.getenv("SAGE_LLAMA_CPP_FAST_CACHE_FILE", "sage-fast-session.bin")
if Path(LLAMA_CPP_FAST_CACHE_FILE).name != LLAMA_CPP_FAST_CACHE_FILE or LLAMA_CPP_FAST_CACHE_FILE in {"", ".", ".."}:
    raise ValueError("SAGE_LLAMA_CPP_FAST_CACHE_FILE must be a filename, not a path")
LLAMA_CPP_FAST_API_KEY = os.getenv("SAGE_LLAMA_CPP_FAST_API_KEY", LLAMA_CPP_API_KEY)
# One context window for chat lanes, background jobs and VS Code. A 64K window can use several GB of KV cache;
# lower SAGE_NUM_CTX if the inference backend runs out of memory or becomes too slow.
NUM_CTX = max(2048, int(os.getenv("SAGE_NUM_CTX", "65536")))
_default_new_input_tokens = min(8192, NUM_CTX // 2)
MAX_NEW_INPUT_TOKENS = int(os.getenv("SAGE_MAX_NEW_INPUT_TOKENS", str(_default_new_input_tokens)))
if not 1 <= MAX_NEW_INPUT_TOKENS < NUM_CTX:
    raise ValueError("SAGE_MAX_NEW_INPUT_TOKENS must be positive and smaller than SAGE_NUM_CTX")
# Three model lanes (see llm.model_for_request): fast = everyday replies, deep = code, tool calls and long input,
# reasoning = math, physics and trade-off discussions. The old SAGE_MODEL and SAGE_CODING_MODEL names still work.
FAST_MODEL = os.getenv("SAGE_FAST_MODEL", os.getenv("SAGE_MODEL", "qwen2.5:3b"))
DEEP_MODEL = os.getenv("SAGE_DEEP_MODEL", os.getenv("SAGE_CODING_MODEL", "qwen2.5-coder:7b"))
MODEL = FAST_MODEL
CODING_MODEL = DEEP_MODEL
REASONING_MODEL = os.getenv("SAGE_REASONING_MODEL", "deepseek-r1:7b")  # math, physics and trade-off discussions
ROUTER_LONG_INPUT_CHARS = int(os.getenv("SAGE_ROUTER_LONG_INPUT_CHARS", "1500"))  # longer messages go to the deep lane
VISION_MODEL = os.getenv("SAGE_VISION_MODEL", "qwen3.5:9b")
# The council (council.py): a fourth lane for really hard problems. Seats are prompts on the models above; it runs as a background job in passes.
COUNCIL_MAX_PASSES = max(1, min(5, int(os.getenv("SAGE_COUNCIL_MAX_PASSES", "3"))))
COUNCIL_MAX_MINUTES = max(5, int(os.getenv("SAGE_COUNCIL_MAX_MINUTES", "60")))      # time spent inside seats before it stops with its best answer
COUNCIL_SEAT_TOKENS = max(150, int(os.getenv("SAGE_COUNCIL_SEAT_TOKENS", "500")))   # reply budget of one seat (the Judge gets more)
COUNCIL_LANES = os.getenv("SAGE_COUNCIL_LANES", "")                                  # per-seat model lane overrides, e.g. "solver_b=fast,chair=deep"
CLAYKIT_PATH = os.getenv("SAGE_CLAYKIT_PATH", "claykit")      # the 3D modeller; if not found, Sage tries npx claykit
EMBED_MODEL = os.getenv("SAGE_EMBED_MODEL", "nomic-embed-text")
HOST = os.getenv("SAGE_HOST", "127.0.0.1")
PORT = int(os.getenv("SAGE_PORT", "8000"))
PROJECT_WORK_TIMEOUT = 600
ALLOWED_APPS = os.getenv("SAGE_ALLOWED_APPS", "{}")
WEB_SEARCH_ENABLED = os.getenv("SAGE_WEB_SEARCH_ENABLED", "true").lower() in ("1", "true", "yes", "on")
WAKE_WORD = os.getenv("SAGE_WAKE_WORD", "sage")
PASSWORD = os.getenv("SAGE_PASSWORD", "")  # dashboard login; empty = no login (set it in the ignored start-sage.local.bat)
VOICE_STREAM_REPLIES = os.getenv("SAGE_VOICE_STREAM", "1").lower() in ("1", "true", "yes", "on")  # speaker talks while the model is still writing
SPEAKER_ROOM = os.getenv("SAGE_SPEAKER_ROOM", "bedroom")  # the room the speaker is in (as named in SAGE_BLE_NODE_ROOMS)
# Document question answering (see docqa.py). NUM_CTX is the whole context window Ollama allocates for a document call
# (prompt + reply); Sage sizes every document prompt to fit inside it instead of letting Ollama silently truncate.
DOC_MODEL = os.getenv("SAGE_DOC_MODEL", REASONING_MODEL)
DOC_NUM_CTX = int(os.getenv("SAGE_DOC_NUM_CTX", "8192"))
DOC_MAP_MAX_CALLS = int(os.getenv("SAGE_DOC_MAP_MAX_CALLS", "16"))  # model passes used to read a document too long for one window
# Prompt prefix caching (see llm.py). The inference backend can reuse the unchanged beginning of consecutive prompts.
# SAGE_PROMPT_CACHE=0 turns the prompt re-arranging off. SAGE_CHAT_TURNS is how many recent exchanges (question + answer) are sent as real
# conversation messages so they are reused from the cache instead of being retrieved as quoted context; 0 keeps the old one-message prompt.
# The window moves in blocks of SAGE_CHAT_TURN_BLOCK exchanges, so the start of the conversation stays identical (and cached) between turns.
PROMPT_CACHE = os.getenv("SAGE_PROMPT_CACHE", "1") != "0"
CHAT_TURNS = max(0, int(os.getenv("SAGE_CHAT_TURNS", "12" if LLM_BACKEND == "llama_cpp" else "0")))
CHAT_TURN_BLOCK = max(1, int(os.getenv("SAGE_CHAT_TURN_BLOCK", "3")))
CHAT_HISTORY_CHARS = int(os.getenv("SAGE_CHAT_HISTORY_CHARS", "24000" if LLM_BACKEND == "llama_cpp" else "6000"))  # about 8,000 tokens in llama.cpp mode
CHAT_MESSAGE_CHARS = int(os.getenv("SAGE_CHAT_MESSAGE_CHARS", "1500"))      # one long message is cut here before it enters the transcript
STUDIO_MODEL = os.getenv("SAGE_STUDIO_MODEL", "")  # model that reviews Studio text; empty = fast lane for documents, deep lane for LaTeX and sheets
LOGIN_EXEMPT_IPS = {item.strip() for item in os.getenv("SAGE_LOGIN_EXEMPT_IPS", "").split(",") if item.strip()}  # devices that skip the login (e.g. wall display); empty by default
# VS Code endpoints (see vscode.py). Disabled until SAGE_VSCODE_TOKEN is set; the extension sends it as `Authorization: Bearer <token>`.
# Thinking per lane: the fast and coder lanes answer straight away, the reasoning lane thinks first (override with SAGE_THINK_FAST / _DEEP / _REASONING = true|false).
def _flag(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")
VSCODE_TOKEN = os.getenv("SAGE_VSCODE_TOKEN", "")
VSCODE_NUM_CTX = int(os.getenv("SAGE_VSCODE_NUM_CTX", str(NUM_CTX)))               # keep equal to the models' baked num_ctx so Ollama does not reload them
VSCODE_FIM = os.getenv("SAGE_VSCODE_FIM", "auto").strip().lower()             # auto = use the model's fill-in-the-middle when Ollama reports it; on | off
VSCODE_PREFIX_CHARS = int(os.getenv("SAGE_VSCODE_PREFIX_CHARS", "6000"))      # code before the cursor sent for an inline suggestion
VSCODE_SUFFIX_CHARS = int(os.getenv("SAGE_VSCODE_SUFFIX_CHARS", "1500"))     # code after the cursor
VSCODE_MAX_CONCURRENT = int(os.getenv("SAGE_VSCODE_MAX_CONCURRENT", "4"))
FAST_THINK = _flag("SAGE_THINK_FAST", False)
DEEP_THINK = _flag("SAGE_THINK_DEEP", False)
REASONING_THINK = _flag("SAGE_THINK_REASONING", True)
# Memory (memory.py, entities.py, userprofile.py, capture.py)
CORE_PROFILE_CHARS = int(os.getenv("SAGE_CORE_PROFILE_CHARS", "1400"))              # always-on profile block (about 400 tokens), part of the cached prompt prefix
CORE_PROFILE_VOICE_CHARS = int(os.getenv("SAGE_CORE_PROFILE_VOICE_CHARS", "450"))   # the smaller block used for voice and small talk
SEMANTIC_MEMORY_ENABLED = _flag("SAGE_SEMANTIC_MEMORY", LLM_BACKEND != "llama_cpp")
CAPTURE_ENABLED = _flag("SAGE_MEMORY_CAPTURE", True)                                 # idle-time LLM extraction of memories, entities and relations after a reply
PROJECT_STATE_ENABLED = _flag("SAGE_PROJECT_STATE", True)                            # idle-time "state of play" summaries per project
# Library (library.py): Sage's index of the user's own files. SAGE_LIBRARY_ROOTS lists folders (Obsidian vault, notes, datasheets), separated by ";".
# SAGE_REPO_ROOTS lists git repositories: their README and code are indexed too and new commits are logged as events (chronicle.py).
LIBRARY_ENABLED = _flag("SAGE_LIBRARY", True)
LIBRARY_ROOTS = os.getenv("SAGE_LIBRARY_ROOTS", "")
REPO_ROOTS = os.getenv("SAGE_REPO_ROOTS", str(ROOT))                                # default: Sage's own repository
LIBRARY_AUTO_CHUNKS = int(os.getenv("SAGE_LIBRARY_AUTO_CHUNKS", "2"))              # excerpts added to a prompt when the message asks about the user's own files
# Engineering knowledge base (knowledge.py, vault_io.py): a SEPARATE, strictly read-only Obsidian vault. Sage reads, searches and cites it and
# can never write to it. This is not SAGE_VAULT (data/vault), which is Sage's own writable output folder.
KB_ENABLED = _flag("SAGE_KB", True)
ENGINEERING_VAULT = os.getenv("SAGE_ENGINEERING_VAULT", "").strip()                 # path of the vault; can also be set in the dashboard
ENGINEERING_VAULT_NAME = os.getenv("SAGE_ENGINEERING_VAULT_NAME", "Engineering").strip() or "Engineering"   # the name Obsidian knows the vault by (obsidian:// links)
KB_CHUNKS = max(1, int(os.getenv("SAGE_KB_CHUNKS", "5")))                             # excerpts retrieved for one question
KB_CONTEXT_CHARS = max(1000, int(os.getenv("SAGE_KB_CONTEXT_CHARS", "6000")))        # ceiling for the vault block in a prompt (about 2,000 tokens)
KB_LINK_EXPANSION = max(0, int(os.getenv("SAGE_KB_LINK_EXPANSION", "3")))            # linked notes added to the retrieved ones (0 = off)
KB_SEMANTIC = _flag("SAGE_KB_SEMANTIC", True)                                        # fuse embedding similarity with keyword ranking when the embed model is installed
CHRONICLE_ENABLED = _flag("SAGE_CHRONICLE", True)                                    # log task, workshop, print, test and commit events as episodic memories
OFFERS_ENABLED = _flag("SAGE_OFFERS", True)                                          # Sage may offer help based on what you are working on (never acts before you accept)
OFFERS_PER_DAY = max(0, int(os.getenv("SAGE_OFFERS_PER_DAY", "2")))
OFFERS_QUIET = os.getenv("SAGE_OFFERS_QUIET", "22-8").strip()                          # "start-end" local hours with no offers
HA_TOKEN = os.getenv("SAGE_HA_TOKEN", "")
SHORTCUT_TOKEN = os.getenv("SAGE_SHORTCUT_TOKEN", "")
TELEGRAM_BOT_TOKEN = os.getenv("SAGE_TELEGRAM_BOT_TOKEN", "")
DISABLED_MODULES = {item.strip().lower() for item in os.getenv("SAGE_DISABLE_MODULES", "").split(",") if item.strip()}   # module names to leave off (see modules.py)
OCTOPRINT_URL = os.getenv("SAGE_OCTOPRINT_URL", "").strip()
OCTOPRINT_API_KEY = os.getenv("SAGE_OCTOPRINT_API_KEY", "").strip()
OCTOPRINT_STORAGE = os.getenv("SAGE_OCTOPRINT_STORAGE", "local").strip().lower()
PRINTQUEUE_URL = os.getenv("SAGE_PRINTQUEUE_URL", "").strip().rstrip('/')   # homelab/3dprint queue service
BRIEF_LOCATION = os.getenv("SAGE_BRIEF_LOCATION", "").strip()    # "lat,lon" or a place name: adds today's weather (Open-Meteo) to the daily brief; off while empty
FILE_SEARCH_ROOTS = os.getenv("SAGE_FILE_SEARCH_ROOTS", "")
ALLOWED_CLIENT_IPS = {item.strip() for item in os.getenv("SAGE_ALLOWED_CLIENT_IPS", "").split(",") if item.strip()}
ALLOWED_HOSTS = {item.strip().lower() for item in os.getenv("SAGE_ALLOWED_HOSTS", "").split(",") if item.strip()}  # extra host names Sage answers to when no SAGE_PASSWORD is set (e.g. sage.lan)

# Voice gateway for the ESP32-S3 speaker (see VOICE-GUIDE.md)
_ON = ("1", "true", "yes", "on")
VOICE_ENABLED = os.getenv("SAGE_VOICE", "1").lower() in _ON
VOICE_HOST = os.getenv("SAGE_VOICE_HOST", HOST)
VOICE_PORT = int(os.getenv("SAGE_VOICE_PORT", "8002"))
VOICE_TOKEN = os.getenv("SAGE_VOICE_TOKEN", "")
VOICE_SECRET = os.getenv("SAGE_VOICE_SECRET", "")   # when set, every device request must be signed (HMAC-SHA256)
SCREEN_TOKEN = os.getenv("SAGE_SCREEN_TOKEN", "")    # the laptop screen helper (screen/) can only reach Sage when this is set
SCREEN_SECONDS = int(os.getenv("SAGE_SCREEN_SECONDS", "300"))   # how long something stays on the screen
KANEO_URL = os.getenv("SAGE_KANEO_URL", "").strip()              # Kaneo holds all project progress; unset = Sage behaves as before
KANEO_API_KEY = os.getenv("SAGE_KANEO_API_KEY", "").strip()
KANEO_WORKSPACE_ID = os.getenv("SAGE_KANEO_WORKSPACE_ID", "").strip()
PHONE_TOKEN = os.getenv("SAGE_PHONE_TOKEN", "")     # the phone (Talk page / Shortcut) can only reach Sage when this is set
VOICE_LANGS = ["en"]
VOICE_DEFAULT_LANG = "en"      # the voice path is English only
VOICE_ALWAYS_ON = os.getenv("SAGE_VOICE_ALWAYS_ON", "1").lower() in ("1", "true", "yes", "on")   # the speaker sends speech without a wake word; Sage answers only English (and, once enrolled, your voice)
VOICE_LANG_MIN = float(os.getenv("SAGE_VOICE_LANG_MIN", "0.5"))                       # how sure Whisper must be that it is English before a request without a wake word is answered
VOICEPRINT_MODEL = os.getenv("SAGE_VOICEPRINT_MODEL", "").strip()                # path to an ONNX speaker-embedding model; empty = no voice check
VOICEPRINT_MIN = float(os.getenv("SAGE_VOICEPRINT_MIN", "0.55"))                      # cosine similarity needed to count as your voice (lenient on purpose)
VOICEPRINT_BORDER = float(os.getenv("SAGE_VOICEPRINT_BORDER", "0.40"))             # a voice scoring between this and VOICEPRINT_MIN counts as yours only when your face is the only one in view
EYES = os.getenv("SAGE_EYES", "0").lower() in ("1", "true", "yes", "on")             # the USB webcam on the Sage PC (off by default); frames are never stored or sent
CAMERA_INDEX = int(os.getenv("SAGE_CAMERA_INDEX", "0"))
EYES_MODELS = Path(os.getenv("SAGE_EYES_MODELS", "")) if os.getenv("SAGE_EYES_MODELS") else DATA / "eyes"     # YuNet and SFace ONNX files
EYES_LOOKS_PER_HOUR = int(os.getenv("SAGE_EYES_LOOKS_PER_HOUR", "6"))               # most times an hour the vision model may look at the camera
VOICE_STT_MODEL = os.getenv("SAGE_STT_MODEL", "small")
VOICE_STT_DEVICE = os.getenv("SAGE_STT_DEVICE", "cpu")
VOICE_PIPER_CMD = os.getenv("SAGE_PIPER_CMD", "piper")
VOICE_PIPER_VOICES = {"en": os.getenv("SAGE_PIPER_VOICE_EN", "")}
VOICE_MAX_CHARS = int(os.getenv("SAGE_VOICE_MAX_CHARS", "700"))
VOICE_BRIEF_MAX_CHARS = int(os.getenv("SAGE_VOICE_BRIEF_MAX_CHARS", "1600"))
SPECULATIVE_ACK = _flag("SAGE_SPECULATIVE_ACK", False)    # speaker only: say "one moment" when the slow lane has not started answering after about a second
VOICE_ALARM_BRIEF = os.getenv("SAGE_VOICE_ALARM_BRIEF", "1").lower() in _ON
BLE_PRESENCE_ENABLED = os.getenv("SAGE_BLE_PRESENCE", "0").lower() in _ON
BLE_NODE_ROOMS = {}
for _ble_node in os.getenv(
    "SAGE_BLE_NODE_ROOMS",
    "bedroom-speaker:bedroom,engineering-c3:engineering",
).split(","):
    if ":" in _ble_node:
        _node, _room = (part.strip() for part in _ble_node.split(":", 1))
        if _node and _room:
            BLE_NODE_ROOMS[_node] = _room
BLE_NEAR_RSSI = int(os.getenv("SAGE_BLE_NEAR_RSSI", "-80"))
BLE_AWAY_SECONDS = int(os.getenv("SAGE_BLE_AWAY_SECONDS", "600"))
BLE_NODE_TIMEOUT_SECONDS = int(os.getenv("SAGE_BLE_NODE_TIMEOUT_SECONDS", "90"))
if not -127 <= BLE_NEAR_RSSI <= 0:
    raise ValueError("SAGE_BLE_NEAR_RSSI must be between -127 and 0")
if BLE_AWAY_SECONDS <= 0:
    raise ValueError("SAGE_BLE_AWAY_SECONDS must be positive")
if BLE_NODE_TIMEOUT_SECONDS <= 0:
    raise ValueError("SAGE_BLE_NODE_TIMEOUT_SECONDS must be positive")
if BLE_PRESENCE_ENABLED and not {"bedroom", "engineering"}.issubset(BLE_NODE_ROOMS.values()):
    raise ValueError("SAGE_BLE_NODE_ROOMS must include bedroom and engineering receivers")
