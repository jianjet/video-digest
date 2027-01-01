// video-digest – Approve Brain Note (n8n Workflow SDK source). Recreate with the n8n MCP create_workflow_from_code,
// or export JSON from the n8n editor. Placeholders: YOUR_GITHUB_USER, YOUR_BRAIN_REPO, the Telegram chat id.
import { workflow, node, trigger, placeholder, newCredential, ifElse, switchCase, splitInBatches, nextBatch, expr } from '@n8n/workflow-sdk';

const P = "$('Normalize Proposal').item.json";
const chatId = placeholder('Your Telegram chat id');
const ghCred = { githubApi: newCredential('GitHub') };
const tgCred = { telegramApi: newCredential('Telegram') };
// No quotes or backticks in these comments: the n8n parser reads them as code.
// Messages with buttons are always Telegram Markdown: _ * [ or a backtick in a title would make Telegram refuse them.
const MD = ".replace(/([_*\\x60\\[])/g, '\\\\$1')";
// The other messages are HTML, where & and < need the same care.
const HTML = ".replace(/&/g, '&amp;').replace(/</g, '&lt;')";
const loud = { appendAttribution: false, parse_mode: 'HTML' };
const silent = { appendAttribution: false, parse_mode: 'HTML', disable_notification: true };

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
  { id: 'try_now', name: 'try_now', value: expr('{{ $json.body.try_now || [] }}'), type: 'array' },
  { id: 'base_content', name: 'base_content', value: expr("{{ $json.body.base_content || '' }}"), type: 'string' }
] } } } });

const whyNoTest = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Why No Test', parameters: { mode: 'runOnceForEachItem', language: 'javaScript',
  jsCode: "// Why this video comes with no sandbox test, in words for the approval message. Empty when a test will be offered.\n// The reason is already in the note (\"Worth trying: later — once you have ...\"); only ideas this proposal adds count.\nconst p = $json;\nconst plain = (s) => String(s || '').replace(/([_*\\x60\\[])/g, '\\\\$1');\nconst ideas = (text) => {\n  const out = [];\n  let idea = '';\n  for (const raw of String(text || '').split(/\\r?\\n/)) {\n    const line = raw.trim();\n    if (line.startsWith('## ')) idea = line.slice(3).split(': ')[0].trim();\n    const m = line.match(/^- Worth trying:\\s*([a-z ]+?)\\s*(?:[—–:,;-]+\\s*(.+))?$/i);\n    if (m) out.push({ idea, label: m[1].toLowerCase(), why: m[2] || '', key: idea + '|' + line });\n  }\n  return out;\n};\nconst words = ({ label, why }) => {\n  if (label === 'try now') return 'one to try yourself, the steps are in the note';\n  let w = why.replace(/\\s*\\([^)]*\\)/g, '').split(/;|\\.\\s/)[0].replace(/\\.$/, '').replace(/^becomes try now\\s+/i, '').trim();\n  if (w.length > 160) w = w.slice(0, 160).replace(/\\s+\\S*$/, '') + '…';\n  const start = label === 'by hand' ? 'try it yourself' : label;\n  return w ? start + ', ' + w : start;\n};\nlet no_test = '';\nif (!(p.try_now || []).length && !/^\\d{4}-\\d\\d-\\d\\d-tested-/.test(p.id || '')) {\n  const old = new Set(ideas(p.base_content).map((i) => i.key));\n  const found = ideas(p.content).filter((i) => !old.has(i.key)).slice(0, 3);\n  no_test = found.length\n    ? '🧪 No test this time:\\n' + found.map((i) => '• ' + plain(i.idea) + ': ' + plain(words(i))).join('\\n')\n    : '🧪 No test this time: this video has no tool that is ready to try.';\n}\nreturn { json: { ...p, no_test } };" } } });

const askApproval = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Ask for Approval', parameters: {
  resource: 'message', operation: 'sendAndWait', chatId,
  message: expr("{{ /^\\d{4}-\\d\\d-\\d\\d-tested-/.test($json.id || '') ? '🧪 *From your tool test*' : '🎬 *From a video*' }}, {{ $json.action === 'create' ? 'new note' : 'adds to a note you have' }}:\n{{ String($json.title || '')" + MD
    + " }}\n\n{{ String($json.summary || '')" + MD + " }}{{ $json.no_test ? '\\n\\n' + $json.no_test : '' }}\n\nSource:\n{{ ($json.sources || []).map(s => String(s)" + MD + ").slice(0, 8).join('\\n') }}"
    + "\n\n✅ Approve: I save it in {{ String($json.path || '')" + MD
    + " }}{{ ($json.try_now || []).length ? '\\n🧪 Then I ask if your PC should safely test ' + $json.try_now.slice(0, 3).map(t => String(t.tool || '')" + MD
    + ").join(', ') : '' }}\n❌ Reject: nothing is saved, and similar ideas come later next time"),
  responseType: 'approval', chatApproval: true,
  approvalOptions: { values: { approvalType: 'double', approveLabel: '✅ Approve', disapproveLabel: '❌ Reject' } },
  options: { appendAttribution: false, limitWaitTime: { values: { limitType: 'afterTimeInterval', resumeAmount: 7, resumeUnit: 'days' } } } }, credentials: tgCred } });

const approved = ifElse({ version: 2.2, config: { name: 'Approved?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
  conditions: [{ leftValue: expr('{{ $json.data?.approved === true }}'), operator: { type: 'boolean', operation: 'true', singleValue: true }, rightValue: '' }], combinator: 'and' } } } });

// No answer within 7 days is not a Reject: it must not lower the rank of similar notes.
const rejected = ifElse({ version: 2.2, config: { name: 'Rejected?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' },
  conditions: [{ leftValue: expr('{{ $json.data?.approved === false }}'), operator: { type: 'boolean', operation: 'true', singleValue: true }, rightValue: true }], combinator: 'and' } } } });

const getCurrentFile = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Get Current File', onError: 'continueRegularOutput', parameters: {
  resource: 'file', operation: 'get', authentication: 'accessToken', owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('{{ ' + P + '.path }}'), asBinaryProperty: false }, credentials: ghCred } });

const checkFreshness = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Check Freshness', parameters: { mode: 'runOnceForEachItem', language: 'javaScript',
  jsCode: `// May this proposal still be saved? Only video-digest's own part of the note counts: the conversation part belongs to
// the Conversations workflows, and Keep Conversation Part copies the current one into what is saved.
const p = $('Normalize Proposal').item.json;
const own = (text) => text.replace(/\\r\\n/g, '\\n')
  .replace(/(?:## From conversations\\s*)?%% conversations-start %%[\\s\\S]*?%% conversations-end %%/, '')
  .replace(/\\s*\\n\\s*\\n\\s*/g, '\\n').trim();
const sha = $json.sha || '';
const current = sha && $json.content ? own(Buffer.from($json.content, 'base64').toString('utf8')) : null;

let state = 'stale';
if (p.action === 'update') {
  const same = current !== null && p.base_content && current === own(p.base_content);
  if (sha && (sha === p.base_sha || same)) state = 'update';
} else if (!sha) {
  state = 'create';
} else if (current !== null && /^# [^\\n]*\\nPoints kept from recorded conversations\\.$/.test(current)) {
  state = 'update'; // the note was made from a conversation in the meantime and holds nothing else
}
return { json: { current_sha: sha, state } };` } } });

const routeWrite = switchCase({ version: 3.2, config: { name: 'Route Write', parameters: { mode: 'rules', rules: { values: [
  { outputKey: 'stale', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.state }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'stale' }], combinator: 'and' } },
  { outputKey: 'update', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.state }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'update' }], combinator: 'and' } },
  { outputKey: 'create', renameOutput: true, conditions: { options: { caseSensitive: false, leftValue: '', typeValidation: 'strict' }, conditions: [{ leftValue: expr('{{ $json.state }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'create' }], combinator: 'and' } }
] } } } });

const notifyStale = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Stale', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("⚠️ Not saved: {{ " + P + ".title" + HTML + " }}\nThe video part of that note changed after I wrote this, and saving would erase the change. Your note is fine.\nStill want it? Share the video again and I'll redo it."), additionalFields: loud }, credentials: tgCred } });

const keepConversation = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Keep Conversation Part', parameters: { mode: 'runOnceForEachItem', language: 'javaScript',
  jsCode: `// The conversation part of a note belongs to the Conversations workflows. A video-digest update replaces the
// whole note, so the current conversation part is copied into it unchanged.
const part = /%% conversations-start %%[\\s\\S]*?%% conversations-end %%/;
const proposed = $('Normalize Proposal').item.json.content;
const current = $('Get Current File').item.json.content;
if (!current) throw new Error('Could not read the current note');
const kept = Buffer.from(current, 'base64').toString('utf8').match(part);
if (!kept) return { json: { content: proposed } };
return { json: { content: part.test(proposed)
  ? proposed.replace(part, () => kept[0])
  : proposed.trimEnd() + '\\n\\n## From conversations\\n' + kept[0] + '\\n' } };` } } });

const updateNote = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Update Topic Note', parameters: { resource: 'file', operation: 'edit', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('{{ ' + P + '.path }}'), binaryData: false, fileContent: expr('{{ $json.content }}'), commitMessage: expr('video-digest: update {{ ' + P + '.title }}') }, credentials: ghCred } });

const createNote = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Create Topic Note', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('{{ ' + P + '.path }}'), binaryData: false, fileContent: expr('{{ ' + P + '.content }}'), commitMessage: expr('video-digest: new note {{ ' + P + '.title }}') }, credentials: ghCred } });

const logApprove = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Log Approve', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('video-digest/choices/{{ ' + P + '.id }}-{{ $now.toMillis() }}.json'), binaryData: false,
  fileContent: expr("{{ JSON.stringify({ at: $now.toISO(), decision: 'approve', path: " + P + ".path, area: " + P + ".area, title: " + P + ".title, summary: " + P + ".summary, sources: " + P + ".sources }, null, 1) }}"),
  commitMessage: expr('video-digest: approved {{ ' + P + '.title }}') }, credentials: ghCred } });

const notifySaved = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Saved', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("✅ Saved: {{ " + P + ".title" + HTML + " }}\nIn {{ " + P + ".path" + HTML + " }}"), additionalFields: silent }, credentials: tgCred } });

const hasTools = ifElse({ version: 2.2, config: { name: 'Has Tools To Test?', parameters: { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
  conditions: [{ leftValue: expr('{{ (' + P + '.try_now || []).length }}'), operator: { type: 'number', operation: 'gt' }, rightValue: 0 }], combinator: 'and' } } } });

const tools = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Tools To Offer', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: "const p = $('Normalize Proposal').first().json;\nconst slug = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40);\nreturn (p.try_now || []).map(t => ({ json: { qid: p.id + '-' + slug(t.tool), tool: t.tool, link: t.link || '', claim: t.claim || '', install_hints: t.install_hints || '', source: (p.sources || [])[0] || '' } }));" } } });

const loopTools = splitInBatches({ version: 3, config: { name: 'Loop Tools', parameters: { batchSize: 1, options: {} } } });

const askSandbox = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Ask Sandbox Test', parameters: {
  resource: 'message', operation: 'sendAndWait', chatId,
  message: expr("🧪 *Try this tool safely?*\n{{ String($json.tool || '')" + MD + " }}\n{{ String($json.claim || '')" + MD
    + " }}\n\n🧪 Test: your PC tries it in a throwaway computer, not on your real one. I ask once more before it runs.\nNo: nothing is installed or tested"),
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

const receiptText = node({ type: 'n8n-nodes-base.set', version: 3.4, config: { name: 'Receipt Text', onError: 'continueRegularOutput', parameters: { mode: 'raw',
  jsonOutput: expr("{{ JSON.stringify({ job_id: 'test:' + $('Loop Tools').item.json.qid, kind: 'test', title: $('Loop Tools').item.json.tool, state: 'waiting', new_message: true, due_minutes: 40, text: 'On the list. Your PC checks the tool first, then asks you to tap Run all, by {due}.', text_pc_off: 'On the list, but I have not heard from your PC since {seen}. It is checked when your PC is on.' }) }}"), options: {} } } });
// Calls the workflow JetBrain – Job Receipts, which lives only in n8n: put its id here.
const updateReceipt = node({ type: 'n8n-nodes-base.executeWorkflow', version: 1.2, config: { name: 'Update Receipt', onError: 'continueRegularOutput', parameters: { source: 'database',
  workflowId: { __rl: true, mode: 'id', value: '1cE82M6yWXUdcw1p' }, mode: 'once', options: { waitForSubWorkflow: false } } } });

const logReject = node({ type: 'n8n-nodes-base.github', version: 1.1, config: { name: 'Log Reject', onError: 'continueRegularOutput', parameters: { resource: 'file', operation: 'create', authentication: 'accessToken',
  owner: { __rl: true, mode: 'name', value: 'YOUR_GITHUB_USER' }, repository: { __rl: true, mode: 'name', value: 'YOUR_BRAIN_REPO' },
  filePath: expr('video-digest/choices/{{ ' + P + '.id }}-{{ $now.toMillis() }}.json'), binaryData: false,
  fileContent: expr("{{ JSON.stringify({ at: $now.toISO(), decision: 'reject', path: " + P + ".path, area: " + P + ".area, title: " + P + ".title, summary: " + P + ".summary, sources: " + P + ".sources }, null, 1) }}"),
  commitMessage: expr('video-digest: rejected {{ ' + P + '.title }}') }, credentials: ghCred } });

const notifyNotSaved = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Not Saved', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("OK, not saved: {{ " + P + ".title" + HTML + " }}"), additionalFields: silent }, credentials: tgCred } });

const notifyExpired = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Notify Expired', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("⌛ No answer for 7 days, so I didn't save this video idea: {{ " + P + ".title" + HTML + " }}\nStill want it? Share the video again."), additionalFields: silent }, credentials: tgCred } });

const anyFailure = trigger({ type: 'n8n-nodes-base.errorTrigger', version: 1, config: { name: 'Any Failure', parameters: {} } });
const alertFailed = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Alert: Failed', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("⚠️ A video idea ran into a problem (at \"{{ $json.execution?.lastNodeExecuted ?? 'start' }}\"), so it may not be saved. Share the video again to retry.\n\n{{ String($json.execution?.error?.message ?? $json.trigger?.error?.message ?? 'Unknown error').slice(0, 500)" + HTML + " }}"), additionalFields: loud }, credentials: tgCred } });

export default workflow('video-digest-approve-brain-note', 'video-digest – Approve Brain Note')
  .add(receiveProposal)
  .to(normalize)
  .to(whyNoTest)
  .to(askApproval)
  .to(approved
    .onTrue(getCurrentFile.to(checkFreshness.to(routeWrite
      .onCase(0, notifyStale)
      .onCase(1, keepConversation.to(updateNote.to(logApprove.to(notifySaved.to(hasTools.onTrue(tools.to(loopTools.onEachBatch(askSandbox.to(wantsTest.onTrue(queueTest.to([nextBatch(loopTools), receiptText.to(updateReceipt)])).onFalse(nextBatch(loopTools)))))))))))
      .onCase(2, createNote.to(logApprove)))))
    .onFalse(rejected.onTrue(logReject.to(notifyNotSaved)).onFalse(notifyExpired)))
  .add(anyFailure)
  .to(alertFailed)
  .group('Ask for approval', [normalize, whyNoTest, askApproval, approved], { description: 'Shows the proposed note in Telegram and waits up to 7 days for Approve or Reject' })
  .group('Save to brain', [getCurrentFile, checkFreshness, routeWrite, notifyStale, keepConversation, updateNote, createNote, logApprove, notifySaved], { description: 'Refuses a proposal only when the video part changed, else writes the note, keeps its conversation part and records the Approve' })
  .group('Offer sandbox tests', [hasTools, tools, loopTools, askSandbox, wantsTest, queueTest, receiptText, updateReceipt], { description: 'For each try-now tool in the note, asks Test in sandbox? and queues it in the Brain repo' })
  .group('Record reject', [rejected, logReject, notifyNotSaved, notifyExpired], { description: 'Records a Reject so similar topics rank lower next run; no answer is not counted as a Reject' });
