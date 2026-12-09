// Generates batch-2 knowledge graph fragments from the extraction results and hand-written semantic summaries.
const fs = require("fs");
const path = require("path");
const ROOT = "C:/Github Sage/SAGE";
const UA = ROOT + "/.ua";
const res = JSON.parse(fs.readFileSync(UA + "/tmp/ua-file-extract-results-2.json", "utf8"));
const input = JSON.parse(fs.readFileSync(UA + "/tmp/ua-file-analyzer-input-2.json", "utf8"));
const imports = input.batchImportData;

const fileSem = {
  "sage/__main__.py": ["Package entry point that starts the Sage server when the package is run as a module.", ["entry-point", "bootstrap", "cli"]],
  "sage/bench.py": ["Workshop measurement helpers that parse measurement values and write bench log entries for a project.", ["utility", "measurements", "data-logging"]],
  "sage/commands.py": ["Chat command dispatcher that maps typed commands (stock, notes, times, presence phrases) to the modules that handle them.", ["command-handler", "dispatcher", "chat"]],
  "sage/events.py": ["Persistent event log that publishes events to SQLite, reads recent events, supports cursor polling and prunes old rows.", ["event-bus", "persistence", "pubsub"]],
  "sage/extra_tools.py": ["Extra agent tool handlers for tasks, positions, parts and memory, with a run() dispatcher that executes a named tool.", ["tool-handler", "agent-tools", "dispatcher"]],
  "sage/ideas.py": ["Daily idea workflow: asks the model for ideas, filters blocked topics, stores pending ideas, delivers them and builds approved plugins.", ["service", "ideas", "llm-workflow"]],
  "sage/nudges.py": ["Proactive nudge rules (finished print, upcoming event, long session, low stock) evaluated on a tick, silenced during quiet hours.", ["notifications", "proactive", "rules"]],
  "sage/offers.py": ["Offer engine that evaluates rule-based suggestions with cooldowns and rate limits and delivers the qualifying offer.", ["suggestions", "rules", "rate-limiting"]],
  "sage/parts.py": ["Parts inventory helpers covering lookup, low-stock detection and a status report for a project bill of materials.", ["inventory", "utility", "bom"]],
  "sage/planner.py": ["Task planner and autopilot: orders project tasks into a queue, runs them through the model, handles blocked tasks and turns goals into plans.", ["service", "planner", "task-queue", "autopilot"]],
  "sage/recall.py": ["Surfaces relevant past lessons and where the user left off by matching current text against stored records.", ["memory", "recall", "context"]],
  "sage/reminders.py": ["Reminder service that parses natural-language times, durations and repeats, stores reminders, checks what is due and handles reminder commands.", ["reminders", "nlp-parsing", "scheduling"]],
  "sage/scheduler.py": ["Scheduled job runner: normalizes schedule specs, computes next runs, runs built-in actions (morning brief, backup, digests) and a background loop.", ["scheduler", "background-jobs", "automation"]],
  "sage/server.py": ["HTTP server for the Sage dashboard: login sessions, chat streaming, uploads, event streams and static file serving, with main() as the launcher.", ["api-handler", "http-server", "entry-point"]],
  "sage/telegram.py": ["Telegram bot integration: polls messages, handles commands and callbacks, sends approval and idea notifications and forwards events with quiet-hours filtering.", ["integration", "messaging", "bot"]],
  "tests/test_brief.py": ["Tests for the morning brief: weather line, module sections, printer status and Telegram brief delivery.", ["test", "brief", "weather"]],
  "tests/test_engineering_api.py": ["End-to-end API tests for engineering features (inventory, BOM, CAD import, backups, chat context, approvals) against a local server.", ["test", "api-test", "integration"]],
  "tests/test_ideas.py": ["Tests for the ideas feature: idea storage and blocking, daily job parsing and delivery, approval flows and plugin code checks.", ["test", "ideas", "validation"]],
  "tests/test_presence_commands.py": ["Tests for chat presence commands: show-me pages, bench logging, nudges, parts lookups and recall.", ["test", "commands", "presence"]],
};

// Function/method-level semantic data, keyed by "file|name".
const fnSem = {
  "sage/commands.py|handle": ["Parses a chat command line and dispatches it to the matching Sage handler, returning the reply text.", ["command-handler", "dispatcher", "chat"]],
  "sage/extra_tools.py|run": ["Executes a named extra agent tool with its arguments and returns the result of the matching action.", ["tool-dispatch", "agent-tools", "dispatcher"]],
  "sage/ideas.py|run_daily": ["Runs the daily idea job: asks the model for ideas, drops blocked topics, stores pending ideas and sends them.", ["scheduled-job", "ideas", "llm"]],
  "sage/nudges.py|long_session": ["Fires a nudge after a long continuous work session, based on the current time.", ["nudge", "rule", "proactive"]],
  "sage/nudges.py|tick": ["Evaluates the nudge rules in order and delivers the ones that fire, unless quiet hours apply.", ["nudge", "scheduler-hook", "notifications"]],
  "sage/offers.py|tick": ["Runs the offer rules, applies rate limits and cooldowns, and stores or delivers the qualifying offer.", ["suggestions", "rules", "rate-limiting"]],
  "sage/parts.py|status": ["Builds a status report comparing a project bill of materials with general stock.", ["inventory", "reporting", "bom"]],
  "sage/planner.py|_task_value_score": ["Scores a task by its attributes and downstream dependent count to drive queue ordering.", ["scoring", "planner", "prioritization"]],
  "sage/planner.py|queue": ["Builds the ordered queue of open tasks, respecting dependencies, the autopilot work window and capacity.", ["task-queue", "planner", "ordering"]],
  "sage/planner.py|update_task": ["Validates and applies field changes to a planner task, then returns the updated record.", ["task-management", "validation", "planner"]],
  "sage/planner.py|queue_unblock_next": ["Moves the next blocked task into the active queue once its dependencies are satisfied.", ["task-queue", "dependencies", "planner"]],
  "sage/planner.py|complete_project": ["Marks a project as complete and updates its open task state.", ["project", "lifecycle", "planner"]],
  "sage/planner.py|delete_project": ["Removes a project and its associated planner records.", ["project", "deletion", "planner"]],
  "sage/planner.py|apply_plan": ["Creates tasks and their dependencies for a project from a generated plan for a goal.", ["planning", "llm", "task-creation"]],
  "sage/planner.py|run_plan_job": ["Background job that asks the model for a plan for a goal and applies it to the project.", ["background-job", "planning", "llm"]],
  "sage/planner.py|_task_prompt": ["Builds the model prompt for one planner task, including project and dependency context.", ["prompt-building", "llm", "planner"]],
  "sage/planner.py|_finish": ["Records the final status, deliverable and any needs-input state of a finished task run.", ["task-lifecycle", "planner", "state"]],
  "sage/planner.py|_add_followups": ["Adds follow-up tasks suggested by a finished task run to the same project.", ["planner", "followups", "task-creation"]],
  "sage/planner.py|run_task": ["Executes a queued task end to end: builds its prompt, calls the model and records the outcome.", ["task-runner", "llm", "orchestration"]],
  "sage/planner.py|task_detail": ["Returns the detail view of one task, including its state and dependencies.", ["planner", "query", "read-model"]],
  "sage/planner.py|give_input": ["Stores user-provided input for a blocked task and can mark it done or retry it.", ["planner", "user-input", "unblock"]],
  "sage/planner.py|create_task": ["Creates a new planner task with its title, assignee, project and acceptance criteria.", ["task-creation", "planner", "data-model"]],
  "sage/reminders.py|_hour_candidates": ["Generates candidate clock hours for a spoken time, preferring morning or evening when the text implies one.", ["nlp-parsing", "time", "reminders"]],
  "sage/reminders.py|extract_time": ["Extracts a due time from free-form reminder text, covering relative, day-based and clock formats.", ["nlp-parsing", "time-parsing", "reminders"]],
  "sage/reminders.py|next_occurrence": ["Computes the next due time of a repeating reminder from its last due time and repeat rule.", ["scheduling", "recurrence", "reminders"]],
  "sage/reminders.py|check_due": ["Returns the reminders whose due time has passed at the given moment.", ["scheduling", "due-check", "reminders"]],
  "sage/reminders.py|parse_command": ["Parses a reminder chat command into a structured action such as create, list or cancel.", ["command-parsing", "reminders", "nlp-parsing"]],
  "sage/reminders.py|handle": ["Handles a reminder command end to end by parsing it and performing the resulting action.", ["reminders", "command-handler", "chat"]],
  "sage/reminders.py|_cancel_from_text": ["Cancels the reminder that matches the free-text description in a command.", ["reminders", "cancel", "text-matching"]],
  "sage/scheduler.py|normalize": ["Normalizes a schedule spec text into a canonical schedule definition.", ["scheduler", "parsing", "normalization"]],
  "sage/scheduler.py|next_run": ["Computes the next run time of a schedule spec after a given moment.", ["scheduler", "time", "recurrence"]],
  "sage/scheduler.py|build_brief": ["Assembles the brief text from the weather, module and printer sections.", ["brief", "content-builder", "scheduler"]],
  "sage/scheduler.py|update_schedule": ["Updates fields of an existing schedule and recomputes its next run.", ["scheduler", "crud", "configuration"]],
  "sage/scheduler.py|run_schedule": ["Runs one schedule's action, either when due or on manual request, and records the outcome.", ["scheduler", "job-execution", "background-jobs"]],
  "sage/scheduler.py|_loop": ["Background loop that repeatedly runs the schedules that are due.", ["background-loop", "scheduler", "concurrency"]],
  "sage/server.py|wall_snapshot": ["Builds the snapshot of wall display state served to the dashboard.", ["dashboard", "snapshot", "api"]],
  "sage/telegram.py|_document_text": ["Extracts readable text from a downloaded Telegram document based on its file name.", ["file-parsing", "telegram", "uploads"]],
  "sage/telegram.py|_media_prompt": ["Builds the agent prompt from a Telegram media message such as a photo or voice note.", ["telegram", "media", "prompt-building"]],
  "sage/telegram.py|_command": ["Handles a slash-style Telegram command from a chat and sends the result back.", ["telegram", "command-handler", "bot"]],
  "sage/telegram.py|_handle_callback": ["Handles an inline button callback, such as approving or declining a request.", ["telegram", "callbacks", "approvals"]],
  "sage/telegram.py|_handle_message": ["Routes an incoming Telegram message to commands, media handling or the agent.", ["telegram", "message-routing", "bot"]],
};

const classSem = {
  "sage/server.py|Handler": ["HTTP request handler that routes GET and POST requests for the dashboard, login, chat streaming, uploads and event streams.", ["api-handler", "http-server", "routing"]],
  "tests/test_engineering_api.py|EngineeringApiTests": ["Integration tests that start a local server and exercise the engineering API endpoints.", ["test", "api-test", "integration"]],
  "tests/test_ideas.py|DailyJob": ["Tests the daily ideas job: model reply parsing, storage, delivery and skip conditions.", ["test", "ideas", "llm"]],
  "tests/test_ideas.py|IdeaStore": ["Tests idea storage, blocked topics and expiry rules.", ["test", "ideas", "storage"]],
  "tests/test_ideas.py|IdeaAnswers": ["Tests approve and decline answers and the plugin build outcome for ideas.", ["test", "ideas", "callbacks"]],
  "tests/test_ideas.py|PluginCodeCheck": ["Tests the static check applied to generated plugin code.", ["test", "validation", "security"]],
  "tests/test_ideas.py|TelegramFilter": ["Tests which events are forwarded to Telegram.", ["test", "telegram", "filtering"]],
  "tests/test_brief.py|WeatherTests": ["Tests the weather line of the morning brief, including geocoding and failure fallbacks.", ["test", "weather", "brief"]],
  "tests/test_brief.py|PrinterBriefTests": ["Tests the printer section of the morning brief.", ["test", "brief", "printer"]],
  "tests/test_brief.py|BriefTests": ["Tests the assembled brief text and that broken module sections are skipped.", ["test", "brief", "resilience"]],
  "tests/test_brief.py|TelegramBriefTests": ["Tests that brief events reach Telegram with their full text.", ["test", "telegram", "brief"]],
  "tests/test_presence_commands.py|Recall": ["Tests recall surfacing of matching lessons and the where-was-I command.", ["test", "recall", "commands"]],
  "tests/test_presence_commands.py|Nudges": ["Tests nudge delivery once per event and quiet-hours silence.", ["test", "nudges", "notifications"]],
  "tests/test_presence_commands.py|Parts": ["Tests the parts commands, including bill-of-materials status and low-stock nudges.", ["test", "parts", "inventory"]],
  "tests/test_presence_commands.py|BenchLog": ["Tests bench log commands that write measurements to a project.", ["test", "bench", "commands"]],
  "tests/test_presence_commands.py|ShowMe": ["Tests the show-me command for known and unknown page names.", ["test", "commands", "navigation"]],
};

const fileMeta = {};
for (const f of res.results) fileMeta[f.path] = f;

const nodes = [];
const edges = [];
const nodeIds = new Set();
const addNode = (n) => { if (nodeIds.has(n.id)) throw new Error("dup " + n.id); nodeIds.add(n.id); nodes.push(n); };
const addEdge = (e) => { if (e.source === e.target) throw new Error("self " + e.source); edges.push({ ...e, direction: "forward" }); };

const fileType = (p) => (p.startsWith("tests/") ? "file" : "file");
const cxFile = (ne) => (ne > 200 ? "complex" : ne >= 50 ? "moderate" : "simple");
const cxFn = (len) => (len >= 100 ? "complex" : len >= 40 ? "moderate" : "simple");

for (const f of res.results) {
  const sem = fileSem[f.path];
  if (!sem) throw new Error("missing file sem " + f.path);
  addNode({ id: "file:" + f.path, type: "file", name: path.basename(f.path), filePath: f.path, summary: sem[0], tags: sem[1], complexity: cxFile(f.nonEmptyLines) });
}

for (const f of res.results) {
  for (const fn of f.functions || []) {
    const len = fn.endLine - fn.startLine + 1;
    const key = f.path + "|" + fn.name;
    if (len < 20 || !fnSem[key]) continue;
    const id = "function:" + f.path + ":" + fn.name;
    addNode({ id, type: "function", name: fn.name, filePath: f.path, lineRange: [fn.startLine, fn.endLine], summary: fnSem[key][0], tags: fnSem[key][1], complexity: cxFn(len) });
    addEdge({ source: "file:" + f.path, target: id, type: "contains", weight: 1.0 });
    if (!fn.name.startsWith("_")) addEdge({ source: "file:" + f.path, target: id, type: "exports", weight: 0.8 });
  }
  for (const c of f.classes || []) {
    const key = f.path + "|" + c.name;
    const len = c.endLine - c.startLine + 1;
    if (!classSem[key]) continue;
    const id = "class:" + f.path + ":" + c.name;
    addNode({ id, type: "class", name: c.name, filePath: f.path, lineRange: [c.startLine, c.endLine], summary: classSem[key][0], tags: classSem[key][1], complexity: len > 200 ? "complex" : len >= 40 ? "moderate" : "simple" });
    addEdge({ source: "file:" + f.path, target: id, type: "contains", weight: 1.0 });
    if (!c.name.startsWith("_")) addEdge({ source: "file:" + f.path, target: id, type: "exports", weight: 0.8 });
  }
}

// Import edges: exactly one per batchImportData entry.
let importCount = 0;
for (const f of res.results) {
  if (f.fileCategory && f.fileCategory !== "code") continue;
  for (const target of imports[f.path] || []) {
    addEdge({ source: "file:" + f.path, target: "file:" + target, type: "imports", weight: 0.7 });
    importCount++;
  }
}

// tested_by: production file -> test file, for prod modules imported by tests in this batch.
const seenTB = new Set();
for (const t of Object.keys(imports)) {
  if (!t.startsWith("tests/")) continue;
  for (const p of imports[t]) {
    if (p.startsWith("tests/") || p === "sage/__init__.py" || p === "sage/config.py" || p === "sage/db.py") continue;
    const k = p + ">" + t;
    if (seenTB.has(k) || !nodeIds.has("file:" + p)) continue;
    seenTB.add(k);
    addEdge({ source: "file:" + p, target: "file:" + t, type: "tested_by", weight: 0.5 });
  }
}

// Containment of the file-node -> symbol edges above; validate edge targets exist in nodes or known imports.
const knownFile = new Set([...nodeIds].filter((x) => x.startsWith("file:")));
const external = new Set();
for (const v of Object.values(imports)) for (const p of v) external.add("file:" + p);
for (const e of edges) {
  if (!nodeIds.has(e.source)) throw new Error("bad source " + e.source);
  if (!nodeIds.has(e.target) && !external.has(e.target)) throw new Error("bad target " + e.target + " type " + e.type);
}

// Partition by sorted file path into parts.
const sortedFiles = res.results.map((f) => f.path).sort();
const nodeCount = nodes.length, edgeCount = edges.length;
const parts = (nodeCount <= 60 && edgeCount <= 120) ? 1 : Math.ceil(Math.max(nodeCount / 60, edgeCount / 120)) + 1;
const size = Math.ceil(sortedFiles.length / parts);
const fileToPart = {};
sortedFiles.forEach((p, i) => (fileToPart[p] = Math.floor(i / size) + 1));
const partOfNode = (n) => fileToPart[n.filePath] || 1;
const outDir = UA + "/intermediate";
fs.mkdirSync(outDir, { recursive: true });
const nodeOwner = {};
for (const n of nodes) nodeOwner[n.id] = partOfNode(n);
const written = [];
if (parts === 1) {
  fs.writeFileSync(outDir + "/batch-2.json", JSON.stringify({ nodes, edges }, null, 2));
  written.push("batch-2.json");
} else {
  for (let k = 1; k <= parts; k++) {
    const pn = nodes.filter((n) => partOfNode(n) === k);
    const pe = edges.filter((e) => nodeOwner[e.source] === k);
    fs.writeFileSync(outDir + "/batch-2-part-" + k + ".json", JSON.stringify({ nodes: pn, edges: pe }, null, 2));
    written.push("batch-2-part-" + k + ".json nodes=" + pn.length + " edges=" + pe.length);
  }
}
console.log(JSON.stringify({ nodeCount, edgeCount, importCount, expectedImports: Object.values(imports).reduce((a, v) => a + v.length, 0), parts, written }, null, 1));
