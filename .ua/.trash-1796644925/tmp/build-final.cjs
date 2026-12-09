const fs=require('fs');
const g=JSON.parse(fs.readFileSync('.ua/intermediate/assembled-graph.json','utf8'));
const scan=JSON.parse(fs.readFileSync('.ua/intermediate/scan-result.json','utf8'));
const ft=new Set(['file','config','document','service','pipeline','table','schema','resource','endpoint']);
const by={
 core:'__init__ __main__ config db server routes events modules plugins agent llm llamacpp tools extra_tools code_output trust jobs autonomy commands computer_tasks file_search'.split(' '),
 proactive:'nudges offers ideas recall bench parts reminders scheduler planner presence telegram ack'.split(' '),
 memory:'memory knowledge library vault_io vault_projects chronicle capture entities evals feedback userprofile kaneo weather system_control research council'.split(' '),
 senses:'voice voice_util voiceprint voice_phone eyes outlook vscode'.split(' '),
 eng:'engineering openscad prototype schematic studio docqa paper_assistant pdftext scidoc scisummary'.split(' '),
};
const L=[
 ['layer:core-runtime','Core runtime','HTTP server, routing, event bus, LLM client, agent loop, tools, plugins, config and the SQLite layer.'],
 ['layer:proactive','Proactive and scheduling','Planner, scheduler, reminders, nudges, offers, daily ideas and Telegram delivery.'],
 ['layer:memory','Memory and knowledge','Memory, knowledge base, vault files, project archives, research and integrations that feed context.'],
 ['layer:senses','Voice and senses','Voice pipeline, phone voice, speaker identity, camera eyes, Outlook and VS Code links.'],
 ['layer:engineering','Engineering and documents','OpenSCAD, prototypes, schematics, studio, and scientific document reading.'],
 ['layer:addons','Add-ons','Optional modules: eyes, kaneo, octoprint, screen.'],
 ['layer:dashboard','Dashboard','Plain HTML, CSS and JavaScript served to the browser.'],
 ['layer:scripts','Scripts and deployment','Install, update, release and service scripts for Kali and Windows.'],
 ['layer:tests','Tests','Unit tests and fixtures for the Python and JavaScript code.']];
const layers=L.map(([id,name,description])=>({id,name,description,nodeIds:[]}));
const idx=Object.fromEntries(layers.map((l,i)=>[l.id,i]));
function layerOf(p){
 if(p.startsWith('tests/'))return 'layer:tests';
 if(p.startsWith('scripts/'))return 'layer:scripts';
 if(p.startsWith('sage/static/'))return 'layer:dashboard';
 if(p.startsWith('sage/addons/'))return 'layer:addons';
 const b=p.replace(/^sage\//,'').replace(/\.py$/,'');
 for(const[k,v]of Object.entries(by))if(v.includes(b))return {core:'layer:core-runtime',proactive:'layer:proactive',memory:'layer:memory',senses:'layer:senses',eng:'layer:engineering'}[k];
 return 'layer:core-runtime';
}
for(const n of g.nodes)if(ft.has(n.type))layers[idx[layerOf(n.filePath)]].nodeIds.push(n.id);
const id=p=>g.nodes.find(n=>ft.has(n.type)&&n.filePath===p).id;
const tour=[
 [1,'Entry point and config','Sage starts with python -m sage, which loads settings and opens the SQLite database before anything serves.',['sage/__main__.py','sage/config.py','sage/db.py']],
 [2,'The HTTP server and routing','server.py hosts the dashboard and the JSON API; routes.py and modules.py dispatch requests to feature code.',['sage/server.py','sage/routes.py','sage/modules.py']],
 [3,'The event bus','events.py publishes events that the dashboard receives through server-sent events, so the UI and Telegram react live.',['sage/events.py']],
 [4,'Chat, agent and tools','The agent loop calls the LLM client and a registry of tools; commands.py answers common requests deterministically before the model.',['sage/agent.py','sage/llm.py','sage/tools.py','sage/commands.py']],
 [5,'Plugins and trust','Plugins extend the tool set and ask for confirmation before each run, guarded by the trust rules.',['sage/plugins.py','sage/trust.py','sage/extra_tools.py']],
 [6,'Planning and scheduling','The planner turns goals into tasks and the scheduler runs timed actions such as reminders, nudges and the daily ideas job.',['sage/planner.py','sage/scheduler.py','sage/reminders.py']],
 [7,'Proactive Sage','Nudges, offers and daily ideas speak up on their own and deliver choices through Telegram.',['sage/nudges.py','sage/offers.py','sage/ideas.py','sage/telegram.py']],
 [8,'Memory and knowledge','Memory, the knowledge base and the vault give Sage context; recall surfaces past lessons.',['sage/memory.py','sage/knowledge.py','sage/recall.py','sage/vault_io.py']],
 [9,'Engineering tools','OpenSCAD design generation with render repair, prototypes, schematics and the studio.',['sage/openscad.py','sage/prototype.py','sage/schematic.py','sage/studio.py']],
 [10,'Voice and senses','The voice pipeline, phone voice and eyes give Sage ears and sight.',['sage/voice.py','sage/voice_phone.py','sage/eyes.py']],
 [11,'The dashboard','Static JavaScript renders chat, planner and the presence orb with no build step.',['sage/static/index.html','sage/static/app.js','sage/static/planner.js','sage/static/presence.js']],
 [12,'Deployment and tests','Scripts install and update Sage on Kali and Windows, and the tests guard the code.',['scripts/install-kali.sh','scripts/update-kali.sh','tests/test_static_syntax.py']]
].map(([order,title,description,ps])=>({order,title,description,nodeIds:ps.map(id)}));
const graph={version:'1.0.0',project:{name:'Sage',languages:scan.languages,frameworks:[],description:scan.description,analyzedAt:new Date().toISOString(),gitCommitHash:process.argv[2]},nodes:g.nodes,edges:g.edges,layers,tour};
fs.writeFileSync('.ua/intermediate/assembled-graph.json',JSON.stringify(graph));
console.log(layers.map(l=>l.name+':'+l.nodeIds.length).join(', '));
