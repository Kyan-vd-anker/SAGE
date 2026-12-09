const fs = require("fs");
const ROOT = "C:/Github Sage/SAGE/.ua";
const batches = JSON.parse(fs.readFileSync(ROOT + "/intermediate/batches.json", "utf8"));
const batch = (batches.batches || batches).find((b) => b.batchIndex === 1);
const ext = JSON.parse(fs.readFileSync(ROOT + "/tmp/ua-file-extract-results-1.json", "utf8"));
const byPath = Object.fromEntries(ext.results.map((r) => [r.path, r]));

// [file, kind, name, summary, tags, complexity]
const SUB = [
 ["sage/ack.py","function","pick","Chooses a speculative acknowledgement line for a spoken request, avoiding repeats.",["voice","speech","utility"],"simple"],
 ["sage/addons/eyes/module.py","function","register","Registers the eyes add-on tools and status route with the Sage plugin API.",["plugin","api-handler","registration"],"simple"],
 ["sage/addons/octoprint/module.py","class","_NoRedirect","Urllib redirect handler that refuses redirects so OctoPrint requests stay on the configured host.",["security","http-client"],"simple"],
 ["sage/addons/octoprint/module.py","function","_request","Performs a bounded authenticated HTTP request against the OctoPrint REST API.",["api-client","http-client","integration"],"moderate"],
 ["sage/addons/octoprint/module.py","function","status","Reads printer state and job progress from OctoPrint.",["api-client","monitoring"],"moderate"],
 ["sage/addons/octoprint/module.py","function","start_print","Starts an explicitly requested G-code file print after validating the path.",["api-client","validation","integration"],"moderate"],
 ["sage/addons/octoprint/module.py","function","brief_lines","Builds the short printer summary lines included in the morning brief.",["utility","formatting"],"moderate"],
 ["sage/addons/octoprint/module.py","function","register","Registers the OctoPrint tools and status route with the Sage plugin API.",["plugin","registration","api-handler"],"moderate"],
 ["sage/addons/screen/module.py","function","show","Sets the current item shown on the laptop screen helper.",["display","api-handler"],"simple"],
 ["sage/addons/screen/module.py","function","mesh_triangles","Converts a mesh into triangle data for the on-screen 3D view.",["geometry","rendering","utility"],"moderate"],
 ["sage/addons/screen/module.py","function","register","Registers the screen tools and long-poll routes with the Sage plugin API.",["plugin","registration","api-handler"],"moderate"],
 ["sage/eyes.py","class","Tracker","Tracks webcam presence and motion from OpenCV frames to decide who is in the room.",["computer-vision","state-machine","privacy"],"moderate"],
 ["sage/eyes.py","class","Looks","Rations and records the vision-model looks the eyes subsystem may take.",["rate-limiting","computer-vision"],"simple"],
 ["sage/eyes.py","function","parse_look","Parses a vision model reply into a structured look result.",["parsing","computer-vision","validation"],"moderate"],
 ["sage/eyes.py","function","ensure_models","Loads or downloads the face and vision models needed by the eyes subsystem.",["ml-inference","setup"],"moderate"],
 ["sage/eyes.py","function","features","Extracts face-feature vectors from a frame for enrolment and matching.",["computer-vision","ml-inference"],"moderate"],
 ["sage/eyes.py","function","process","Processes one camera frame through motion and presence checks.",["computer-vision","pipeline"],"moderate"],
 ["sage/eyes.py","function","run","Runs the camera capture loop in a background thread.",["service","background-worker","computer-vision"],"complex"],
 ["sage/eyes.py","function","_do_look","Takes a single rationed look at the camera and asks the vision model about it.",["computer-vision","llm-client"],"moderate"],
 ["sage/eyes.py","function","start","Starts the eyes subsystem and its capture thread.",["service","lifecycle"],"moderate"],
 ["sage/llamacpp.py","function","route_for","Selects which llama.cpp route or model endpoint serves a request.",["routing","llm-client"],"moderate"],
 ["sage/llamacpp.py","function","request_body","Builds the JSON request body for the llama.cpp completion API.",["llm-client","serialization"],"moderate"],
 ["sage/llamacpp.py","function","restore_cache","Restores a saved prompt cache on the llama.cpp server to speed up repeated prompts.",["caching","llm-client"],"moderate"],
 ["sage/outlook.py","function","_public_ics_addresses","Resolves an ICS feed host and rejects private or internal addresses (SSRF guard).",["security","validation","network"],"moderate"],
 ["sage/outlook.py","function","_parse_ics_datetime","Parses ICS date and time values including time zones.",["parsing","calendar"],"moderate"],
 ["sage/outlook.py","function","_recurrence_occurrences","Expands recurring ICS events into concrete occurrences.",["calendar","parsing","algorithm"],"complex"],
 ["sage/outlook.py","function","_parse_ics_events","Parses an ICS feed body into calendar event records.",["parsing","calendar"],"moderate"],
 ["sage/outlook.py","function","_dpapi","Protects or unprotects stored tokens with Windows DPAPI via ctypes.",["security","windows","serialization"],"moderate"],
 ["sage/outlook.py","function","poll_device_flow","Polls the Microsoft Graph device-code flow until a token is granted.",["oauth","integration","api-client"],"moderate"],
 ["sage/outlook.py","function","_graph_request","Sends an authenticated request to the Microsoft Graph API with retries and refresh.",["api-client","oauth","integration"],"moderate"],
 ["sage/outlook.py","function","draft_email_reply","Drafts a reply to an email for the user to review.",["email","llm-client","utility"],"moderate"],
 ["sage/outlook.py","function","create_event","Creates a calendar event through Microsoft Graph.",["calendar","api-client","integration"],"moderate"],
 ["sage/plugins.py","function","discover","Finds plugin modules on disk.",["plugin-loader","utility"],"simple"],
 ["sage/plugins.py","function","call","Loads a plugin module and calls it with the given arguments.",["plugin-loader","dispatch"],"moderate"],
 ["sage/presence.py","function","report","Records a BLE presence report from a voice device for a room.",["presence","iot","validation"],"complex"],
 ["sage/presence.py","function","where","Answers where a person is based on recent presence reports.",["presence","query"],"moderate"],
 ["sage/presence.py","function","status","Summarises current presence state across rooms.",["presence","monitoring"],"moderate"],
 ["sage/trust.py","function","source","Classifies the origin of a request (keyboard, voice, guest) for trust decisions.",["security","policy"],"moderate"],
 ["sage/voice.py","class","Handler","HTTP handler for the voice device gateway endpoints.",["api-handler","voice","http-server"],"complex"],
 ["sage/voice.py","class","_LiveReply","Streams a live spoken reply while the reasoning lane works.",["voice","streaming","speech"],"moderate"],
 ["sage/voice.py","function","gate","Decides whether a spoken request is allowed through the voice gate.",["security","validation","policy"],"complex"],
 ["sage/voice.py","function","transcribe","Transcribes voice audio to text with the speech-to-text engine.",["speech","ml-inference"],"moderate"],
 ["sage/voice.py","function","tts","Synthesises speech from text using the configured TTS engine.",["speech","tts"],"moderate"],
 ["sage/voice.py","function","announce","Queues a spoken announcement for the voice device.",["speech","notifications"],"moderate"],
 ["sage/voice.py","function","listen_after","Listens for a follow-up answer after Sage asks a spoken question.",["speech","voice"],"moderate"],
 ["sage/voice.py","function","_on_event","Turns incoming Sage events into spoken announcements.",["event-handler","speech"],"moderate"],
 ["sage/voice.py","function","converse","Runs a single spoken conversation turn through the agent.",["voice","llm-client"],"moderate"],
 ["sage/voice.py","function","converse_live","Runs a streaming spoken conversation with an acknowledgement while the slow lane works.",["voice","streaming","latency-handling"],"complex"],
 ["sage/voice.py","function","_failed","Handles a failed voice request by logging it and returning a safe reply.",["error-handling","voice"],"moderate"],
 ["sage/voice.py","function","_cli","Command-line entry point for the voice gateway.",["entry-point","cli"],"moderate"],
 ["sage/voice_util.py","function","resample","Resamples PCM audio to the 16 kHz mono wire format.",["audio","utility"],"moderate"],
 ["sage/voice_util.py","function","speech_text","Converts chat text into text suitable for speaking aloud.",["speech","formatting","utility"],"complex"],
 ["sage/voice_util.py","function","split_sentences","Splits text into sentences for chunked speech.",["speech","parsing","utility"],"moderate"],
 ["sage/voice_util.py","function","match_intent","Matches a transcribed phrase to a known voice intent.",["intent","parsing","utility"],"simple"],
 ["sage/voiceprint.py","function","embed","Computes a speaker embedding vector from audio features via the ONNX model.",["ml-inference","biometrics"],"moderate"],
 ["sage/voiceprint.py","function","_fbank","Computes filterbank features from raw audio for the speaker model.",["audio","feature-extraction"],"moderate"],
 ["sage/voiceprint.py","function","add_sample","Adds an enrolment sample and updates the stored voice profile.",["biometrics","state"],"moderate"],
 ["sage/voiceprint.py","function","score","Scores how closely an audio sample matches the enrolled voice.",["biometrics","validation"],"moderate"],
 ["sage/vscode.py","class","_Guarded","Context guard that limits concurrent upstream model requests.",["concurrency","rate-limiting"],"simple"],
 ["sage/vscode.py","function","to_ollama_messages","Converts OpenAI-style chat messages into Ollama message format.",["serialization","api-adapter"],"moderate"],
 ["sage/vscode.py","function","_chat_request","Builds the upstream chat request for either backend.",["api-adapter","llm-client"],"moderate"],
 ["sage/vscode.py","function","chat","Handles a non-streaming OpenAI-compatible chat completion.",["api-handler","openai-compatible"],"complex"],
 ["sage/vscode.py","function","chat_stream","Streams an OpenAI-compatible chat completion as server-sent events.",["api-handler","streaming","openai-compatible"],"complex"],
 ["sage/vscode.py","function","_llamacpp_chat_stream","Streams chat completions from the llama.cpp backend.",["streaming","llm-client"],"complex"],
 ["sage/vscode.py","function","inline_complete","Produces an inline code completion for the editor.",["api-handler","llm-client","editor"],"complex"],
 ["sage/vscode.py","function","completions","Handles the legacy completions endpoint.",["api-handler","openai-compatible"],"moderate"],
 ["sage/vscode.py","function","handle","Routes incoming VS Code API HTTP requests to their handlers.",["api-handler","routing"],"moderate"],
];

const FILE = {
 "sage/__init__.py": ["Package marker for the Sage local assistant; contains only a module docstring.",["package-init","entry-point","metadata"]],
 "sage/ack.py": ["Speculative acknowledgement lines spoken while the slow reasoning lane is still working, so a voice reply is not silent.",["voice","speech","latency-handling"]],
 "sage/addons/eyes/module.py": ["Add-on module exposing the webcam awareness tools from sage/eyes.py (quiet mode, face learning, camera switching, status).",["plugin","addon","api-handler"]],
 "sage/addons/octoprint/module.py": ["OctoPrint add-on: a bounded REST client for the G-code file library and an explicitly requested print start, registered through register(api).",["plugin","api-client","integration"]],
 "sage/addons/screen/module.py": ["Screen add-on that holds one current item for the laptop helper to show fullscreen, building map, model, search and image payloads.",["plugin","display","api-handler"]],
 "sage/config.py": ["Central configuration module that resolves the project root and reads environment-driven flags such as SAGE_EYES.",["configuration","environment","utility"]],
 "sage/eyes.py": ["USB webcam awareness: OpenCV presence tracking plus rationed vision-model looks, with frames kept only in memory.",["computer-vision","service","privacy"]],
 "sage/llamacpp.py": ["HTTP client and prompt-cache support for a local llama.cpp server, including route selection and speed metrics.",["llm-client","caching","integration"]],
 "sage/outlook.py": ["Outlook calendar and mail connector using Microsoft Graph device-flow OAuth or published ICS feeds, with DPAPI token storage and an SSRF guard for ICS fetches.",["integration","calendar","security"]],
 "sage/plugins.py": ["Discovers plugin modules on disk and dispatches calls into them.",["plugin-loader","extensibility","utility"]],
 "sage/presence.py": ["Room-level BLE presence tracking for authenticated voice devices, recording reports and answering where people are.",["presence","iot","service"]],
 "sage/trust.py": ["Request trust policy: voice-originated requests get limited power and anything beyond small reversible actions needs dashboard approval.",["security","policy","validation"]],
 "sage/voice.py": ["Voice gateway that lets an ESP32-S3 voice device talk to Sage over Wi-Fi: speech in and out, access gating, announcements, live conversation and a CLI.",["voice","gateway","api-handler"]],
 "sage/voice_util.py": ["Pure audio conversion and speech-preparation helpers for the voice gateway, kept free of Sage imports so they are testable alone.",["utility","audio","speech"]],
 "sage/voiceprint.py": ["Speaker verification with an ONNX embedding model; the enrolled voice is the mean of sample embeddings and the check fails open.",["security","biometrics","ml-inference"]],
 "sage/vscode.py": ["OpenAI-compatible API endpoints so VS Code extensions can use Sage's models, including streaming chat, inline completions and embeddings.",["api-handler","openai-compatible","llm-gateway"]],
 "tests/test_ack.py": ["Unit tests for speculative acknowledgement selection and the live-converse acknowledgement behaviour.",["test","voice","speech"]],
 "tests/test_core.py": ["Core Sage test suite (CoreTests) covering database, jobs, plugins, scheduler and Telegram behaviour.",["test","core","integration-test"]],
 "tests/test_eyes.py": ["Tests for the eyes tracker, quiet mode, looks, capture, look flow and the eyes module.",["test","computer-vision","privacy"]],
 "tests/test_llamacpp.py": ["Tests for the llama.cpp adapter request building and prompt-cache behaviour.",["test","llm-client","caching"]],
 "tests/test_llm.py": ["Tests for the LLM layer (LlmTests, 28 cases).",["test","llm","unit-test"]],
 "tests/test_new_plugins.py": ["Tests for plugin loading and the newer plugin modules, including the PDF builder helper.",["test","plugins","extensibility"]],
 "tests/test_outlook_ics.py": ["Tests for Outlook ICS feed parsing and calendar behaviour.",["test","calendar","parsing"]],
 "tests/test_planner_research.py": ["Tests for planner research task handling.",["test","planner","unit-test"]],
 "tests/test_presence.py": ["Tests for BLE presence reporting and presence commands.",["test","presence","iot"]],
 "tests/test_screen.py": ["Tests for screen module state, the item builder and its routes.",["test","display","api-handler"]],
 "tests/test_version.py": ["Tests for version and changelog helpers, including latest-tag parsing.",["test","versioning","utility"]],
 "tests/test_voice.py": ["Tests for voice utilities, trust policy and the voice gateway state.",["test","voice","security"]],
 "tests/test_voice_gate.py": ["Tests for voice gate decisions and enrolment checks.",["test","voice","security"]],
 "tests/test_voice_guest.py": ["Tests for voice access, guest replies and the blind-camera wake-word flow.",["test","voice","access-control"]],
 "tests/test_voice_listen.py": ["Tests for listening after Sage asks a spoken question.",["test","voice","speech"]],
 "tests/test_voiceprint.py": ["Tests for voiceprint enrolment, embedding and scoring.",["test","voice","biometrics"]],
 "tests/test_vscode.py": ["Tests for the VS Code API endpoints: lanes, chat, inline completions, embeddings and HTTP handling.",["test","api-handler","vscode"]],
};

const files = batch.files.map((f) => f.path).sort();
const fileSet = new Set(files);
const nodes = [], edges = [];
const subNodes = [];
const idOf = (file, kind, name) => `${kind}:${file}:${name}`;

function complexityOf(ne) { return ne > 200 ? "complex" : ne >= 50 ? "moderate" : "simple"; }

for (const p of files) {
  const r = byPath[p];
  const [summary, tags] = FILE[p];
  if (!summary) throw new Error("missing summary " + p);
  nodes.push({ id: `file:${p}`, type: "file", name: p.split("/").pop(), filePath: p,
    summary, tags, complexity: complexityOf(r.nonEmptyLines) });
}
const exportsOf = (p) => new Set((byPath[p].exports || []).map((e) => e.name));
for (const [file, kind, name, summary, tags, complexity] of SUB) {
  if (!fileSet.has(file)) continue;
  const r = byPath[file];
  const list = kind === "class" ? r.classes : r.functions;
  const hit = (list || []).find((x) => x.name === name);
  if (!hit) throw new Error(`no extract entry for ${file}:${name}`);
  const id = idOf(file, kind, name);
  nodes.push({ id, type: kind, name, filePath: file, lineRange: [hit.startLine, hit.endLine], summary, tags, complexity });
  subNodes.push({ file, id });
  edges.push({ source: `file:${file}`, target: id, type: "contains", direction: "forward", weight: 1.0 });
  if (exportsOf(file).has(name)) edges.push({ source: `file:${file}`, target: id, type: "exports", direction: "forward", weight: 0.8 });
}
// imports, 1:1 from batchImportData
let importCount = 0;
for (const p of files) {
  for (const t of batch.batchImportData[p] || []) { edges.push({ source: `file:${p}`, target: `file:${t}`, type: "imports", direction: "forward", weight: 0.7 }); importCount++; }
}
// tested_by: production -> test where a test file imports a production module
for (const p of files) {
  if (!p.startsWith("tests/")) continue;
  for (const t of batch.batchImportData[p] || []) {
    if (t.endsWith("__init__.py") || !t.startsWith("sage/")) continue;
    edges.push({ source: `file:${t}`, target: `file:${p}`, type: "tested_by", direction: "forward", weight: 0.5 });
  }
}
// Deduplicate tested_by edges
const seen = new Set();
const dedupEdges = edges.filter((e) => { const k = e.source + "|" + e.target + "|" + e.type; if (seen.has(k)) return false; seen.add(k); return e.source !== e.target; });

// Split
const nodeCount = nodes.length, edgeCount = dedupEdges.length;
const parts = Math.max(1, Math.ceil(Math.max(nodeCount / 60, edgeCount / 120)));
const size = Math.ceil(files.length / parts);
const outDir = ROOT + "/intermediate";
const written = [];
for (let k = 0; k < parts; k++) {
  const pf = new Set(files.slice(k * size, (k + 1) * size));
  const pn = nodes.filter((n) => pf.has(n.filePath));
  const ids = new Set(pn.map((n) => n.id));
  const pe = dedupEdges.filter((e) => ids.has(e.source));
  const name = parts === 1 ? `batch-1.json` : `batch-1-part-${k + 1}.json`;
  fs.writeFileSync(`${outDir}/${name}`, JSON.stringify({ nodes: pn, edges: pe }, null, 2));
  written.push({ name, nodes: pn.length, edges: pe.length });
}
// Validate edge endpoints against known ids (file/sub) across all parts
const allIds = new Set(nodes.map((n) => n.id));
const bad = dedupEdges.filter((e) => !allIds.has(e.target) && !(e.target.startsWith("file:") && (batch.batchImportData[files[0]] !== undefined) && (e.target.slice(5) !== "")));
console.log(JSON.stringify({ written, totalNodes: nodeCount, totalEdges: edgeCount, importEdges: importCount, expectedImports: files.reduce((a, p) => a + (batch.batchImportData[p] || []).length, 0), parts, unresolvedTargets: bad.length }));
