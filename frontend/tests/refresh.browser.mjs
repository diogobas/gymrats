// Browser checks with a fictitious service: never updates real data.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const document = JSON.parse(readFileSync(new URL('../public/data/months/2026-06.json', import.meta.url)));
const month = { ...document, month: '2026-07' };
const partial = { provisional: true, partial_day: true, data_through: '2026-07-02' };
const publicIndex = JSON.parse(readFileSync(new URL('../public/data/index.json', import.meta.url)));
const tabs = await (await fetch((process.env.CDP_URL ?? 'http://127.0.0.1:9222') + '/json')).json();
const ws = new WebSocket(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl);
await new Promise(resolve => ws.addEventListener('open', resolve, { once: true }));
const run = { id: 1, status: 'queued', conclusion: null, created_at: '2026-07-02T03:00:00Z', url: 'https://github.com/diogobas/gymrats/actions/runs/1' };
let sequence = 0, attempts = 0, started = false;
const pending = new Map(), errors = [];
function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++sequence; pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
ws.addEventListener('message', async event => {
  const message = JSON.parse(event.data);
  if (message.id) {
    const callback = pending.get(message.id); pending.delete(message.id);
    message.error ? callback.reject(message.error) : callback.resolve(message.result);
    return;
  }
  if (message.method === 'Runtime.exceptionThrown') errors.push(message.params);
  if (message.method !== 'Fetch.requestPaused') return;
  const { requestId, request } = message.params;
  const url = new URL(request.url);
  let body = {}, status = 200;
  try {
    if (url.pathname.endsWith('/data/index.json')) {
      body = structuredClone(publicIndex);
      body.latest_month = '2026-07';
      body.latest_completed_month = '2026-06';
      Object.assign(body.months.find(item => item.month === '2026-07'), partial);
    }
    else if (url.pathname.endsWith('/data/months/2026-07.json')) {
      body = { ...month, ...partial, data_through: started ? '2026-07-03' : partial.data_through };
    }
    else if (request.method === 'OPTIONS') status = 204;
    else if (url.pathname === '/login') body = { token: 'offline-session', expires_in: 900 };
    else {
      assert.equal(request.headers.Authorization ?? request.headers.authorization, 'Bearer offline-session');
      if (url.pathname === '/runs') body = { runs: started ? [run] : [] };
      else if (url.pathname === '/refresh') {
        assert.equal(request.method, 'POST');
        assert.deepEqual(JSON.parse(request.postData), {});
        attempts++;
        started = true;
        body = { run, existing: false };
      } else throw Error('Unexpected service request: ' + url.pathname);
    }
  } catch (error) { errors.push(String(error)); status = 500; body = { error: String(error) }; }
  await send('Fetch.fulfillRequest', { requestId, responseCode: status,
    responseHeaders: [{ name: 'Content-Type', value: 'application/json' }, { name: 'Access-Control-Allow-Origin', value: '*' }, { name: 'Access-Control-Allow-Headers', value: 'Authorization, Content-Type' }, { name: 'Access-Control-Allow-Methods', value: 'GET, POST, OPTIONS' }],
    body: status === 204 ? '' : Buffer.from(JSON.stringify(body)).toString('base64') });
});
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true });
  assert.equal(result.exceptionDetails, undefined);
  return result.result.value;
}
async function until(expression) {
  for (let i = 0; i < 100; i++) {
    if (await evaluate(expression)) return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw Error('Timed out: ' + expression + '\n' + await evaluate('document.body.innerText'));
}
async function click(text) {
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes(${JSON.stringify(text)})).click()`);
}
try {
  await send('Page.enable'); await send('Runtime.enable');
  await send('Fetch.enable', { patterns: [{ urlPattern: 'https://refresh.test/*' }, { urlPattern: '*/data/index.json' }, { urlPattern: '*/data/months/2026-07.json' }] });
  for (const [label, width, height] of [['desktop', 1440, 1000], ['mobile', 390, 844]]) {
    attempts = 0; started = false;
    await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: label === 'mobile' });
    await send('Page.navigate', { url: (process.env.ADMIN_URL ?? 'http://127.0.0.1:5173/') + '?refresh-test=' + Date.now() + '#/mes/2026-07' });
    await until("document.querySelector('.picker .is-current')?.textContent.includes('parcial')");
    assert.equal(await evaluate("document.documentElement.scrollWidth > innerWidth"), false);
    assert.equal(await evaluate("document.querySelector('.tabs a[href=\"#/atualizar\"]').textContent.trim()"), 'Atualizar');
    await evaluate("document.querySelector('.tabs a[href=\"#/atualizar\"]').click()");
    await until("!!document.querySelector('input[name=password]')");
    assert.equal(await evaluate("!!document.querySelector('.refresh-panel nav')"), false);
    assert.equal(attempts, 0);
    await evaluate(`['username','password'].forEach(name => {
      const e = document.querySelector('input[name='+name+']');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'offline-test');
      e.dispatchEvent(new Event('input',{bubbles:true}));
    }); document.querySelector('form').requestSubmit()`);
    await until("Array.from(document.querySelectorAll('button')).some(b => b.textContent === 'Atualizar agora')");
    await click('Apurar');
    await until("document.querySelector('#local-tally-title')?.textContent === 'Apurar no computador'");
    assert.equal(await evaluate("document.querySelector('a[href=\"http://127.0.0.1:5173/#/admin\"]').target"), '_blank');
    assert.equal(await evaluate("Array.from(document.querySelectorAll('button')).some(b => b.textContent === 'Atualizar agora')"), false);
    assert.equal(await evaluate('document.documentElement.scrollWidth > innerWidth'), false);
    assert.equal(attempts, 0);
    await click('Atualizar');
    await until("Array.from(document.querySelectorAll('button')).some(b => b.textContent === 'Atualizar agora')");
    assert.equal(await evaluate("document.body.textContent.includes('Revisar e fechar mês')"), false);
    assert.equal(await evaluate('document.documentElement.scrollWidth > innerWidth'), false);
    await click('Atualizar agora');
    await until("document.body.textContent.includes('Atualização solicitada.')");
    assert.equal(attempts, 1);
    assert.equal(await evaluate("Array.from(document.querySelectorAll('button')).find(b => b.textContent === 'Atualização em andamento').disabled"), true);
    assert.equal(await evaluate("JSON.stringify(localStorage).includes('offline-session') || JSON.stringify(sessionStorage).includes('offline-session')"), false);
    await click('Sair'); await until("!!document.querySelector('input[name=password]')");
    await evaluate("location.hash = '#/mes/2026-07'");
    await until("document.querySelector('.provisional-notice')?.textContent.includes('03/07/2026')");
  }
  assert.deepEqual(errors, []);
  console.log('Protected refresh and local tally instructions passed on desktop and mobile.');
} finally { await send('Fetch.disable'); ws.close(); }
