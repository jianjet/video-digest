// video-digest – Sandbox Tests (n8n Workflow SDK source). Recreate with the n8n MCP create_workflow_from_code,
// or export JSON from the n8n editor. Placeholders: YOUR_GITHUB_USER, YOUR_BRAIN_REPO, the Telegram chat id.
import { workflow, node, trigger, placeholder, newCredential, ifElse, switchCase, expr } from '@n8n/workflow-sdk';

const B = "$('Receive Sandbox Message').first().json.body";
const Q = 'video-digest/test-queue';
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
      message: expr("🧪 {{ $json.body.items.length }} sandbox test(s) waiting, PC is on:\n{{ $json.body.items.map(i => '• ' + i.tool + ': ' + (i.verdict === 'test' ? 'ready to test' : i.verdict) + (i.reason ? ' (' + i.reason + ')' : '') + ((i.keys || []).length ? '\\n   keys it gets: ' + i.keys.join(', ') : '') + ((i.red_flags || []).length ? '\\n   ⚠️ ' + i.red_flags.join('\\n   ⚠️ ') : '')).join('\\n') }}"),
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
      message: expr("🔐 {{ $json.body.tool }} needs you to log in. Open the sandbox VM window on your PC, log in with a spare or test account, then tap Continue."),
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
      message: expr("🧪 Sandbox test: {{ " + B + ".tool }}\nVerdict: {{ " + B + ".verdict }} · did what the reel claimed: {{ " + B + ".claim }}\n{{ " + B + ".summary }}\n\nReached: {{ (" + B + ".addresses || []).join(', ') || 'nothing' }}\n{{ (" + B + ".oddities || []).length ? '⚠️ ' + " + B + ".oddities.join('\\n⚠️ ') : 'Nothing odd seen.' }}\n\nFull report on your PC: {{ " + B + ".report }}"),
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
  config: { name: 'Notify Sandbox Error', parameters: { resource: 'message', operation: 'sendMessage', chatId, text: expr('⚠️ {{ $json.body.text }}'), additionalFields: { appendAttribution: false } }, credentials: tgCred }
});

export default workflow('video-digest-sandbox', 'video-digest – Sandbox Tests')
  .add(receive)
  .to(route
    .onCase(0, askRunAll.to(runAll.onTrue(toApprove.to(getQueued.to(markApproved.to(saveApproved))))))
    .onCase(1, askLogin.to(clearControl.to(writeAnswer)))
    .onCase(2, getForDone.to(doneContent.to(createDone.to(deleteQueued.to(deleteControl.to(sendResult.to(testAgain.onTrue(getDone.to(requeueContent.to(requeue))))))))))
    .onCase(3, notifyError))
  .group('Run all', [askRunAll, runAll, toApprove, getQueued, markApproved, saveApproved], { description: 'Lists waiting tests in Telegram; Run all marks the testable ones approved in the queue' })
  .group('Login pause', [askLogin, clearControl, writeAnswer], { description: 'Asks the user to log in in the VM window; writes Continue or Stop for the PC to read' })
  .group('Result', [getForDone, doneContent, createDone, deleteQueued, deleteControl, sendResult, testAgain, getDone, requeueContent, requeue], { description: 'Moves the item to done, shows the result, and re-queues it on Test again' });
