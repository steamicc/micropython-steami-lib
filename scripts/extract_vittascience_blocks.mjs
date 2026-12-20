// Node 22+. Serve the interfaces checkout on localhost and start Chrome with
// a local DevTools port. Write the fixture to stdout.
import { execFileSync } from 'node:child_process';
import { setTimeout as sleep } from 'node:timers/promises';

const interfaces = process.argv[2];
if (!interfaces) throw new Error('Usage: node scripts/extract_vittascience_blocks.mjs <interfaces checkout>');
const git = (...args) => execFileSync('git', ['-C', interfaces, ...args], { encoding: 'utf8' }).trim();
const commit = git('rev-parse', 'HEAD');
if (git('status', '--porcelain')) throw new Error('The interfaces checkout must be clean');

const page = new URL(process.env.STEAMI_URL ?? 'http://127.0.0.1:8000/steami/');
const devtools = new URL(process.env.CHROME_DEVTOOLS_URL ?? 'http://127.0.0.1:9222');
for (const url of [page, devtools]) {
  if (url.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)) {
    throw new Error('The extractor requires local HTTP services');
  }
}

async function extract() {
  const blockPattern = /^(display|io|sensors|communication)_steami_/;
  // Block types only: a toolbox also names its categories, by strings under keys such as
  // subCategoryId or toolboxitemid (communication_steami_radio looks like a block type).
  function collect(value) {
    if (typeof value === 'string') return [value];
    return Object.entries(value ?? {})
      .filter(([key]) => !/id$/i.test(key))
      .flatMap(([, child]) => collect(child));
  }
  function blockTypes(toolbox) {
    return [...new Set(collect(toolbox).filter(type => blockPattern.test(type)))].sort();
  }

  const ready = () => typeof Blockly !== 'undefined' && Blockly.getMainWorkspace()?.getAllBlocks &&
    typeof TOOLBOX_VITTASCIENCE_CONTENT !== 'undefined' &&
    typeof TOOLBOX_SCRATCH_CONTENT !== 'undefined' &&
    (Blockly.Blocks.sensors_steami_microphoneLevel || Blockly.Blocks.sensors_steami_getSoundLevel) &&
    (Blockly.Blocks.display_steami_show || Blockly.Blocks.display_steami_refreshScreen);
  const deadline = Date.now() + 40000;
  while (!ready() && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  if (!ready()) throw new Error('STeaMi Blockly did not initialize at ' + location.href);

  const vitta = blockTypes(TOOLBOX_VITTASCIENCE_CONTENT);
  const scratch = blockTypes(TOOLBOX_SCRATCH_CONTENT);
  // The golden covers the blocks of both toolboxes. A block found in one toolbox only is
  // logged (the Vittascience toolbox of the beta has more blocks than the Scratch one).
  const blocks = [...new Set([...vitta, ...scratch])].sort();
  if (!blocks.length) throw new Error('No STeaMi block in the toolboxes');
  const notes = [];
  const single = {
    vittascienceOnly: vitta.filter(type => !scratch.includes(type)),
    scratchOnly: scratch.filter(type => !vitta.includes(type)),
  };
  if (single.vittascienceOnly.length || single.scratchOnly.length) {
    notes.push('STeaMi blocks found in a single toolbox: ' + JSON.stringify(single));
  }

  const workspace = new Blockly.Workspace();
  function combinations(block) {
    let cases = [{}];
    for (const input of block.inputList) {
      for (const field of input.fieldRow) {
        if (field.name && typeof field.getOptions === 'function') {
          cases = cases.flatMap(fields => field.getOptions().map(
            ([, value]) => ({...fields, [field.name]: value}),
          ));
        }
      }
    }
    return cases;
  }

  try {
    const extractions = {};
    for (const type of blocks) {
      const block = workspace.newBlock(type);
      extractions[type] = combinations(block).map(fields => {
        for (const [name, value] of Object.entries(fields)) block.setFieldValue(value, name);
        Blockly.Python.init(workspace);
        const generated = Blockly.Python.blockToCode(block);
        const body = Array.isArray(generated) ? 'result = ' + generated[0] + '\n' : generated;
        if (!body?.trim()) throw new Error('Empty Python for ' + type);
        return {fields, python: Blockly.Python.finish(body).trim() + '\n'};
      });
      block.dispose();
    }
    // The names of the editor before the Vittascience beta, then the beta's.
    const mic = Blockly.Blocks.sensors_steami_microphoneLevel
      ? workspace.newBlock('sensors_steami_microphoneLevel')
      : workspace.newBlock('sensors_steami_getSoundLevel');
    if (mic.getField('METHOD')) mic.setFieldValue('read', 'METHOD'); // the beta's block picks read()
    const screen = workspace.newBlock(
      Blockly.Blocks.display_steami_show ? 'display_steami_show' : 'display_steami_refreshScreen');
    Blockly.Python.init(workspace);
    const reading = Blockly.Python.blockToCode(mic)[0];
    const show = Blockly.Python.blockToCode(screen);
    const combined = Blockly.Python.finish('result = ' + reading + '\n' + show).trim() + '\n';
    return {result: {visible: blocks.length, extractions, combined}, notes};
  } finally {
    workspace.dispose();
  }
}

for (let attempt = 0; ; attempt++) {
  try {
    const ready = await fetch(new URL('/json/version', devtools), {signal: AbortSignal.timeout(1000)});
    if (ready.ok) break;
  } catch (error) {
    if (attempt === 39) throw error;
  }
  if (attempt === 39) throw new Error('Chrome DevTools did not start');
  await sleep(250);
}

const target = new URL('/json/new', devtools);
target.search = page.href;
const response = await fetch(target, {method: 'PUT', signal: AbortSignal.timeout(5000)});
if (!response.ok) throw new Error('Chrome DevTools HTTP ' + response.status);
const tab = await response.json();
const ws = new WebSocket(tab.webSocketDebuggerUrl);
try {
  const result = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Blockly extraction timed out')), 50000);
    const finish = (error, value) => {
      clearTimeout(timer);
      if (error) reject(error);
      else resolve(value);
    };
    ws.addEventListener('open', () => ws.send(JSON.stringify({
      id: 1,
      method: 'Runtime.evaluate',
      params: {expression: '(' + extract.toString() + ')()', awaitPromise: true, returnByValue: true},
    })), {once: true});
    ws.addEventListener('error', () => finish(new Error('Chrome DevTools connection failed')), {once: true});
    ws.addEventListener('message', event => {
      const reply = JSON.parse(event.data);
      if (reply.id !== 1) return;
      const error = reply.error ?? reply.result?.exceptionDetails;
      finish(error && new Error(error.exception?.description ?? error.message ?? error.text),
        reply.result?.result?.value);
    });
  });
  if (!result) throw new Error('Chrome returned no extraction');
  for (const note of result.notes) console.error(note);
  console.log(JSON.stringify({interfaces_commit: commit, ...result.result}, null, 2));
} finally {
  ws.close();
  await fetch(new URL('/json/close/' + tab.id, devtools), {signal: AbortSignal.timeout(5000)});
}
