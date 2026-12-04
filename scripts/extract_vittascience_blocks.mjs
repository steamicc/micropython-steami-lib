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
  function collect(value) {
    return typeof value === 'string' ? [value] : Object.values(value ?? {}).flatMap(collect);
  }
  function blockTypes(toolbox) {
    return [...new Set(collect(toolbox).filter(type => blockPattern.test(type)))].sort();
  }

  const ready = () => typeof Blockly !== 'undefined' && Blockly.getMainWorkspace()?.getAllBlocks &&
    typeof TOOLBOX_VITTASCIENCE_CONTENT !== 'undefined' &&
    typeof TOOLBOX_SCRATCH_CONTENT !== 'undefined' &&
    Blockly.Blocks.sensors_steami_microphoneLevel;
  const deadline = Date.now() + 40000;
  while (!ready() && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  if (!ready()) throw new Error('STeaMi Blockly did not initialize at ' + location.href);

  const vitta = blockTypes(TOOLBOX_VITTASCIENCE_CONTENT);
  const scratch = blockTypes(TOOLBOX_SCRATCH_CONTENT);
  if (!vitta.length || JSON.stringify(vitta) !== JSON.stringify(scratch)) {
    throw new Error('STeaMi blocks differ between toolboxes: ' + JSON.stringify({vitta, scratch}));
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
    for (const type of vitta) {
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
    const mic = workspace.newBlock('sensors_steami_microphoneLevel');
    const screen = workspace.newBlock('display_steami_show');
    Blockly.Python.init(workspace);
    const reading = Blockly.Python.blockToCode(mic)[0];
    const show = Blockly.Python.blockToCode(screen);
    const combined = Blockly.Python.finish('result = ' + reading + '\n' + show).trim() + '\n';
    return {visible: vitta.length, extractions, combined};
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
  console.log(JSON.stringify({interfaces_commit: commit, ...result}, null, 2));
} finally {
  ws.close();
  await fetch(new URL('/json/close/' + tab.id, devtools), {signal: AbortSignal.timeout(5000)});
}
