const fs = require('fs');
const ua = 'C:/Github Sage/SAGE/.ua';
const extract = JSON.parse(fs.readFileSync(ua + '/tmp/ua-file-extract-results-4.json', 'utf8')).results;
const batches = JSON.parse(fs.readFileSync(ua + '/intermediate/batches.json', 'utf8')).batches;
const batch = batches.find(b => b.batchIndex === 4);
const imports = batch.batchImportData;
const neighbor = batch.neighborMap || {};

const F = {
'sage/autonomy.py': {
  summary: 'Autonomous background actions: queues vault change reviews, records project corrections, and runs event-triggered jobs.',
  tags: ['autonomy', 'event-handler', 'background-jobs', 'vault'],
  syms: [
    { kind: 'function', name: 'queue_vault_change_reviews', summary: 'Queues review work for vault changes so they are checked before they take effect.', tags: ['vault', 'review', 'background-jobs'], complexity: 'moderate' },
    { kind: 'function', name: 'capture_project_correction', summary: 'Records a user correction against a project so later runs can learn from it.', tags: ['learning', 'project-memory', 'utility'], complexity: 'simple' },
    { kind: 'function', name: 'run_event_job', summary: 'Runs the autonomous job triggered by an event, dispatching on the event kind.', tags: ['event-handler', 'background-jobs', 'autonomy'], complexity: 'moderate' }
  ]
},
'sage/council.py': {
  summary: 'Multi-seat council that runs solver, skeptic, verifier and judge passes over a problem, checks computed claims, and writes a report; exposes start, cancel and describe entry points.',
  tags: ['orchestration', 'llm-client', 'background-jobs', 'api-handler'],
  syms: [
    { kind: 'class', name: '_Council', summary: 'Holds one council run state and drives its seats through passes until the problem settles, stalls, or runs out of time.', tags: ['orchestration', 'state-machine', 'llm-client'], complexity: 'complex' },
    { kind: 'function', name: '_evaluate', summary: 'Combines the judge verdict and the computed checks to decide whether a pass is settled.', tags: ['validation', 'llm-client', 'orchestration'], complexity: 'moderate' },
    { kind: 'function', name: 'safe_eval', summary: 'Evaluates plain arithmetic for calculator checks and rejects anything else.', tags: ['validation', 'security', 'utility'], complexity: 'moderate' },
    { kind: 'function', name: 'run_job', summary: 'Background job entry point that runs a council to completion and saves its report.', tags: ['background-jobs', 'orchestration', 'job-runner'], complexity: 'moderate' },
    { kind: 'function', name: 'start', summary: 'Validates a council request and queues it as a background job.', tags: ['api-handler', 'background-jobs', 'validation'], complexity: 'moderate' },
    { kind: 'function', name: 'describe', summary: 'Builds the display description of a council run.', tags: ['serialization', 'utility', 'orchestration'], complexity: 'moderate' }
  ]
},
'sage/jobs.py': {
  summary: 'Background job runner covering reflection, learning, research, code-project, paper and task jobs, plus a worker loop that dispatches queued work.',
  tags: ['job-runner', 'worker', 'background-jobs', 'service'],
  syms: [
    { kind: 'function', name: 'reflect', summary: 'Runs a reflection pass over recent activity and writes what it learns back to memory.', tags: ['learning', 'memory', 'background-jobs'], complexity: 'complex' },
    { kind: 'function', name: 'run_project_paper', summary: 'Builds a project paper from gathered evidence and measurement plots as a background job.', tags: ['documentation', 'background-jobs', 'data-pipeline'], complexity: 'moderate' },
    { kind: 'function', name: 'run_code_project', summary: 'Runs the code-project job that generates and tests code for a project.', tags: ['code-generation', 'background-jobs', 'job-runner'], complexity: 'moderate' },
    { kind: 'function', name: 'run_learning', summary: 'Runs the learning job that extracts lessons from recent interactions.', tags: ['learning', 'background-jobs', 'job-runner'], complexity: 'moderate' },
    { kind: 'function', name: '_run_job', summary: 'Dispatches a queued job to its handler based on the job kind.', tags: ['job-dispatch', 'background-jobs', 'orchestration'], complexity: 'complex' },
    { kind: 'function', name: 'worker', summary: 'Long-running loop that pulls queued jobs and runs them.', tags: ['worker', 'background-jobs', 'service'], complexity: 'moderate' }
  ]
},
'sage/llm.py': {
  summary: 'Local LLM client layer for Ollama and llama.cpp: streaming chat, prompt assembly and context fitting, lane routing, speed statistics, and interruptible background requests.',
  tags: ['llm-client', 'streaming', 'service', 'context-management'],
  syms: [
    { kind: 'function', name: 'chat_stream', summary: 'Streams a chat completion from the selected backend, yielding tokens and honouring cancellation.', tags: ['llm-client', 'streaming', 'api-handler'], complexity: 'complex' },
    { kind: 'function', name: 'chat_message', summary: 'Sends a chat request and returns the complete assistant message, including any tool calls.', tags: ['llm-client', 'tool-use', 'api-handler'], complexity: 'complex' },
    { kind: 'function', name: '_llamacpp_stream', summary: 'Streams completions from a llama.cpp server and parses its incremental output.', tags: ['streaming', 'llm-client', 'parser'], complexity: 'complex' },
    { kind: 'function', name: '_background_request', summary: 'Runs low-priority background LLM requests that yield to interactive chat.', tags: ['llm-client', 'background-jobs', 'scheduling'], complexity: 'complex' },
    { kind: 'function', name: '_fit_conversation', summary: 'Trims conversation history so it fits the model context window.', tags: ['context-management', 'llm-client', 'utility'], complexity: 'moderate' },
    { kind: 'function', name: 'status', summary: 'Reports backend, model and speed status for the dashboard.', tags: ['monitoring', 'serialization', 'llm-client'], complexity: 'moderate' },
    { kind: 'class', name: 'StreamCancel', summary: 'Cooperative cancellation flag for an in-flight streamed response.', tags: ['concurrency', 'utility', 'streaming'], complexity: 'simple' }
  ]
},
'sage/openscad.py': {
  summary: 'OpenSCAD design service: generates and revises .scad models, renders STL and preview images, runs visual review loops, and produces dimensioned technical drawings as versioned saves.',
  tags: ['cad', 'code-generation', 'service', 'versioning'],
  syms: [
    { kind: 'function', name: '_render', summary: 'Runs the OpenSCAD executable to produce the STL and preview output for a model version.', tags: ['cad', 'subprocess', 'build-system'], complexity: 'moderate' },
    { kind: 'function', name: '_visual_review', summary: 'Asks a vision-capable model to review rendered views of a model and report problems.', tags: ['cad', 'llm-client', 'review'], complexity: 'moderate' },
    { kind: 'function', name: '_review_and_revise', summary: 'Runs review and revise cycles on a generated model, saving each result as a new version.', tags: ['cad', 'review', 'versioning'], complexity: 'moderate' },
    { kind: 'function', name: 'create_design', summary: 'Creates a new OpenSCAD design from a prompt and saves it as the first version.', tags: ['cad', 'code-generation', 'api-handler'], complexity: 'moderate' },
    { kind: 'function', name: 'revise_design', summary: 'Revises an existing design from a prompt and saves the result as a new immutable version.', tags: ['cad', 'versioning', 'code-generation'], complexity: 'moderate' },
    { kind: 'function', name: 'create_technical_drawing', summary: 'Produces an orthographic technical drawing with dimensions for a model version.', tags: ['cad', 'documentation', 'drawing'], complexity: 'complex' }
  ]
},
'sage/prototype.py': {
  summary: 'Prototype package builder: an LLM-generated plan is validated, then turned into schematic, OpenSCAD and firmware artifacts saved as immutable versions.',
  tags: ['prototyping', 'code-generation', 'validation', 'service'],
  syms: [
    { kind: 'function', name: '_validate_plan', summary: 'Validates a generated prototype plan for duplicate references, quantities and structure.', tags: ['validation', 'prototyping', 'data-model'], complexity: 'moderate' },
    { kind: 'function', name: '_generate_package', summary: 'Generates the schematic, CAD and firmware artifacts for a validated prototype plan.', tags: ['code-generation', 'prototyping', 'orchestration'], complexity: 'moderate' },
    { kind: 'function', name: '_prepare_artifacts', summary: 'Prepares the generated outputs into the artifact package stored for a version.', tags: ['prototyping', 'serialization', 'utility'], complexity: 'moderate' },
    { kind: 'function', name: 'create_design', summary: 'Creates a prototype package from a request and saves its first version.', tags: ['prototyping', 'api-handler', 'versioning'], complexity: 'moderate' },
    { kind: 'function', name: 'revise_design', summary: 'Revises a prototype package and saves the result as a new version.', tags: ['prototyping', 'versioning', 'code-generation'], complexity: 'moderate' }
  ]
},
'sage/research.py': {
  summary: 'Web search and page text fetching, with a small HTML parser for search results and a relevance filter for the returned pages.',
  tags: ['research', 'web-search', 'web-scraping', 'utility'],
  syms: [
    { kind: 'class', name: 'SearchParser', summary: 'HTMLParser subclass that pulls result links and snippets out of search-engine HTML.', tags: ['web-scraping', 'parser', 'research'], complexity: 'moderate' },
    { kind: 'function', name: 'search', summary: 'Runs a web search and returns the parsed result entries.', tags: ['research', 'web-search', 'utility'], complexity: 'moderate' },
    { kind: 'function', name: 'search_with_config', summary: 'Runs search using the configured endpoint and relevance filter.', tags: ['research', 'configuration', 'web-search'], complexity: 'moderate' },
    { kind: 'function', name: 'fetch_text', summary: 'Downloads a page and extracts its readable text.', tags: ['web-scraping', 'research', 'utility'], complexity: 'simple' }
  ]
},
'sage/routes.py': {
  summary: 'HTTP route table: GET and POST handlers that dispatch API requests to the feature modules.',
  tags: ['api-handler', 'routing', 'entry-point', 'http'],
  syms: [
    { kind: 'function', name: 'get', summary: 'Handles GET API routes, dispatching each path to the feature module that serves it.', tags: ['api-handler', 'routing', 'entry-point'], complexity: 'moderate' },
    { kind: 'function', name: 'post', summary: 'Handles POST API routes, dispatching writes to their feature modules.', tags: ['api-handler', 'routing', 'http'], complexity: 'moderate' }
  ]
},
'sage/schematic.py': {
  summary: 'Circuit schematic generator: validates component and wire specs with anchor resolution, renders SVG, and saves schematic versions.',
  tags: ['schematic', 'validation', 'code-generation', 'service'],
  syms: [
    { kind: 'function', name: '_validate_spec', summary: 'Validates a schematic spec: components, symbols, pins and wires, returning the problems found.', tags: ['validation', 'schematic', 'data-model'], complexity: 'complex' },
    { kind: 'function', name: '_generate_spec', summary: 'Asks the model for a schematic spec and parses its reply into the spec format.', tags: ['code-generation', 'llm-client', 'schematic'], complexity: 'moderate' },
    { kind: 'function', name: '_resolve_anchor', summary: 'Resolves a wire endpoint name to a component pin, accepting common spelling variants.', tags: ['validation', 'schematic', 'utility'], complexity: 'moderate' },
    { kind: 'function', name: '_render_svg', summary: 'Renders a validated schematic spec to an SVG drawing.', tags: ['rendering', 'svg', 'schematic'], complexity: 'moderate' },
    { kind: 'function', name: 'revise_design', summary: 'Revises a schematic from a prompt and saves the result as a new version.', tags: ['schematic', 'versioning', 'code-generation'], complexity: 'moderate' }
  ]
},
'sage/studio.py': {
  summary: 'Document and spreadsheet studio: stores documents, lints LaTeX, prose and sheets, runs AI review, compiles LaTeX, and imports or exports DOCX, XLSX, CSV and PDF files.',
  tags: ['document-processing', 'validation', 'file-conversion', 'api-handler'],
  syms: [
    { kind: 'function', name: 'lint_latex', summary: 'Checks LaTeX source for mismatched environments, missing or duplicate labels, and unescaped characters.', tags: ['validation', 'latex', 'linting'], complexity: 'complex' },
    { kind: 'function', name: 'lint_doc', summary: 'Checks prose for style issues such as long sentences, skipping code blocks.', tags: ['linting', 'documents', 'validation'], complexity: 'moderate' },
    { kind: 'function', name: 'lint_sheet', summary: 'Checks spreadsheet cells for computed errors, text in numeric columns and bad sums.', tags: ['linting', 'spreadsheet', 'validation'], complexity: 'moderate' },
    { kind: 'function', name: 'review', summary: 'Combines local lint notes with optional model notes into one review result.', tags: ['review', 'linting', 'llm-client'], complexity: 'moderate' },
    { kind: 'function', name: 'compile_latex', summary: 'Compiles LaTeX with a local engine in a temporary folder and returns the PDF and parsed errors.', tags: ['latex', 'build-system', 'subprocess'], complexity: 'moderate' },
    { kind: 'function', name: 'export_docx', summary: 'Exports a document to a Word file.', tags: ['file-conversion', 'documents', 'export'], complexity: 'moderate' },
    { kind: 'function', name: 'import_docx', summary: 'Imports headings, bold text and lists from a Word file, refusing unsafe archives.', tags: ['file-conversion', 'security', 'documents'], complexity: 'moderate' },
    { kind: 'function', name: 'extract_pdf_pages', summary: 'Extracts the text of each page from a PDF file.', tags: ['file-conversion', 'pdf', 'parser'], complexity: 'moderate' },
    { kind: 'function', name: 'route_post', summary: 'Handles POST routes for documents, sheets, reviews, compilation and imports.', tags: ['api-handler', 'routing', 'documents'], complexity: 'moderate' }
  ]
},
'tests/test_council.py': {
  summary: 'Tests council behaviour: calculator and check evaluation, pass limits, cancellation, resume after interruption, and route integration.',
  tags: ['test', 'council', 'orchestration'],
  syms: [
    { kind: 'class', name: 'CouncilTests', summary: 'Test case for council settling, stall detection, cancellation, resume and route behaviour.', tags: ['test', 'council', 'orchestration'], complexity: 'moderate' }
  ]
},
'tests/test_openscad.py': {
  summary: 'Tests OpenSCAD versioning, error context, AI revision, schematic-first analysis, drawing output and API routes.',
  tags: ['test', 'cad', 'versioning'],
  syms: [
    { kind: 'class', name: 'OpenScadTests', summary: 'Test case covering OpenSCAD design versions, revisions, drawings, image context and HTTP routes.', tags: ['test', 'cad', 'versioning'], complexity: 'moderate' }
  ]
},
'tests/test_prototype.py': {
  summary: 'Tests prototype plan validation, package versioning, artifact generation and mesh path safety.',
  tags: ['test', 'prototyping', 'validation'],
  syms: [
    { kind: 'class', name: 'PrototypeTests', summary: 'Test case covering plan validation, immutable package versions, artifact routes and prompt limits.', tags: ['test', 'prototyping', 'validation'], complexity: 'moderate' }
  ]
},
'tests/test_routing_eval.py': {
  summary: 'Routing evaluation tests that check the recorded accuracy bar, lane grading and live-mode timing with stubbed models.',
  tags: ['test', 'evaluation', 'routing'],
  syms: [
    { kind: 'class', name: 'RoutingEvalTests', summary: 'Test case for routing accuracy, lane mapping and timing with stubbed models.', tags: ['test', 'evaluation', 'routing'], complexity: 'moderate' }
  ]
},
'tests/test_schematic.py': {
  summary: 'Schematic tests covering rendering, anchor validation, correction retries, sloppy-pin repair and HTTP routes.',
  tags: ['test', 'schematic', 'validation'],
  syms: [
    { kind: 'class', name: 'SchematicTests', summary: 'Test case for schematic rendering, anchor and wire validation, retries and routes.', tags: ['test', 'schematic', 'validation'], complexity: 'moderate' }
  ]
},
'tests/test_studio.py': {
  summary: 'Studio tests covering document storage, LaTeX and sheet checks, AI review, office file round trips and LaTeX compilation.',
  tags: ['test', 'document-processing', 'file-conversion'],
  syms: [
    { kind: 'class', name: 'OfficeFileTests', summary: 'Test case for DOCX, XLSX, CSV and PDF import and export round trips and refusal of unsafe files.', tags: ['test', 'file-conversion', 'documents'], complexity: 'moderate' }
  ]
}
};

const TEST_PREFIX = 'tests/';
const SRC = {};
for (const r of extract) SRC[r.path] = r;
const batchFiles = batch.files;
const nodes = [];
const edges = [];
const idOf = {};

function cx(lines) { return lines <= 50 ? 'simple' : lines <= 200 ? 'moderate' : 'complex'; }

for (const bf of batchFiles) {
  const p = bf.path;
  const spec = F[p];
  if (!spec) throw new Error('no spec for ' + p);
  const r = SRC[p];
  if (!r) throw new Error('no extraction result for ' + p);
  const fileId = 'file:' + p;
  nodes.push({ id: fileId, type: 'file', name: p.split('/').pop(), filePath: p, summary: spec.summary, tags: spec.tags, complexity: cx(r.nonEmptyLines) });
  for (const s of spec.syms) {
    const pool = s.kind === 'class' ? (r.classes || []) : (r.functions || []);
    const hit = pool.find(x => x.name === s.name);
    if (!hit) throw new Error('symbol not found: ' + p + ':' + s.name);
    const id = (s.kind === 'class' ? 'class:' : 'function:') + p + ':' + s.name;
    nodes.push({ id, type: s.kind === 'class' ? 'class' : 'function', name: s.name, filePath: p, lineRange: [hit.startLine, hit.endLine], summary: s.summary, tags: s.tags, complexity: s.complexity });
    edges.push({ source: fileId, target: id, type: 'contains', direction: 'forward', weight: 1.0 });
    if (!s.name.startsWith('_') && !p.startsWith(TEST_PREFIX)) {
      edges.push({ source: fileId, target: id, type: 'exports', direction: 'forward', weight: 0.8 });
    }
  }
}

// imports: 1:1 from batchImportData
for (const [src, targets] of Object.entries(imports)) {
  for (const t of targets) edges.push({ source: 'file:' + src, target: 'file:' + t, type: 'imports', direction: 'forward', weight: 0.7 });
}

// tested_by: production -> test
const pairs = [
  ['sage/council.py', 'tests/test_council.py'],
  ['sage/openscad.py', 'tests/test_openscad.py'],
  ['sage/prototype.py', 'tests/test_prototype.py'],
  ['sage/llm.py', 'tests/test_routing_eval.py'],
  ['sage/schematic.py', 'tests/test_schematic.py'],
  ['sage/studio.py', 'tests/test_studio.py']
];
for (const [prod, test] of pairs) edges.push({ source: 'file:' + prod, target: 'file:' + test, type: 'tested_by', direction: 'forward', weight: 0.5 });

// Validation of tags / summaries / no dup / no self edges
const ids = new Set();
for (const n of nodes) {
  if (ids.has(n.id)) throw new Error('dup ' + n.id);
  ids.add(n.id);
  if (!n.summary) throw new Error('empty summary ' + n.id);
  if (!n.tags || n.tags.length < 3 || n.tags.length > 5) throw new Error('tag count ' + n.id);
}
for (const e of edges) if (e.source === e.target) throw new Error('self edge ' + e.source);

// Split
const sorted = batchFiles.map(f => f.path).sort();
const parts = Math.ceil(Math.max(nodes.length / 60, edges.length / 120));
const size = Math.ceil(sorted.length / parts);
const knownFiles = new Set([...batchFiles.map(f => f.path), ...Object.keys(imports), ...Object.values(imports).flat(), ...Object.keys(neighbor), ...Object.values(neighbor).flat().map(n => n.path)]);
const outDir = ua + '/intermediate';
fs.mkdirSync(outDir, { recursive: true });
const summary = [];
for (let k = 0; k < parts; k++) {
  const files = new Set(sorted.slice(k * size, (k + 1) * size));
  const pNodes = nodes.filter(n => files.has(n.filePath));
  const pIds = new Set(pNodes.map(n => n.id));
  const pEdges = edges.filter(e => pIds.has(e.source));
  for (const e of pEdges) {
    const okT = pIds.has(e.target) || (e.target.startsWith('file:') && knownFiles.has(e.target.slice(5)));
    if (!okT) throw new Error('dangling target in part ' + (k + 1) + ': ' + e.source + ' -> ' + e.target);
  }
  const name = parts === 1 ? 'batch-4.json' : 'batch-4-part-' + (k + 1) + '.json';
  fs.writeFileSync(outDir + '/' + name, JSON.stringify({ nodes: pNodes, edges: pEdges }, null, 2));
  summary.push(name + ': nodes=' + pNodes.length + ' edges=' + pEdges.length);
}
console.log('total nodes', nodes.length, 'edges', edges.length, 'imports', edges.filter(e => e.type === 'imports').length, 'expected imports', Object.values(imports).reduce((a, v) => a + v.length, 0));
console.log(summary.join('\n'));
