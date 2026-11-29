// video-digest – Approve Brain Note (n8n Workflow SDK source). Recreate with the n8n MCP create_workflow_from_code,
// or export JSON from the n8n editor. Placeholders: YOUR_GITHUB_USER, YOUR_BRAIN_REPO, the Telegram chat id.
import { workflow, node, trigger, placeholder, newCredential, ifElse, switchCase, splitInBatches, nextBatch, expr } from '@n8n/workflow-sdk';

const P = "$('Normalize Proposal').item.json";
const chatId = placeholder('Your Telegram chat id');
const ghCred = { githubApi: newCredential('GitHub') };
const tgCred = { telegramApi: newCredential('Telegram') };
// The Approve / Test messages use Telegram Markdown: _ * ` [ in a title or summary would make Telegram refuse them.
const md = (x: string) => "String(" + x + " || '').replace(/([_*\\x60\\[])/g, '\\\\$1')";

const receiveProposal = trigger({ type: 'n8n-nodes-base.webhook', version: 2.2, config: { name: 'Receive Proposal',
  parameters: { httpMethod: 'POST', path: 'video-digest/propose', authentication: 'headerAuth', responseMode: 'onReceived', options: {} },
  credentials: { httpHeaderAuth: newCredential('IGD Secret Header (X-IGD-Secret)') } } });

const normalize = node({ type: 'n8n-nodes-base.set', version: 3.5, config: { name: 'Normalize Proposal', parameters: { mode: 'manual', includeOtherFields: false, assignments: { assignments: [
  { id: 'id', name: 'id', value: expr('{{ $json.body.id }}'), type: 'string' },
  { id: 'action', name: 'action', value: expr('{{ $json.body.action }}'), type: 'string' },
  { id: 'path', name: 'path', value: expr('{{ $json.body.path }}'), type: 'string' },
  { id: 'area', name: 'area', value: expr("{{ ($json.body.path || '').split('/').length > 2 ? $json.body.path.split('/')[1] : '(top)' }}"), type: 'string' },
  { id: 'base_sha', name: 'base_sha', value: expr("{{ $json.body.base_sha || '' }}"), type: 'string' },
  { id: 'title', name: 'title', value: expr('{{ $json.body.title }}'), type: 'string' },
  { id: 'summary', name: 'summary', value: expr('{{ $json.body.summary }}'), type: 'string' },
  { id: 'content', name: 'content', value: expr('{{ $json.body.content }}'), type: 'string' },
  { id: 'sources', name: 'sources', value: expr('{{ $json.body.sources || [] }}'), type: 'array' },
  { id: 'try_now', name: 'try_now', value: expr('{{ $json.body.try_now || [] }}'), type: 'array' }
] } } } });

const askApproval = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Ask for Approval', parameters: {
  resource: 'message', operation: 'sendAndWait', chatId,
  message: expr("🧠 {{ $json.action === 'create' ? 'New note' : 'Update' }}: {{ " + md('$json.title') + " }}\n{{ " + md('$json.path')
    + " }}\n\n{{ " + md('$json.summary') + " }}\n\nSources:\n{{ ($json.sources || []).map(s => " + md('s') + ").join('\\n') }}"),
  responseType: 'approval', chatApproval: true,
  approvalOptions: { values: { approvalType: 'double', approveLabel: '✅ Approve', disapproveLabel: '❌ Reject' } },
  options: { appendAttribution: false } }, credentials: tgCred } });

const approved = ifElse({ version: 2.2, config: { name: 'Approved?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
  conditions: [{ leftValue: expr('{{ $json.data.approved }}'), operator: { type: 'boolean', operation: 'true', singleValue: true }, rightValue: '' }], combinator: 'and' } } } });

const getCurrentFile = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Get Current File', onError: 'continueRegularOutput', parameters: {
  resource: 'file', operation: 'get', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('{{ ' + P + '.path }}'), asBinaryProperty: false }, credentials: ghCred } });

const checkFreshness = node({ type: 'n8n-nodes-base.set', version: 3.5, config: { name: 'Check Freshness', parameters: { mode: 'manual', includeOtherFields: false, assignments: { assignments: [
  { id: 'current_sha', name: 'current_sha', value: expr("{{ $json.sha || '' }}"), type: 'string' },
  { id: 'state', name: 'state', value: expr("{{ " + P + ".action === 'update' ? (($json.sha || '') === " + P + ".base_sha ? 'update' : 'stale') : ($json.sha ? 'stale' : 'create') }}"), type: 'string' }
] } } } });

const routeWrite = switchCase({ version: 3.2, config: { name: 'Route Write', parameters: { mode: 'rules', rules: { values: [
  { outputKey: 'stale', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.state }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'stale' }], combinator: 'and' } },
  { outputKey: 'update', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.state }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'update' }], combinator: 'and' } },
  { outputKey: 'create', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.state }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'create' }], combinator: 'and' } }
] } } } });

const notifyStale = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Stale', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("⚠️ Not saved, the note changed since the proposal: {{ " + P + ".path }}\nRerun brain.py index and redo this proposal."), additionalFields: { appendAttribution: false } }, credentials: tgCred } });

const updateNote = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Update Topic Note', parameters: { resource: 'file', operation: 'edit', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('{{ ' + P + '.path }}'), binaryData: false, fileContent: expr('{{ ' + P + '.content }}'), commitMessage: expr('video-digest: update {{ ' + P + '.title }}') }, credentials: ghCred } });

const createNote = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Create Topic Note', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('{{ ' + P + '.path }}'), binaryData: false, fileContent: expr('{{ ' + P + '.content }}'), commitMessage: expr('video-digest: new note {{ ' + P + '.title }}') }, credentials: ghCred } });

const logApprove = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Log Approve', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('video-digest/choices/{{ ' + P + '.id }}-{{ $now.toMillis() }}.json'), binaryData: false,
  fileContent: expr("{{ JSON.stringify({ at: $now.toISO(), decision: 'approve', path: " + P + ".path, area: " + P + ".area, title: " + P + ".title, summary: " + P + ".summary, sources: " + P + ".sources }, null, 1) }}"),
  commitMessage: expr('video-digest: approved {{ ' + P + '.title }}') }, credentials: ghCred } });

const notifySaved = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Saved', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("✅ Saved to the Brain: {{ " + P + ".path }}"), additionalFields: { appendAttribution: false } }, credentials: tgCred } });

const hasTools = ifElse({ version: 2.2, config: { name: 'Has Tools To Test?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
  conditions: [{ leftValue: expr('{{ (' + P + '.try_now || []).length }}'), operator: { type: 'number', operation: 'gt' }, rightValue: 0 }], combinator: 'and' } } } });

const tools = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Tools To Offer', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: "const p = $('Normalize Proposal').first().json;\nconst slug = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40);\nreturn (p.try_now || []).map(t => ({ json: { qid: p.id + '-' + slug(t.tool), tool: t.tool, link: t.link || '', claim: t.claim || '', install_hints: t.install_hints || '', source: (p.sources || [])[0] || '' } }));" } } });

const loopTools = splitInBatches({ version: 3, config: { name: 'Loop Tools', parameters: { batchSize: 1, options: {} } } });

const askSandbox = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Ask Sandbox Test', parameters: {
  resource: 'message', operation: 'sendAndWait', chatId,
  message: expr("🧪 Test {{ " + md('$json.tool') + " }} in the sandbox?\n{{ " + md('$json.claim') + " }}\nIt runs in the VM the next time your PC is on, after you tap Run all."),
  responseType: 'approval', chatApproval: true,
  approvalOptions: { values: { approvalType: 'double', approveLabel: '🧪 Test in sandbox', disapproveLabel: 'No' } },
  options: { appendAttribution: false, limitWaitTime: { values: { limitType: 'afterTimeInterval', resumeAmount: 7, resumeUnit: 'days' } } } }, credentials: tgCred } });

const wantsTest = ifElse({ version: 2.2, config: { name: 'Wants Test?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
  conditions: [{ leftValue: expr('{{ $json.data.approved }}'), operator: { type: 'boolean', operation: 'true', singleValue: true }, rightValue: '' }], combinator: 'and' } } } });

const queueTest = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Queue Sandbox Test', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr("video-digest/test-queue/{{ $('Loop Tools').item.json.qid }}.json"), binaryData: false,
  fileContent: expr("{{ JSON.stringify({ id: $('Loop Tools').item.json.qid, tool: $('Loop Tools').item.json.tool, link: $('Loop Tools').item.json.link, source: $('Loop Tools').item.json.source, claim: $('Loop Tools').item.json.claim, install_hints: $('Loop Tools').item.json.install_hints, queued_at: $now.toISO(), state: 'waiting', approved_at: null }, null, 1) }}"),
  commitMessage: expr("video-digest: queue sandbox test {{ $('Loop Tools').item.json.tool }}") }, credentials: ghCred } });

const logReject = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Log Reject', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('video-digest/choices/{{ ' + P + '.id }}-{{ $now.toMillis() }}.json'), binaryData: false,
  fileContent: expr("{{ JSON.stringify({ at: $now.toISO(), decision: 'reject', path: " + P + ".path, area: " + P + ".area, title: " + P + ".title, summary: " + P + ".summary, sources: " + P + ".sources }, null, 1) }}"),
  commitMessage: expr('video-digest: rejected {{ ' + P + '.title }}') }, credentials: ghCred } });

const notifyNotSaved = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Not Saved', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("❌ Not saved: {{ " + P + ".title }}. Noted, similar topics will rank lower next time."), additionalFields: { appendAttribution: false } }, credentials: tgCred } });

export default workflow('video-digest-approve-brain-note', 'video-digest – Approve Brain Note')
  .add(receiveProposal)
  .to(normalize)
  .to(askApproval)
  .to(approved
    .onTrue(getCurrentFile.to(checkFreshness.to(routeWrite
      .onCase(0, notifyStale)
      .onCase(1, updateNote.to(logApprove.to(notifySaved.to(hasTools.onTrue(tools.to(loopTools.onEachBatch(askSandbox.to(wantsTest.onTrue(queueTest.to(nextBatch(loopTools))).onFalse(nextBatch(loopTools))))))))))
      .onCase(2, createNote.to(logApprove)))))
    .onFalse(logReject.to(notifyNotSaved)))
  .group('Ask for approval', [normalize, askApproval, approved], { description: 'Shows the proposed note in Telegram and waits for Approve or Reject' })
  .group('Save to brain', [getCurrentFile, checkFreshness, routeWrite, notifyStale, updateNote, createNote, logApprove, notifySaved], { description: 'Refuses a stale proposal, else writes the note to GitHub and records the Approve' })
  .group('Offer sandbox tests', [hasTools, tools, loopTools, askSandbox, wantsTest, queueTest], { description: 'For each try-now tool in the note, asks Test in sandbox? and queues it in the Brain repo' })
  .group('Record reject', [logReject, notifyNotSaved], { description: 'Records the Reject so similar topics rank lower next run' });
