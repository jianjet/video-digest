// video-digest – Link Inbox (n8n Workflow SDK source). Recreate with the n8n MCP create_workflow_from_code.
// Placeholder: the Telegram chat id. First create a data table named video_digest_links with three string columns:
// url, status, note. One address, POST video-digest/links with the X-IGD-Secret header:
//   {"kind": "add", "url": "<link, or text with links in it>"}   from the iPhone Share button ("add" may be left out)
//   {"kind": "next"}                                             from the PC -> {"links": [...]}
//   {"kind": "done", "results": [{"url", "status", "note"}], "text": "...", "quiet": true}   from the PC
//   {"kind": "alive"}                                            from the PC, every few minutes
// The receipts also need a data table named jetbrain_jobs and the workflow JetBrain – Job Receipts, which live only in n8n.
import { workflow, node, trigger, placeholder, newCredential, ifElse, switchCase, expr } from '@n8n/workflow-sdk';

const chatId = placeholder('Your Telegram chat id');
const tgCred = { telegramApi: newCredential('Telegram') };
const TABLE = { __rl: true, mode: 'name', value: 'video_digest_links' };
const BODY = "$('Receive Link').first().json.body";
const HTML = ".replace(/&/g, '&amp;').replace(/</g, '&lt;')";
const LOOSE = { caseSensitive: true, leftValue: '', typeValidation: 'loose' };
const KIND = expr("{{ " + BODY + "?.kind || 'add' }}");
const EQUALS = { type: 'string', operation: 'equals' };
const NOT_EMPTY = { type: 'string', operation: 'notEmpty', singleValue: true };
const SCHEMA = [
  { id: 'url', displayName: 'url', required: false, defaultMatch: false, display: true, type: 'string', canBeUsedToMatch: true },
  { id: 'status', displayName: 'status', required: false, defaultMatch: false, display: true, type: 'string', canBeUsedToMatch: true },
  { id: 'note', displayName: 'note', required: false, defaultMatch: false, display: true, type: 'string', canBeUsedToMatch: true }
];

const receive = trigger({ type: 'n8n-nodes-base.webhook', version: 2.2, config: { name: 'Receive Link',
  parameters: { httpMethod: 'POST', path: 'video-digest/links', authentication: 'headerAuth', responseMode: 'responseNode', options: {} },
  credentials: { httpHeaderAuth: newCredential('IGD Secret Header (X-IGD-Secret)') } } });

const route = switchCase({ version: 3.2, config: { name: 'Which Message?', parameters: { mode: 'rules', rules: { values: [
  { outputKey: 'add', renameOutput: true, conditions: { options: LOOSE, conditions: [{ leftValue: KIND, operator: EQUALS, rightValue: 'add' }], combinator: 'and' } },
  { outputKey: 'next', renameOutput: true, conditions: { options: LOOSE, conditions: [{ leftValue: KIND, operator: EQUALS, rightValue: 'next' }], combinator: 'and' } },
  { outputKey: 'done', renameOutput: true, conditions: { options: LOOSE, conditions: [{ leftValue: expr("{{ (" + BODY + "?.kind || 'add').replace(/^alive$/, 'done') }}"), operator: EQUALS, rightValue: 'done' }], combinator: 'and' } }
] } } } });

const findLinks = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Find Links', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: `// Links in what was shared. Instagram's tracking ending is dropped, so the same reel shared twice stays one link.
const body = $('Receive Link').first().json.body || {};
const text = [body.url, body.text].map((v) => String(v ?? '')).join(' ').replace(/,(?=https?:)/g, ' ');
const links = (text.match(/https?:\\/\\/[^\\s"'<>\\\\]+/g) || []).map((link) => {
  const post = link.match(/instagram\\.com\\/(?!share\\/)(?:[^\\/]+\\/)?(reels?|p|tv)\\/([\\w-]+)/i);
  if (post) return 'https://www.instagram.com/' + (post[1].toLowerCase() === 'p' ? 'p' : 'reel') + '/' + post[2] + '/';
  return link.replace(/,/g, '%2C');
});
const unique = [...new Set(links)].slice(0, 20);
return unique.length ? unique.map((url) => ({ json: { url } })) : [{ json: { url: '' } }];` } } });

const anyLink = ifElse({ version: 2.2, config: { name: 'Any Link?', parameters: { conditions: { options: LOOSE,
  conditions: [{ leftValue: expr('{{ $json.url }}'), operator: NOT_EMPTY, rightValue: '' }], combinator: 'and' } } } });

const saveLink = node({ type: 'n8n-nodes-base.dataTable', version: 1.1, config: { name: 'Save Link', parameters: { resource: 'row', operation: 'upsert', dataTableId: TABLE,
  matchType: 'allConditions', filters: { conditions: [{ keyName: 'url', condition: 'eq', keyValue: expr('{{ $json.url }}') }] },
  columns: { mappingMode: 'defineBelow', value: { url: expr('{{ $json.url }}'), status: 'waiting', note: '' }, matchingColumns: [], schema: SCHEMA }, options: {} } } });

const answerAdded = node({ type: 'n8n-nodes-base.respondToWebhook', version: 1.5, config: { name: 'Answer: Added', executeOnce: true, parameters: { respondWith: 'text',
  responseBody: 'Got it. JetBrain will message you after your PC has read it.', options: {} } } });

const answerNoLink = node({ type: 'n8n-nodes-base.respondToWebhook', version: 1.5, config: { name: 'Answer: No Link', parameters: { respondWith: 'text',
  responseBody: "I couldn't find a link in what you shared, so nothing was added.", options: {} } } });

const getWaiting = node({ type: 'n8n-nodes-base.dataTable', version: 1.1, config: { name: 'Get Waiting', alwaysOutputData: true, parameters: { resource: 'row', operation: 'get', dataTableId: TABLE,
  matchType: 'allConditions', filters: { conditions: [{ keyName: 'status', condition: 'eq', keyValue: 'waiting' }] },
  returnAll: false, limit: 10, orderBy: true, orderByColumn: 'updatedAt', orderByDirection: 'ASC' } } });

const answerNext = node({ type: 'n8n-nodes-base.respondToWebhook', version: 1.5, config: { name: 'Answer: Waiting Links', executeOnce: true, parameters: { respondWith: 'json',
  responseBody: expr("{{ JSON.stringify({ links: $('Get Waiting').all().map(i => i.json.url).filter(Boolean) }) }}"), options: {} } } });

const answerDone = node({ type: 'n8n-nodes-base.respondToWebhook', version: 1.5, config: { name: 'Answer: Noted', parameters: { respondWith: 'json', responseBody: '{"ok":true}', options: {} } } });

const listResults = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'List Results', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: `return ($('Receive Link').first().json.body.results || []).filter((r) => r.url && ['done', 'failed'].includes(r.status))
  .map((r) => ({ json: { url: String(r.url), status: r.status, note: String(r.note || '').slice(0, 500) } }));` } } });

const markLinks = node({ type: 'n8n-nodes-base.dataTable', version: 1.1, config: { name: 'Mark Links', parameters: { resource: 'row', operation: 'update', dataTableId: TABLE,
  matchType: 'allConditions', filters: { conditions: [{ keyName: 'url', condition: 'eq', keyValue: expr('{{ $json.url }}') }] },
  columns: { mappingMode: 'defineBelow', value: { status: expr('{{ $json.status }}'), note: expr('{{ $json.note }}') }, matchingColumns: [], schema: SCHEMA }, options: {} } } });

const hasMessage = ifElse({ version: 2.2, config: { name: 'Anything To Say?', parameters: { conditions: { options: LOOSE,
  conditions: [{ leftValue: expr("{{ " + BODY + ".text || '' }}"), operator: NOT_EMPTY, rightValue: '' }], combinator: 'and' } } } });

const tellResult = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Tell Me The Result', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("{{ String(" + BODY + ".text).slice(0, 3500)" + HTML + " }}"),
  additionalFields: { appendAttribution: false, parse_mode: 'HTML', disable_web_page_preview: true, disable_notification: expr("{{ " + BODY + ".quiet === true }}") } }, credentials: tgCred } });

const rememberPc = node({ type: 'n8n-nodes-base.dataTable', version: 1.1, config: { name: 'Remember PC Is On', executeOnce: true, onError: 'continueRegularOutput', parameters: { resource: 'row', operation: 'upsert',
  dataTableId: { __rl: true, mode: 'name', value: 'jetbrain_jobs' }, matchType: 'allConditions', filters: { conditions: [{ keyName: 'job_id', condition: 'eq', keyValue: '_pc' }] },
  columns: { mappingMode: 'defineBelow', value: { job_id: '_pc', kind: 'seen', line: expr('{{ $now.toUTC().toISO() }}') }, matchingColumns: [], schema: [
    { id: 'job_id', displayName: 'job_id', required: false, defaultMatch: false, display: true, type: 'string', canBeUsedToMatch: true },
    { id: 'kind', displayName: 'kind', required: false, defaultMatch: false, display: true, type: 'string', canBeUsedToMatch: true },
    { id: 'line', displayName: 'line', required: false, defaultMatch: false, display: true, type: 'string', canBeUsedToMatch: true }
  ] }, options: {} } } });

const receiptText = node({ type: 'n8n-nodes-base.code', version: 2, config: { name: 'Receipt Text', onError: 'continueRegularOutput', parameters: { mode: 'runOnceForAllItems', language: 'javaScript',
  jsCode: "// What the receipt of each shared video says now.\nconst b = $('Receive Link').first().json.body || {};\nconst kind = b.kind || 'add';\nconst name = (url) => {\n  const post = url.match(/instagram\\.com\\/(reel|p)\\/([\\w-]+)/);\n  if (post) return (post[1] === 'p' ? 'Post ' : 'Reel ') + post[2];\n  if (/youtu\\.?be/.test(url)) return 'YouTube video';\n  return 'Video from ' + (url.match(/^https?:\\/\\/(?:www\\.)?([^\\/?#]+)/) || ['', 'a link'])[1];\n};\nconst job = (url, more) => ({ json: { job_id: 'link:' + url, kind: 'video', title: name(url), link: url, ...more } });\nif (kind === 'add') return $('Find Links').all().map((i) => i.json.url).filter(Boolean).map((url) => job(url, {\n  state: 'waiting', new_message: true, due_minutes: 6, text: 'Got it. Your PC starts reading it by {due}.',\n  text_pc_off: 'Got it, but I have not heard from your PC since {seen}. It is read when your PC is on.' }));\nif (kind === 'next') return $('Get Waiting').all().map((i) => i.json.url).filter(Boolean).map((url) => job(url, {\n  state: 'running', due_minutes: 30, text: 'Your PC is reading it since {now}. Usually a few minutes.' }));\nif (kind !== 'done') return [];\nconst states = {\n  done: (r) => ({ state: 'done', text: 'Finished at {now}' + (r.note ? ': ' + r.note : '.') }),\n  failed: (r) => ({ state: 'failed', text: 'Could not read it' + (r.note ? ': ' + r.note : '.') }),\n  waiting: (r) => ({ state: 'waiting', due_minutes: Number(r.retry_minutes) || 120, text: 'Not read yet' + (r.note ? ': ' + r.note : '.') + '\\nYour PC tries again by {due}.' }),\n};\nreturn (b.results || []).filter((r) => r.url && states[r.status]).map((r) => job(String(r.url), states[r.status]({ ...r, note: String(r.note || '').slice(0, 300) })));" } } });

// Calls the workflow JetBrain – Job Receipts, which lives only in n8n: put its id here.
const updateReceipt = node({ type: 'n8n-nodes-base.executeWorkflow', version: 1.2, config: { name: 'Update Receipt', onError: 'continueRegularOutput', parameters: { source: 'database',
  workflowId: { __rl: true, mode: 'id', value: '1cE82M6yWXUdcw1p' }, mode: 'once', options: { waitForSubWorkflow: false } } } });

const anyFailure = trigger({ type: 'n8n-nodes-base.errorTrigger', version: 1, config: { name: 'Any Failure', parameters: {} } });
const alertFailed = node({ type: 'n8n-nodes-base.telegram', version: 1.2, config: { name: 'Alert: Failed', parameters: { resource: 'message', operation: 'sendMessage', chatId,
  text: expr("⚠️ The video link list ran into a problem (at \"{{ $json.execution?.lastNodeExecuted ?? 'start' }}\"). If you just shared a video, share it again.\n\n{{ String($json.execution?.error?.message ?? $json.trigger?.error?.message ?? 'Unknown error').slice(0, 500)" + HTML + " }}"),
  additionalFields: { appendAttribution: false, parse_mode: 'HTML' } }, credentials: tgCred } });

export default workflow('video-digest-link-inbox', 'video-digest – Link Inbox')
  .add(receive)
  .to(route
    .onCase(0, findLinks.to(anyLink.onTrue(saveLink.to(answerAdded.to(receiptText.to(updateReceipt)))).onFalse(answerNoLink)))
    .onCase(1, getWaiting.to(answerNext.to([rememberPc, receiptText])))
    .onCase(2, answerDone.to([listResults.to(markLinks), hasMessage.onTrue(tellResult), rememberPc, receiptText])))
  .add(anyFailure)
  .to(alertFailed)
  .group('Add a link', [findLinks, anyLink, saveLink, answerAdded, answerNoLink], { description: 'From the iPhone Share button: finds the links and puts them on the waiting list' })
  .group('Give the PC its links', [getWaiting, answerNext], { description: 'The PC asks every few minutes what is waiting' });
