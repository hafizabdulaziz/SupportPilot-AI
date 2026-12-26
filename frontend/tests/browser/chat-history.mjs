import { BASE_URL, VIEWPORTS, auditOverflow, launchBrowser, newPage } from './helpers.mjs';

const MAILPIT_URL = (process.env.MAILPIT_URL || 'http://127.0.0.1:8025').replace(/\/$/, '');
const results = [];

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function pass(label) {
  results.push({ label, ok: true });
  console.log(`[PASS] ${label}`);
}

function expect(condition, label, detail = '') {
  if (!condition) {
    results.push({ label, ok: false, detail });
    throw new Error(detail || label);
  }
  pass(label);
}

async function scenario(name, fn) {
  console.log(`\n=== ${name} ===`);
  try {
    await fn();
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    results.push({ label: `${name} (aborted)`, ok: false, detail });
    console.log(`[FAIL] ${name} (aborted) — ${detail.slice(0, 500)}`);
  }
}

async function api(path, { method = 'GET', token, body } = {}) {
  const headers = { Origin: BASE_URL };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['content-type'] = 'application/json';
  const response = await fetch(`${BASE_URL}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await response.text();
  let data;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  return { status: response.status, data };
}

async function getOtp(email) {
  const deadline = Date.now() + 35000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${MAILPIT_URL}/api/v1/messages?limit=100`);
      if (response.ok) {
        const list = await response.json();
        for (const message of list.messages || []) {
          const recipients = Array.isArray(message.To)
            ? message.To.map((entry) => (typeof entry === 'string' ? entry : entry?.Address || '').toLowerCase())
            : [];
          if (!recipients.includes(email.toLowerCase())) continue;
          const detail = await (await fetch(`${MAILPIT_URL}/api/v1/message/${encodeURIComponent(message.ID)}`)).json();
          const body = `${detail.Text || ''}\n${detail.HTML || ''}`;
          const explicit = body.match(/verification code is:\s*(\d{6})/i);
          const fallback = body.replace(/<[^>]+>/g, ' ').match(/\b(\d{6})\b/);
          const code = explicit ? explicit[1] : fallback ? fallback[1] : null;
          if (code) return code;
        }
      }
    } catch {
      // Mailpit may still be starting.
    }
    await sleep(700);
  }
  throw new Error('Verification email did not arrive in Mailpit in time.');
}

async function createCustomer(label, browser) {
  const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
  const email = `chat.${label}.${stamp}@example.com`;
  const password = `ChatPass-${stamp}!9a`;
  const registered = await api('/api/customer/auth/register', {
    method: 'POST',
    body: { full_name: `Chat ${label}`, email, password },
  });
  expect(registered.status === 201, `register ${label} customer`, `status=${registered.status}`);
  const code = await getOtp(email);
  const verified = await api('/api/customer/auth/verify-email', {
    method: 'POST',
    body: { email, code },
  });
  expect(verified.status === 200 && verified.data?.access_token, `verify ${label} email`, `status=${verified.status}`);
  const token = verified.data.access_token;
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await newPage(context);
  return { email, password, token, context, page };
}

async function loginUi(page, email, password) {
  await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
  await page.getByText('Sign in to your account').waitFor({ timeout: 30000 });
  await page.getByPlaceholder('you@example.com').fill(email);
  await page.getByPlaceholder('Your password').fill(password);
  await page.locator('form button[type="submit"]').click();
  await page.locator('nav[aria-label="Customer portal sections"]').waitFor({ timeout: 30000 });
  await page.waitForTimeout(700);
}

async function ensureLoggedIn(page, email, password) {
  await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
  const nav = page.locator('nav[aria-label="Customer portal sections"]');
  await page.waitForFunction(() => {
    const hasNav = Boolean(document.querySelector('nav[aria-label="Customer portal sections"]'));
    const hasSignIn = Boolean([...document.querySelectorAll('h1,h2,p,span,div')]
      .find((el) => el.textContent?.trim() === 'Sign in to your account'));
    return hasNav || hasSignIn;
  }, { timeout: 30000 });
  if (await nav.isVisible().catch(() => false)) return;
  await page.getByText('Sign in to your account').waitFor({ timeout: 30000 });
  await page.getByPlaceholder('you@example.com').fill(email);
  await page.getByPlaceholder('Your password').fill(password);
  await page.locator('form button[type="submit"]').click();
  await nav.waitFor({ timeout: 30000 });
  await page.waitForTimeout(700);
}

async function navTo(page, label) {
  const nav = page.locator('nav[aria-label="Customer portal sections"]');
  const button = nav.getByRole('button', { name: label, exact: true });
  await button.scrollIntoViewIfNeeded();
  await button.click();
  await page.waitForTimeout(450);
}

function chatOverlay(page) {
  return page.locator('div.fixed.inset-0.z-\\[80\\]');
}

async function sendChat(page, text, inputSelector) {
  const chat = chatOverlay(page);
  const input = chat.locator(inputSelector);
  await input.waitFor({ state: 'visible', timeout: 15000 });
  await input.fill(text);
  await chat.getByRole('button', { name: /^Send$/ }).click();
  const cancel = chat.getByRole('button', { name: /Cancel/i });
  await cancel.waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
  await cancel.waitFor({ state: 'detached', timeout: 120000 });
  await page.waitForTimeout(350);
}

async function activeConversationId(page, token, assistantType, companyId = null, minCount = 1) {
  const params = new URLSearchParams({ assistant_type: assistantType, limit: '50' });
  if (companyId !== null) params.set('company_id', String(companyId));
  const deadline = Date.now() + 15000;
  let list = null;
  while (Date.now() < deadline) {
    list = await api(`/api/customer/conversations?${params.toString()}`, { token });
    if (list.status === 200 && list.data.conversations.length >= minCount) break;
    await sleep(300);
  }
  expect(list?.status === 200 && list.data.conversations.length >= minCount,
    'conversation list returns rows', `status=${list?.status} count=${list?.data?.conversations?.length ?? 0}`);
  return list.data.conversations[0].id;
}

async function run() {
  const browser = await launchBrowser();
  try {
    let customer = null;
    let brandora = null;

    await scenario('Setup: verified customer and catalogue', async () => {
      customer = await createCustomer('history', browser);
      const directory = await api('/api/customer/companies', { token: customer.token });
      brandora = directory.data.companies.find((row) => row.slug === 'brandora-group');
      expect(Boolean(brandora), 'Brandora exists in demo catalogue');
    });

    await scenario('New Chat creates a unique persisted backend conversation and keeps previous threads', async () => {
      const { page, token, email, password } = customer;
      await loginUi(page, email, password);
      await navTo(page, 'AI assistant');
      const chat = chatOverlay(page);
      await chat.waitFor({ state: 'visible', timeout: 15000 });
      await chat.locator('#customer-global-assistant-input').waitFor({ state: 'visible' });
      const firstId = await activeConversationId(page, token, 'general');
      const initialList = await api('/api/customer/conversations?assistant_type=general', { token });
      expect(initialList.data.conversations.length === 1, 'entering AI assistant creates exactly one conversation',
        `count=${initialList.data.conversations.length}`);

      await sendChat(page, 'My name is Abdul Aziz.', '#customer-global-assistant-input');
      const titled = await api(`/api/customer/conversations/${firstId}/messages`, { token });
      expect(titled.data.conversation.title === 'Abdul Aziz', 'explicit name becomes the persisted title',
        `title=${titled.data.conversation.title}`);
      expect(titled.data.messages.map((m) => m.role).join(',') === 'user,assistant',
        'completed user and assistant messages are saved in order');

      await chat.getByRole('button', { name: 'New Chat', exact: true }).click();
      await page.waitForTimeout(500);
      const secondList = await api('/api/customer/conversations?assistant_type=general', { token });
      expect(secondList.data.conversations.length === 2, 'New Chat adds a second persisted conversation');
      const secondId = secondList.data.conversations[0].id;
      expect(secondId !== firstId, 'New Chat uses a unique conversation ID');
      const secondMessages = await api(`/api/customer/conversations/${secondId}/messages`, { token });
      expect(secondMessages.data.messages.length === 0, 'New Chat never shows previous messages');
      expect((await chat.locator('div.whitespace-pre-wrap.break-words.rounded-2xl').count()) === 0,
        'new chat UI is empty');

      await sendChat(page, 'I need a website for my shop', '#customer-global-assistant-input');
      const secondAfter = await api(`/api/customer/conversations/${secondId}/messages`, { token });
      expect(secondAfter.data.conversation.title === 'Buy a Website',
        'task/context title generated from first meaningful message',
        `title=${secondAfter.data.conversation.title}`);
      expect(secondAfter.data.messages.length === 2, 'second conversation has only its own messages');

      const firstAfter = await api(`/api/customer/conversations/${firstId}/messages`, { token });
      expect(firstAfter.data.messages.length === 2 && firstAfter.data.messages[0].content === 'My name is Abdul Aziz.',
        'previous conversation preserved untouched');
      pass('New Chat keeps multiple independent general conversations');
    });

    await scenario('Reload and logout/login restore only the signed-in customer history', async () => {
      const { page, token, email, password } = customer;
      const before = await api('/api/customer/conversations?assistant_type=general', { token });
      const expectedIds = before.data.conversations.map((row) => row.id);
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.locator('nav[aria-label="Customer portal sections"]').waitFor({ timeout: 30000 });
      await navTo(page, 'AI assistant');
      await chatOverlay(page).locator('#customer-global-assistant-input').waitFor({ state: 'visible' });
      const afterReload = await api('/api/customer/conversations?assistant_type=general', { token });
      expect(afterReload.data.conversations.map((row) => row.id).join(',') === expectedIds.join(','),
        'reload preserves conversations without duplicates');
      const deadline = Date.now() + 10000;
      let showsTitle = false;
      while (Date.now() < deadline) {
        showsTitle = (await chatOverlay(page).innerText()).includes('Abdul Aziz');
        if (showsTitle) break;
        await sleep(300);
      }
      expect(showsTitle, 'history sidebar displays saved intelligent titles');

      await chatOverlay(page).getByRole('button', { name: 'Close', exact: true }).click();
      await page.getByRole('button', { name: 'Sign out' }).click();
      await page.getByText('Sign in to your account').waitFor({ timeout: 30000 });
      await loginUi(page, email, password);
      await navTo(page, 'AI assistant');
      const afterLogin = await api('/api/customer/conversations?assistant_type=general', { token });
      expect(afterLogin.data.conversations.map((row) => row.id).join(',') === expectedIds.join(','),
        'logout/login shows only own persisted history');
    });

    await scenario('Company support conversations: titles, verification gating, company context, rename and search', async () => {
      const { page, token } = customer;
      await chatOverlay(page).getByRole('button', { name: 'Close', exact: true }).click();
      await navTo(page, 'Discover');
      await page.getByRole('button', { name: /Profile, services & pricing/i }).first().click();
      await page.getByRole('button', { name: /Open company support/i }).click();
      const chat = chatOverlay(page);
      await chat.waitFor({ state: 'visible' });
      const companyInput = `input[id^="company-support-message-${brandora.id}"]`;
      await chat.locator(companyInput).waitFor({ state: 'visible', timeout: 15000 });
      expect(/verification states/i.test(await chat.innerText()), 'verification status panel is visible');
      expect(!(await chat.innerText()).includes('BRA-8874'), 'verification codes are never shown');

      const firstId = await activeConversationId(page, token, 'company_support', brandora.id, 1);
      await sendChat(page, 'What services does Brandora Group offer?', companyInput);
      const firstDetail = await api(`/api/customer/conversations/${firstId}/messages`, { token });
      expect(firstDetail.data.conversation.title === 'Company Services', 'company support title generated',
        `title=${firstDetail.data.conversation.title}`);
      expect((await chat.innerText()).includes('Logo Design'), 'company context reaches the grounded answer');

      await chat.getByRole('button', { name: 'New Chat', exact: true }).click();
      await page.waitForTimeout(450);
      const companyList = await api(`/api/customer/conversations?assistant_type=company_support&company_id=${brandora.id}`, { token });
      expect(companyList.data.conversations.length === 2, 'New Chat creates a separate company conversation');
      const secondId = companyList.data.conversations[0].id;
      expect(secondId !== firstId, 'company conversation IDs are unique');
      expect((await api(`/api/customer/conversations/${secondId}/messages`, { token })).data.messages.length === 0,
        'new company conversation is empty');
      await sendChat(page, 'Where is my order?', companyInput);
      const secondDetail = await api(`/api/customer/conversations/${secondId}/messages`, { token });
      expect(secondDetail.data.conversation.title === 'Existing Order Help', 'purchase-context title generated',
        `title=${secondDetail.data.conversation.title}`);
      expect((await chat.innerText()).includes('verification'), 'unverified purchase question keeps verification gate');

      const generalList = await api('/api/customer/conversations?assistant_type=general', { token });
      expect(!generalList.data.conversations.some((row) => row.id === firstId || row.id === secondId),
        'general and company histories stay separate');

      await chat.getByRole('button', { name: `Rename conversation ${secondDetail.data.conversation.title}` }).click();
      await chat.getByLabel('Conversation title').fill('Order Status Thread');
      await chat.getByRole('button', { name: 'Save title' }).click();
      await page.waitForTimeout(350);
      const renamed = await api(`/api/customer/conversations/${secondId}/messages`, { token });
      expect(renamed.data.conversation.title === 'Order Status Thread', 'manual rename persists');

      await chat.getByLabel('Search conversations').fill('Order Status');
      await page.waitForTimeout(200);
      expect((await chat.innerText()).includes('Order Status Thread') && !(await chat.innerText()).includes('Company Services'),
        'history search filters conversations');
      await chat.getByLabel('Search conversations').fill('');

      await chat.getByRole('button', { name: 'Close', exact: true }).click();
    });

    await scenario('Message pagination and safe deletion preserve orders and business data', async () => {
      const { token } = customer;
      const created = await api('/api/customer/conversations', {
        method: 'POST',
        token,
        body: { assistant_type: 'company_support', company_id: brandora.id },
      });
      const convId = created.data.id;
      const renamed = await api(`/api/customer/conversations/${convId}`, {
        method: 'PATCH',
        token,
        body: { title: 'Pagination Proof 32' },
      });
      expect(renamed.status === 200, 'unique pagination conversation title set');
      for (let i = 0; i < 32; i += 1) {
        const response = await fetch(`${BASE_URL}/api/customer/companies/${brandora.id}/support/stream`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
          body: JSON.stringify({ message: `What services does Brandora Group offer? #${i}`, conversation_id: convId }),
        });
        expect(response.ok, `deterministic message ${i} stored`, `status=${response.status}`);
      }
      const pageOne = await api(`/api/customer/conversations/${convId}/messages?limit=30`, { token });
      expect(pageOne.data.messages.length === 30 && pageOne.data.has_more === true,
        'message API paginates latest 30 with has_more');

      const { page, email, password } = customer;
      await ensureLoggedIn(page, email, password);
      await navTo(page, 'Discover');
      await page.getByRole('button', { name: /Profile, services & pricing/i }).first().click();
      await page.getByRole('button', { name: /Open company support/i }).click();
      const chat = chatOverlay(page);
      await chat.getByRole('button', { name: /Pagination Proof 32/i }).first().click();
      await chat.getByRole('button', { name: 'Load older messages' }).waitFor({ state: 'visible', timeout: 10000 });
      await chat.getByRole('button', { name: 'Load older messages' }).click();
      await page.waitForTimeout(400);
      expect((await chat.locator('div.whitespace-pre-wrap.break-words.rounded-2xl').count()) >= 60,
        'browser loads older messages without reloading all history upfront');

      await chat.getByRole('button', { name: 'Delete conversation Pagination Proof 32' }).click();
      await chat.getByRole('alertdialog', { name: 'Delete conversation' }).waitFor({ state: 'visible' });
      expect((await chat.getByRole('alertdialog').innerText()).includes('orders, quotations'),
        'delete confirmation explains business data is preserved');
      await chat.getByRole('button', { name: 'Delete chat' }).click();
      await page.waitForTimeout(400);
      expect((await api(`/api/customer/conversations/${convId}/messages`, { token })).status === 404,
        'deleted conversation is gone');
      expect((await api('/api/customer/orders', { token })).status === 200 &&
        (await api('/api/customer/relationships', { token })).status === 200,
        'orders and relationships remain intact after chat deletion');
      await chat.getByRole('button', { name: 'Close', exact: true }).click();
    });

    await scenario('Cross-customer isolation is enforced by the backend', async () => {
      const other = await createCustomer('other', browser);
      const own = await api('/api/customer/conversations?assistant_type=general', { token: customer.token });
      const target = own.data.conversations[0].id;
      for (const [method, path, body] of [
        ['GET', `/api/customer/conversations/${target}/messages`, undefined],
        ['PATCH', `/api/customer/conversations/${target}`, { title: 'Stolen' }],
        ['DELETE', `/api/customer/conversations/${target}`, undefined],
        ['POST', '/api/customer/discovery/stream', { message: 'hello', conversation_id: target }],
        ['POST', `/api/customer/companies/${brandora.id}/support/stream`, { message: 'hello', conversation_id: target }],
      ]) {
        const response = await fetch(`${BASE_URL}${path}`, {
          method,
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${other.token}` },
          body: body === undefined ? undefined : JSON.stringify(body),
        });
        expect(response.status === 404, `${method} ${path} denies another customer`, `status=${response.status}`);
      }
      const otherList = await api('/api/customer/conversations', { token: other.token });
      expect(otherList.data.conversations.length === 0, 'other customer sees no history from first customer');
      await other.context.close();
    });

    await scenario('Full-screen layout, history navigation, long content and overflow across all viewports', async () => {
      const { page, email, password } = customer;
      for (const vp of VIEWPORTS) {
        await page.setViewportSize({ width: vp.width, height: vp.height });
        await ensureLoggedIn(page, email, password);
        await navTo(page, 'AI assistant');
        const chat = chatOverlay(page);
        await chat.locator('#customer-global-assistant-input').waitFor({ state: 'visible', timeout: 15000 });
        const box = await chat.boundingBox();
        expect(Math.abs(box.width - vp.width) <= 1 && Math.abs(box.height - vp.height) <= 1,
          `${vp.name}: chat fills viewport (${Math.round(box.width)}x${Math.round(box.height)})`);
        const composerBox = await chat.locator('#customer-global-assistant-input').boundingBox();
        expect(composerBox.y + composerBox.height <= vp.height + 1 && composerBox.y > 0,
          `${vp.name}: bottom composer stays visible`);
        let audit = await auditOverflow(page, `chat-general-${vp.name}`);
        expect(audit.ok, `${vp.name}: general chat has no horizontal overflow`, JSON.stringify(audit.offenders.slice(0, 2)));

        if (vp.width < 768) {
          await chat.getByRole('button', { name: 'Open chat history' }).click();
          await chat.getByRole('button', { name: 'Start New Chat' }).waitFor({ state: 'visible' });
          audit = await auditOverflow(page, `chat-history-${vp.name}`);
          expect(audit.ok, `${vp.name}: mobile history view has no overflow`);
          await chat.getByRole('button', { name: 'Back to chat' }).click();
          await chat.locator('#customer-global-assistant-input').waitFor({ state: 'visible' });
        }

        await chat.getByRole('button', { name: 'Close', exact: true }).click();
        await navTo(page, 'Discover');
        await page.getByRole('button', { name: /Profile, services & pricing/i }).first().click();
        await page.getByRole('button', { name: /Open company support/i }).click();
        const companyChat = chatOverlay(page);
        const input = companyChat.locator(`input[id^="company-support-message-${brandora.id}"]`);
        await input.waitFor({ state: 'visible', timeout: 15000 });
        await input.fill('What services does Brandora Group offer? Check https://example.com/a-very-long-unbroken-url-segment-for-wrapping-12345678901234567890 and ```const veryLongIdentifier = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";```');
        await companyChat.getByRole('button', { name: /^Send$/ }).click();
        const cancel = companyChat.getByRole('button', { name: /Cancel/i });
        await cancel.waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
        await cancel.waitFor({ state: 'detached', timeout: 120000 });
        await page.waitForTimeout(250);
        audit = await auditOverflow(page, `chat-company-${vp.name}`);
        expect(audit.ok, `${vp.name}: company chat with long URL/code has no horizontal overflow`,
          JSON.stringify(audit.offenders.slice(0, 2)));
        await companyChat.getByRole('button', { name: 'Close', exact: true }).click();
      }
      pass('all 9 viewports passed full-screen, composer, history navigation and wrapping checks');
    });

    await customer.context.close();
  } finally {
    await browser.close();
  }

  const failed = results.filter((item) => !item.ok);
  console.log(`\nCHAT HISTORY SUMMARY: ${results.length - failed.length}/${results.length} checks passed; ${failed.length} failed.`);
  for (const item of failed) console.log(` - ${item.label}: ${item.detail}`);
  if (failed.length) process.exitCode = 1;
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
