const fs = require("fs");
const D = "C:/Github Sage/SAGE/.ua";
const input = JSON.parse(fs.readFileSync(D + "/tmp/ua-file-analyzer-input-5.json", "utf8"));
const res = JSON.parse(fs.readFileSync(D + "/tmp/ua-file-extract-results-5.json", "utf8"));
const byPath = {}; for (const r of res.results) byPath[r.path] = r;

const FILES = {
 "sage/agent.py": ["Core chat agent that routes each user message through context selection, model rounds, a tool-call loop and approval gates before replying.", ["agent","chat","tool-loop","context-management","approval-gate"], "complex"],
 "sage/code_output.py": ["Helpers that extract fenced code blocks from a model answer and save the answer's code output.", ["code-extraction","output","utility"], "simple"],
 "sage/computer_tasks.py": ["Tracks multi-step computer-control tasks: creation, step progress, status changes and recovery after an interrupted run.", ["task-tracking","state-management","recovery","automation"], "moderate"],
 "sage/engineering.py": ["Engineering calculation and asset-metadata helpers used by the agent's engineering tools.", ["engineering","calculations","utility"], "moderate"],
 "sage/file_search.py": ["Searches the allowed local folder roots for files whose names match a query.", ["file-search","utility","local-files"], "simple"],
 "sage/modules.py": ["Module loader: discovers built-in and user modules and registers their tools, routes, actions, brief lines and offer rules, with a disable switch.", ["plugin-system","module-loader","registry","extensibility","complex"].slice(0,4), "complex"],
 "sage/tools.py": ["Built-in tool registry and executor: selects tool definitions for a query, validates arguments, decides permissions, guards untrusted-input risks and creates plugins.", ["tool-registry","permission-check","validation","plugin-system","security"], "complex"],
 "scripts/build-models.py": ["Build script that creates the local Ollama model variants from the prompt definitions, checks them and unloads them afterwards.", ["build-system","ollama","script","model-management"], "moderate"],
 "tests/test_agent_tools.py": ["Unit tests for agent tool routing, approvals, context selection, plugin tools and engineering helpers.", ["test","agent","tools","approval"], "complex"],
 "tests/test_chat_explanation.py": ["Tests that chat explanations stay a concise summary and reject empty or oversized exchanges.", ["test","chat","explanation"], "simple"],
 "tests/test_modules.py": ["Tests module loading, the disable flag, broken-module isolation, the listing route and the OctoPrint module.", ["test","plugin-system","modules"], "moderate"],
 "tests/test_offers.py": ["Tests the offers subsystem: daily caps, quiet hours, cooldowns, rule evaluation, accept/decline handling and routes.", ["test","offers","rate-limiting","scheduling"], "complex"],
 "tests/test_prompt_cache.py": ["Tests that prompt layout stays cache-friendly: fixed prompt first, stable transcript windows and per-model prompt handling.", ["test","prompt-caching","llm","context-window"], "complex"],
 "tests/test_untrusted_input.py": ["Tests that risky actions taken after reading outside text wait for approval, with taint tracked across tool calls.", ["test","security","untrusted-input","approval"], "moderate"],
};

// function summaries: key "file|name" -> [summary, tags]
const FN = {
 "sage/agent.py|explain_answer": ["Builds a concise explanation of a chat exchange from the model reply.", ["explanation","chat"]],
 "sage/agent.py|web_search_query": ["Derives a web search query from the user's message.", ["search","query-building"]],
 "sage/agent.py|update_context_pins": ["Updates the context items the user has pinned for later turns.", ["context-management","pins"]],
 "sage/agent.py|_is_smalltalk": ["Detects greetings and social check-ins so they skip tools and context lookup.", ["routing","smalltalk"]],
 "sage/agent.py|_context_item": ["Formats one context entry (pin, memory or message) for the prompt.", ["context-management","formatting"]],
 "sage/agent.py|_fit_context_content": ["Trims context content to fit the remaining character budget.", ["context-management","budget"]],
 "sage/agent.py|_relevant_context": ["Selects the memories and past messages most relevant to the current question within a character budget.", ["context-selection","retrieval","budget"]],
 "sage/agent.py|_queue_approval": ["Queues a tool action that needs the user's approval before it runs.", ["approval-gate","queue"]],
 "sage/agent.py|_tool_result_reply": ["Turns a tool result into the reply text shown to the user.", ["tool-loop","reply"]],
 "sage/agent.py|project_context": ["Assembles project-related context (tasks, assets, records) for a question.", ["context-management","projects"]],
 "sage/agent.py|_text_tool_calls": ["Parses tool calls that the model wrote as plain text instead of structured calls.", ["tool-loop","parsing"]],
 "sage/agent.py|_recover_invalid_tool_response": ["Recovers a usable reply when the model returns an invalid tool response.", ["tool-loop","error-recovery"]],
 "sage/agent.py|_direct_reply": ["Produces a reply without tools for simple messages.", ["reply","routing"]],
 "sage/agent.py|_stream_gate": ["Decides whether streamed model output may be shown before a risky step is cleared.", ["streaming","safety-gate"]],
 "sage/agent.py|_model_round": ["Runs one model call round and returns its output for the tool loop.", ["llm","tool-loop"]],
 "sage/agent.py|_started_tainted": ["Checks whether this turn already read outside text, which marks later risky actions for approval.", ["untrusted-input","taint"]],
 "sage/agent.py|_tool_loop": ["Runs the model-tool loop: executes requested tools, feeds results back and stops at approval gates or limits.", ["tool-loop","orchestration","approval-gate"]],
 "sage/agent.py|_window_start": ["Computes the transcript window start in whole blocks so the prompt prefix stays stable between turns.", ["prompt-caching","context-window"]],
 "sage/agent.py|_transcript": ["Builds the conversation messages sent to the model from the windowed history.", ["context-window","transcript"]],
 "sage/agent.py|_respond_with_documents": ["Answers a question using the documents attached to the conversation.", ["documents","reply"]],
 "sage/agent.py|respond": ["Main chat-turn entry point: classifies the message, gathers context, runs model rounds and the tool loop, then returns the reply.", ["entry-point","orchestration","chat"]],
 "sage/agent.py|resolve_tool_approval": ["Applies the user's approve or decline decision to a pending tool action.", ["approval-gate","tool-loop"]],
 "sage/code_output.py|extract_blocks": ["Pulls fenced code blocks out of a model answer.", ["code-extraction","parsing"]],
 "sage/code_output.py|save_answer": ["Saves the code blocks of an answer to files.", ["code-extraction","file-output"]],
 "sage/computer_tasks.py|_label": ["Builds a readable label for a computer task.", ["formatting","task-tracking"]],
 "sage/computer_tasks.py|get": ["Returns one computer task by id.", ["task-tracking","lookup"]],
 "sage/computer_tasks.py|finish_step": ["Marks a task step as finished and records its result.", ["task-tracking","state-management"]],
 "sage/computer_tasks.py|recover_on_startup": ["Finds tasks left unfinished by an earlier run and marks them recoverable.", ["recovery","startup"]],
 "sage/computer_tasks.py|recovery_context": ["Builds the context text used to resume a recoverable task.", ["recovery","context"]],
 "sage/engineering.py|calculate": ["Runs an engineering calculation from the given inputs.", ["engineering","calculations"]],
 "sage/engineering.py|asset_metadata": ["Collects metadata describing an engineering asset.", ["engineering","metadata"]],
 "sage/file_search.py|search_files": ["Walks the allowed roots and returns files whose names match the query.", ["file-search","filesystem"]],
 "sage/modules.py|_import": ["Imports a module entry file from a module folder.", ["plugin-system","import"]],
 "sage/modules.py|_load_one": ["Loads one module, registers its tools, routes and actions, and records the error for a broken module.", ["plugin-system","registry","error-isolation"]],
 "sage/modules.py|load": ["Loads all enabled modules from the module roots.", ["plugin-system","loader"]],
 "sage/modules.py|brief_lines": ["Returns brief-section lines contributed by modules.", ["plugin-system","brief"]],
 "sage/modules.py|offer_candidates": ["Returns offer candidates produced by module offer rules.", ["plugin-system","offers"]],
 "sage/tools.py|definitions": ["Lists the tool definitions visible to the model.", ["tool-registry","definitions"]],
 "sage/tools.py|_validate_schema_value": ["Checks one argument value against its schema type.", ["validation","schema"]],
 "sage/tools.py|explicit_tool_names": ["Finds tool names the user mentioned explicitly in a message.", ["tool-registry","matching"]],
 "sage/tools.py|definitions_for_query": ["Selects the tool definitions relevant to a user query.", ["tool-registry","selection"]],
 "sage/tools.py|permission": ["Returns the permission level required for a tool call.", ["permission-check","security"]],
 "sage/tools.py|check_plugin_code": ["Scans generated plugin code for disallowed patterns before it is used.", ["security","validation","plugin-system"]],
 "sage/tools.py|_create_plugin": ["Writes a new plugin from generated code after the safety checks.", ["plugin-system","code-generation"]],
 "sage/tools.py|execute": ["Executes a tool call and returns its result.", ["tool-execution","dispatch"]],
 "scripts/build-models.py|post": ["Sends a POST request to the local Ollama API.", ["ollama","http"]],
 "scripts/build-models.py|ask": ["Asks a local model a question, used to check a built model.", ["ollama","verification"]],
 "scripts/build-models.py|stored_prompt_state": ["Reads the stored prompt state of a built model.", ["ollama","prompt-state"]],
 "scripts/build-models.py|check": ["Verifies that built models match their current prompt definitions.", ["ollama","verification"]],
 "scripts/build-models.py|main": ["Entry point that builds, checks and unloads the local models.", ["entry-point","build-system"]],
};
const CL = {
 "sage/modules.py|Module": ["Base class for a loadable module, exposing its summary.", ["plugin-system","base-class"]],
 "sage/modules.py|API": ["Registration API handed to modules to add tools, routes, actions, brief sections, offer rules and guards.", ["plugin-system","api","registry"]],
 "tests/test_agent_tools.py|AgentToolTests": ["Test case covering agent tool routing, plugin tools, approvals and engineering helpers.", ["test","agent","tools"]],
 "tests/test_chat_explanation.py|ChatExplanationTests": ["Checks that chat explanations stay concise and reject empty or oversized exchanges.", ["test","chat"]],
 "tests/test_modules.py|ModuleTests": ["Tests module loading, the disable flag, broken-module isolation and the listing route.", ["test","plugin-system"]],
 "tests/test_modules.py|OctoprintModuleTests": ["Tests the OctoPrint module's status tool, status route and print guard.", ["test","plugin-system"]],
 "tests/test_offers.py|OffersBase": ["Shared setup helper for the offers test cases.", ["test","offers"]],
 "tests/test_offers.py|LimiterTests": ["Tests offer limits: daily cap, quiet hours, no repeats and decline/accept mute rules.", ["test","offers","rate-limiting"]],
 "tests/test_offers.py|RuleTests": ["Tests offer rules for unpushed commits, print failures and unrelated notes.", ["test","offers"]],
 "tests/test_offers.py|WordTests": ["Tests offer wording with and without the model-written sentence.", ["test","offers"]],
 "tests/test_offers.py|TickTests": ["Tests offer delivery ticks, accepting offers into tasks and retry behaviour.", ["test","offers","scheduling"]],
 "tests/test_prompt_cache.py|PromptLayoutTests": ["Tests that prompt sections are ordered so the fixed prompt remains a cacheable prefix.", ["test","prompt-caching","llm"]],
 "tests/test_prompt_cache.py|TranscriptWindowTests": ["Tests that the transcript window moves in blocks and respects the character budget.", ["test","context-window"]],
 "tests/test_prompt_cache.py|AgentPromptTests": ["Tests the prompts sent to the model, including conversation history and the feature switch.", ["test","prompt-caching","llm"]],
 "tests/test_untrusted_input.py|UntrustedTextTests": ["Tests that risky actions after reading outside text wait for approval.", ["test","security","untrusted-input"]],
};
const SEL_FN = {
 "sage/agent.py": ["explain_answer","web_search_query","update_context_pins","_is_smalltalk","_context_item","_fit_context_content","_relevant_context","_queue_approval","_tool_result_reply","project_context","_text_tool_calls","_recover_invalid_tool_response","_direct_reply","_stream_gate","_model_round","_started_tainted","_tool_loop","_window_start","_transcript","_respond_with_documents","respond","resolve_tool_approval"],
 "sage/code_output.py": ["extract_blocks","save_answer"],
 "sage/computer_tasks.py": ["_label","get","finish_step","recover_on_startup","recovery_context"],
 "sage/engineering.py": ["calculate","asset_metadata"],
 "sage/file_search.py": ["search_files"],
 "sage/modules.py": ["_import","_load_one","load","brief_lines","offer_candidates"],
 "sage/tools.py": ["definitions","_validate_schema_value","explicit_tool_names","definitions_for_query","permission","check_plugin_code","_create_plugin","execute"],
 "scripts/build-models.py": ["post","ask","stored_prompt_state","check","main"],
};
const SEL_CL = {
 "sage/modules.py": ["Module","API"],
 "tests/test_agent_tools.py": ["AgentToolTests"],
 "tests/test_chat_explanation.py": ["ChatExplanationTests"],
 "tests/test_modules.py": ["ModuleTests","OctoprintModuleTests"],
 "tests/test_offers.py": ["OffersBase","LimiterTests","RuleTests","WordTests","TickTests"],
 "tests/test_prompt_cache.py": ["PromptLayoutTests","TranscriptWindowTests","AgentPromptTests"],
 "tests/test_untrusted_input.py": ["UntrustedTextTests"],
};
const EXPORTED = new Set(["sage/agent.py|explain_answer","sage/agent.py|respond","sage/agent.py|resolve_tool_approval","sage/agent.py|project_context","sage/agent.py|update_context_pins",
 "sage/code_output.py|extract_blocks","sage/code_output.py|save_answer","sage/computer_tasks.py|get","sage/computer_tasks.py|finish_step","sage/computer_tasks.py|recover_on_startup","sage/computer_tasks.py|recovery_context",
 "sage/engineering.py|calculate","sage/engineering.py|asset_metadata","sage/file_search.py|search_files","sage/modules.py|load","sage/modules.py|brief_lines","sage/modules.py|offer_candidates","sage/modules.py|Module","sage/modules.py|API",
 "sage/tools.py|definitions","sage/tools.py|explicit_tool_names","sage/tools.py|definitions_for_query","sage/tools.py|permission","sage/tools.py|check_plugin_code","sage/tools.py|execute",
 "scripts/build-models.py|post","scripts/build-models.py|ask","scripts/build-models.py|stored_prompt_state","scripts/build-models.py|check","scripts/build-models.py|main"]);
const TESTED_BY = [
 ["sage/agent.py","tests/test_agent_tools.py"],["sage/agent.py","tests/test_chat_explanation.py"],["sage/agent.py","tests/test_prompt_cache.py"],["sage/agent.py","tests/test_untrusted_input.py"],
 ["sage/tools.py","tests/test_agent_tools.py"],["sage/tools.py","tests/test_untrusted_input.py"],
 ["sage/modules.py","tests/test_modules.py"],["sage/modules.py","tests/test_offers.py"],["sage/offers.py","tests/test_offers.py"],
];
const cx = (lines) => lines >= 100 ? "complex" : lines >= 30 ? "moderate" : "simple";
const ccx = (lines) => lines >= 200 ? "complex" : lines >= 40 ? "moderate" : "simple";

const nodes = [], edges = [];
const fileNodes = {};
const paths = input.batchFiles.map(f => f.path);
for (const f of input.batchFiles) {
  const r = byPath[f.path];
  const [summary, tags, cplx] = FILES[f.path];
  const fn = { id: "file:" + f.path, type: "file", name: f.path.split("/").pop(), filePath: f.path, summary, tags, complexity: cplx };
  if (f.path === "sage/modules.py") fn.tags = ["plugin-system","module-loader","registry","extensibility"];
  nodes.push(fn);
  for (const name of (SEL_FN[f.path] || [])) {
    const x = r.functions.find(q => q.name === name); if (!x) throw new Error("missing fn " + f.path + " " + name);
    const [s, t] = FN[f.path + "|" + name]; if (!s) throw new Error("no summary " + f.path + "|" + name);
    const id = "function:" + f.path + ":" + name;
    nodes.push({ id, type: "function", name, filePath: f.path, lineRange: [x.startLine, x.endLine], summary: s, tags: t, complexity: cx(x.endLine - x.startLine + 1) });
    edges.push({ source: fn.id, target: id, type: "contains", direction: "forward", weight: 1.0 });
    if (EXPORTED.has(f.path + "|" + name)) edges.push({ source: fn.id, target: id, type: "exports", direction: "forward", weight: 0.8 });
  }
  for (const name of (SEL_CL[f.path] || [])) {
    const c = r.classes.find(q => q.name === name); if (!c) throw new Error("missing class " + f.path + " " + name);
    const [s, t] = CL[f.path + "|" + name]; if (!s) throw new Error("no summary " + f.path + "|" + name);
    const id = "class:" + f.path + ":" + name;
    nodes.push({ id, type: "class", name, filePath: f.path, lineRange: [c.startLine, c.endLine], summary: s, tags: t, complexity: ccx(c.endLine - c.startLine + 1) });
    edges.push({ source: fn.id, target: id, type: "contains", direction: "forward", weight: 1.0 });
    if (EXPORTED.has(f.path + "|" + name)) edges.push({ source: fn.id, target: id, type: "exports", direction: "forward", weight: 0.8 });
  }
}
for (const p of paths) {
  for (const t of (input.batchImportData[p] || [])) edges.push({ source: "file:" + p, target: "file:" + t, type: "imports", direction: "forward", weight: 0.7 });
}
for (const [p, t] of TESTED_BY) edges.push({ source: "file:" + p, target: "file:" + t, type: "tested_by", direction: "forward", weight: 0.5 });

// Partition: sorted files, 2 parts
const sorted = [...paths].sort();
const parts = 2, size = Math.ceil(sorted.length / parts);
const ids = new Set(nodes.map(n => n.id));
const outs = [];
for (let k = 0; k < parts; k++) {
  const pf = new Set(sorted.slice(k * size, (k + 1) * size));
  const pn = nodes.filter(n => pf.has(n.filePath));
  const pnIds = new Set(pn.map(n => n.id));
  const pe = edges.filter(e => pnIds.has(e.source));
  for (const e of pe) if (e.source === e.target) throw new Error("self edge");
  outs.push({ nodes: pn, edges: pe });
  console.log("part", k + 1, "files", [...pf].join(","), "nodes", pn.length, "edges", pe.length);
}
// dangling check: targets must be in batch nodes or be file: refs known from batchImportData / tested_by
const known = new Set([...ids, ...paths.map(p => "file:" + p), ...Object.values(input.batchImportData).flat().map(p => "file:" + p), "file:sage/offers.py"]);
for (const e of edges) if (!known.has(e.target) || !known.has(e.source)) throw new Error("dangling " + JSON.stringify(e));
const importCount = edges.filter(e => e.type === "imports").length;
const expectedImports = Object.values(input.batchImportData).reduce((a, b) => a + b.length, 0);
console.log("imports", importCount, "expected", expectedImports, "totalNodes", nodes.length, "totalEdges", edges.length);
outs.forEach((o, i) => fs.writeFileSync(D + "/intermediate/batch-5-part-" + (i + 1) + ".json", JSON.stringify(o, null, 2)));
