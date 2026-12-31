// video-digest – Sandbox Tests (n8n Workflow SDK source). Recreate with the n8n MCP create_workflow_from_code,
// or export JSON from the n8n editor. Placeholders: YOUR_GITHUB_USER, YOUR_BRAIN_REPO, the Telegram chat id.
import { workflow, node, trigger, placeholder, newCredential, ifElse, switchCase, expr } from '@n8n/workflow-sdk';

const B = "$('Receive Sandbox Message').first().json.body";
const Q = 'video-digest/test-queue';
// Notices without buttons are HTML: a lone _ or * cannot break them; & and < are escaped.
const HTML = ".replace(/&/g, '&amp;').replace(/</g, '&lt;')";
const ghCred = { githubApi: newCredential('GitHub') };
const tgCred = { telegramApi: newCredential('Telegram') };
const chatId = placeholder('Your Telegram chat id');

const receive = trigger({
  type: 'n8n-nodes-base.webhook', version: 2.2,
  config: {
    name: 'Receive Sandbox Message',
    parameters: { httpMethod: 'POST', path: 'video-digest/sandbox', authentication: 'headerAuth', responseMode: 'onReceived', options: {} },
    credentials: { httpHeaderAuth: newCredential('IGD Secret Header (X-IGD-Secret)') }
  }
});

const route = switchCase({ version: 3.2, config: { name: 'Route Kind', parameters: { mode: 'rules', rules: { values: [{ outputKey: 'waiting', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.body.kind }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'waiting' }], combinator: 'and' } }, { outputKey: 'login', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.body.kind }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'login' }], combinator: 'and' } }, { outputKey: 'result', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.body.kind }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'result' }], combinator: 'and' } }, { outputKey: 'error', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.body.kind }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'error' }], combinator: 'and' } }] } } } });

// ---- waiting: Run all / Not now
const askRunAll = node({
  type: 'n8n-nodes-base.telegram', version: 1.2,
  config: {
    name: 'Ask Run All',
    parameters: {
      resource: 'message', operation: 'sendAndWait', chatId,
      message: expr("🧪 *Tools waiting to be tried* ({{ $json.body.items.length }}). Your PC is on.\n\n{{ $json.body.items.map(i => '• ' + i.tool + ': ' + (i.verdict === 'test' ? 'ready to try' : i.verdict === 'skip' ? 'not worth trying' : 'needs something first') + (i.reason ? ' (' + i.reason + ')' : '') + ((i.keys || []).length ? '\\n   keys it gets: ' + i.keys.join(', ') : '') + ((i.red_flags || []).length ? '\\n   ⚠️ ' + i.red_flags.join('\\n   ⚠️ ') : '')).join('\\n') }}\n\n▶️ Run all: tries the ready ones in a throwaway computer, not on your real one\nNot now: nothing runs, they stay on the list\n\n{{ !$json.body.items.some(i => i.verdict === 'test') ? '⏸ *Verdict: tap Not now.* Nothing is ready to run yet.' : $json.body.items.some(i => i.verdict === 'test' && i.advice === 'no') ? '⛔ *Verdict: tap Not now.*' : $json.body.items.some(i => i.verdict === 'test' && !['yes', 'careful'].includes(i.advice)) ? '❔ *Verdict: not sure.* The check gave no clear answer. Ask Claude before you tap Run all.' : $json.body.items.some(i => i.verdict === 'test' && i.advice === 'careful') ? '🟡 *Verdict: OK to tap Run all, but read this first.*' : '✅ *Verdict: OK to tap Run all.*' }}{{ $json.body.items.filter(i => i.verdict === 'test' && i.advice && i.advice_why).map(i => '\\n' + ($json.body.items.length > 1 ? i.tool + ': ' : '') + i.advice_why).join('') }}"),
      responseType: 'approval', chatApproval: true,
      approvalOptions: { values: { approvalType: 'double', approveLabel: '▶️ Run all', disapproveLabel: 'Not now' } },
      options: { appendAttribution: false, limitWaitTime: { values: { limitType: 'afterTimeInterval', resumeAmount: 12, resumeUnit: 'hours' } } }
    },
    credentials: tgCred
  }
});
const runAll = ifElse({ version: 2.2, config: { name: 'Run All?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' }, conditions: [{ leftValue: expr('{{ $json.data.approved }}'), operator: { type: 'boolean', operation: 'true', singleValue: true }, rightValue: '' }], combinator: 'and' } } } });
const toApprove = node({
  type: 'n8n-nodes-base.code', version: 2,
  config: { name: 'Testable Items', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
    jsCode: "const body = $('Receive Sandbox Message').first().json.body;\nreturn (body.items || []).filter(i => i.verdict === 'test').map(i => ({ json: { id: i.id } }));" } }
});
const getQueued = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Get Queued Item', parameters: { resource: 'file', operation: 'get', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/{{ $json.id }}.json'), asBinaryProperty: false }, credentials: ghCred }
});
const markApproved = node({
  type: 'n8n-nodes-base.code', version: 2,
  config: { name: 'Mark Approved', parameters: { mode: 'runOnceForEachItem', language: 'javaScript',
    jsCode: "const item = JSON.parse(Buffer.from($json.content, 'base64').toString('utf8'));\nitem.state = 'approved';\nitem.approved_at = new Date().toISOString();\nreturn { json: { path: $json.path, content: JSON.stringify(item, null, 1), id: item.id } };" } }
});
const saveApproved = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Save Approved', parameters: { resource: 'file', operation: 'edit', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr('{{ $json.path }}'), binaryData: false, fileContent: expr('{{ $json.content }}'), commitMessage: expr('video-digest: run sandbox test {{ $json.id }}') }, credentials: ghCred }
});

// ---- login: Continue / Stop
const askLogin = node({
  type: 'n8n-nodes-base.telegram', version: 1.2,
  config: {
    name: 'Ask Login',
    parameters: {
      resource: 'message', operation: 'sendAndWait', chatId,
      message: expr("🔐 *A tool needs you to log in:* {{ $json.body.tool }}\n\nOn your PC, open the sandbox VM window and log in there with a spare or test account. You have 30 minutes.\n\n✅ Continue: I'm logged in, go on\n⏹ Stop: end this test"),
      responseType: 'approval', chatApproval: true,
      approvalOptions: { values: { approvalType: 'double', approveLabel: '✅ Continue', disapproveLabel: '⏹ Stop' } },
      options: { appendAttribution: false, limitWaitTime: { values: { limitType: 'afterTimeInterval', resumeAmount: 30, resumeUnit: 'minutes' } } }
    },
    credentials: tgCred
  }
});
const clearControl = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Clear Old Answer', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'delete', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/control/{{ ' + B + '.id }}.json'), commitMessage: 'video-digest: clear old login answer' }, credentials: ghCred }
});
const writeAnswer = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Write Login Answer', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/control/{{ ' + B + '.id }}.json'), binaryData: false,
    fileContent: expr("{{ JSON.stringify({ answer: $('Ask Login').first().json.data.approved ? 'continue' : 'stop', at: $now.toISO() }) }}"), commitMessage: expr('video-digest: login answer for {{ ' + B + '.tool }}') }, credentials: ghCred }
});

// ---- result: move to done, show, Test again
const getForDone = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Get Finished Item', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'get', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/{{ $json.body.id }}.json'), asBinaryProperty: false }, credentials: ghCred }
});
const doneContent = node({
  type: 'n8n-nodes-base.code', version: 2,
  config: { name: 'Done Content', parameters: { mode: 'runOnceForEachItem', language: 'javaScript',
    jsCode: "const body = $('Receive Sandbox Message').first().json.body;\nlet item = { id: body.id, tool: body.tool };\nif ($json.content) { item = JSON.parse(Buffer.from($json.content, 'base64').toString('utf8')); }\nitem.state = 'done';\nitem.result = { verdict: body.verdict, claim: body.claim, summary: body.summary, at: new Date().toISOString() };\nreturn { json: { id: body.id, content: JSON.stringify(item, null, 1) } };" } }
});
const createDone = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Save To Done', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/done/{{ $json.id }}.json'), binaryData: false, fileContent: expr('{{ $json.content }}'), commitMessage: expr('video-digest: sandbox test done {{ $json.id }}') }, credentials: ghCred }
});
const deleteQueued = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Remove From Queue', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'delete', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/{{ ' + B + '.id }}.json'), commitMessage: expr('video-digest: sandbox test done {{ ' + B + '.id }}') }, credentials: ghCred }
});
const deleteControl = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Remove Login Answer', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'delete', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/control/{{ ' + B + '.id }}.json'), commitMessage: 'video-digest: clear login answer' }, credentials: ghCred }
});
const sendResult = node({
  type: 'n8n-nodes-base.telegram', version: 1.2,
  config: {
    name: 'Send Result',
    parameters: {
      resource: 'message', operation: 'sendAndWait', chatId,
      message: expr("🧪 *Tool test finished:* {{ " + B + ".tool }}\n{{ ({ works: '✅ It works', partly: '🟡 It partly works', broken: '❌ It does not work', needs: '🔑 It needs something first', untestable: '🚫 It cannot be tested here' })[" + B + ".verdict] || " + B + ".verdict }}\nDid it do what the video said? {{ ({ yes: 'Yes', partly: 'Partly', no: 'No', unknown: 'Not known' })[" + B + ".claim] || " + B + ".claim }}\n\n{{ " + B + ".summary }}\n\nWebsites it contacted: {{ (" + B + ".addresses || []).slice(0, 15).join(', ') || 'none' }}\n{{ (" + B + ".oddities || []).length ? '⚠️ ' + " + B + ".oddities.join('\\n⚠️ ') : 'Nothing odd seen.' }}{{ " + B + ".report ? '\\n\\nFull report on your PC: ' + " + B + ".report : '' }}"),
      responseType: 'approval', chatApproval: true,
      approvalOptions: { values: { approvalType: 'double', approveLabel: '🔁 Test again', disapproveLabel: 'OK' } },
      options: { appendAttribution: false, limitWaitTime: { values: { limitType: 'afterTimeInterval', resumeAmount: 7, resumeUnit: 'days' } } }
    },
    credentials: tgCred
  }
});
const testAgain = ifElse({ version: 2.2, config: { name: 'Test Again?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' }, conditions: [{ leftValue: expr('{{ $json.data.approved }}'), operator: { type: 'boolean', operation: 'true', singleValue: true }, rightValue: '' }], combinator: 'and' } } } });
const getDone = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Get Done Item', parameters: { resource: 'file', operation: 'get', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/done/{{ ' + B + '.id }}.json'), asBinaryProperty: false }, credentials: ghCred }
});
const requeueContent = node({
  type: 'n8n-nodes-base.code', version: 2,
  config: { name: 'Requeue Content', parameters: { mode: 'runOnceForEachItem', language: 'javaScript',
    jsCode: "const item = JSON.parse(Buffer.from($json.content, 'base64').toString('utf8'));\nitem.state = 'waiting';\nitem.approved_at = null;\nitem.queued_at = new Date().toISOString();\ndelete item.result;\nreturn { json: { id: item.id, content: JSON.stringify(item, null, 1) } };" } }
});
const requeue = node({
  type: 'n8n-nodes-base.github', version: 1.1,
  config: { name: 'Queue Again', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' }, filePath: expr(Q + '/{{ $json.id }}.json'), binaryData: false, fileContent: expr('{{ $json.content }}'), commitMessage: expr('video-digest: test again {{ $json.id }}') }, credentials: ghCred }
});

// ---- error
const notifyError = node({
  type: 'n8n-nodes-base.telegram', version: 1.2,
  config: { name: 'Notify Sandbox Error', parameters: { resource: 'message', operation: 'sendMessage', chatId, text: expr("⚠️ {{ String($json.body.text || '')" + HTML + " }}"), additionalFields: { appendAttribution: false, parse_mode: 'HTML' } }, credentials: tgCred }
});

// ---- receipts: one message per test that changes as it goes
const receiptText = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Receipt Text', onError: 'continueRegularOutput', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: "// What the receipt of a tool test says now. Tool names arrive escaped for Telegram buttons, so that is undone.\nconst b = $('Receive Sandbox Message').first().json.body || {};\nconst plain = (s) => String(s ?? '').replace(/\\\\([_*`\\[])/g, '$1');\nconst job = (i, more) => ({ json: { job_id: 'test:' + i.id, kind: 'test', title: plain(i.tool), ...more } });\nif ($('Write Login Answer').isExecuted) {\n  return [job(b, $('Ask Login').first().json.data?.approved\n    ? { state: 'running', due_minutes: 45, text: 'You logged in, so it goes on. Should be done by {due}.' }\n    : { state: 'running', due_minutes: 15, text: 'Stopping, because there was no login.' })];\n}\nif (b.kind === 'waiting') return (b.items || []).filter((i) => i.id).map((i) => job(i, i.verdict === 'test'\n  ? { state: 'tap', only_update: true, text: 'Checked. Waiting for you to tap Run all.' }\n  : { state: 'stopped', only_update: true, text: 'Not ready to run: ' + (plain(i.reason) || 'it needs something first') }));\nif (!b.id) return [];\nif (b.kind === 'started') return [job(b, { state: 'running', due_minutes: Number(b.minutes) || 50, text: 'Running since ' + (b.since || '{now}') + '. Should be done by {due}.' })];\nif (b.kind === 'login') return [job(b, { state: 'tap', text: 'Waiting for you to log in on your PC.' })];\nif (b.kind === 'result') return [job(b, { state: 'done', text: 'Finished at {now}. The result is in the message below.' })];\nif (b.kind === 'error') return [job(b, b.will_retry\n  ? { state: 'waiting', due_minutes: 40, text: 'Stopped at {now}. Your PC tries again by {due}.' }\n  : { state: 'failed', text: 'Stopped at {now}. The reason is in the message below.' })];\nreturn [];" } } });
const runAllReceipt = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Run All Receipt', onError: 'continueRegularOutput', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: "// The receipt after Run all or Not now. Tools run one after another, about 50 minutes each at most.\n// Not now (or no answer to an old message) only counts while the test still waits for a tap.\nconst plain = (s) => String(s ?? '').replace(/\\\\([_*`\\[])/g, '$1');\nconst yes = $('Ask Run All').first().json.data?.approved === true;\nreturn ($('Receive Sandbox Message').first().json.body.items || []).filter((i) => i.verdict === 'test').map((i, n) => ({ json: {\n  job_id: 'test:' + i.id, kind: 'test', title: plain(i.tool),\n  ...(yes ? { state: 'waiting', new_message: true, due_minutes: 31 + n * 50,\n    text: n ? 'Got it. It runs after the one before it, by {due} at the latest.' : 'Got it. Your PC starts it by {due}.',\n    text_pc_off: 'Got it, but I have not heard from your PC since {seen}. It starts when your PC is on.' }\n  : { state: 'stopped', only_update: true, only_from: 'tap', text: 'Not now. It stays on the list.' }),\n} }));" } } });
// Calls the workflow JetBrain – Job Receipts, which lives only in n8n: put its id here.
const updateReceipt = node({ type: 'n8n-nodes-base.executeWorkflow', version: 1.2, config: { name: 'Update Receipt', onError: 'continueRegularOutput', parameters: { source: 'database',
  workflowId: { __rl: true, mode: 'id', value: '1cE82M6yWXUdcw1p' }, mode: 'once', options: { waitForSubWorkflow: false } } } });

const anyFailure = trigger({ type: 'n8n-nodes-base.errorTrigger', version: 1, config: { name: 'Any Failure', parameters: {} } });
const alertFailed = node({
  type: 'n8n-nodes-base.telegram', version: 1.2,
  config: { name: 'Alert: Failed', parameters: { resource: 'message', operation: 'sendMessage', chatId, text: expr("⚠️ A tool test message ran into a problem (at \"{{ $json.execution?.lastNodeExecuted ?? 'start' }}\"). Nothing was changed on your PC.\n\n{{ String($json.execution?.error?.message ?? $json.trigger?.error?.message ?? 'Unknown error').slice(0, 500)" + HTML + " }}"), additionalFields: { appendAttribution: false, parse_mode: 'HTML' } }, credentials: tgCred }
});

export default workflow('video-digest-sandbox', 'video-digest – Sandbox Tests')
  .add(receive)
  .to([receiptText.to(updateReceipt), route
    .onCase(0, askRunAll.to(runAll.onTrue(toApprove.to(getQueued.to(markApproved.to(saveApproved.to(runAllReceipt.to(updateReceipt)))))).onFalse(runAllReceipt)))
    .onCase(1, askLogin.to(clearControl.to(writeAnswer.to(receiptText))))
    .onCase(2, getForDone.to(doneContent.to(createDone.to(deleteQueued.to(deleteControl.to(sendResult.to(testAgain.onTrue(getDone.to(requeueContent.to(requeue))))))))))
    .onCase(3, notifyError)])
  .add(anyFailure)
  .to(alertFailed)
  .group('Run all', [askRunAll, runAll, toApprove, getQueued, markApproved, saveApproved, runAllReceipt], { description: 'Lists waiting tests in Telegram; Run all marks the testable ones approved in the queue' })
  .group('Login pause', [askLogin, clearControl, writeAnswer], { description: 'Asks the user to log in in the VM window; writes Continue or Stop for the PC to read' })
  .group('Result', [getForDone, doneContent, createDone, deleteQueued, deleteControl, sendResult, testAgain, getDone, requeueContent, requeue], { description: 'Moves the item to done, shows the result, and re-queues it on Test again' });
