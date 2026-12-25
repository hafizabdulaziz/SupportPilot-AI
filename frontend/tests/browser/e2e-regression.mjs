import { execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import {
  BASE_URL,
  REPO_ROOT,
  auditOverflow,
  launchBrowser,
  loadStaffCredentials,
  newPage,
} from './helpers.mjs';

const MAILPIT_URL = (process.env.MAILPIT_URL || 'http://127.0.0.1:8025').replace(/\/$/, '');
const BACKEND_CONTAINER = process.env.E2E_BACKEND_CONTAINER || 'supportpilot-backend-1';
const API_BASE = (process.env.E2E_API_BASE_URL || BASE_URL).replace(/\/$/, '');

const results = [];
const artifacts = { startedAt: new Date().toISOString(), baseUrl: BASE_URL };

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function pass(label, detail = '') {
  results.push({ label, ok: true, detail });
  console.log(`[PASS] ${label}${detail ? ` — ${detail}` : ''}`);
}

function fail(label, detail = '') {
  results.push({ label, ok: false, detail });
  console.log(`[FAIL] ${label}${detail ? ` — ${detail}` : ''}`);
}

function expect(condition, label, detail = '') {
  if (condition) {
    pass(label, detail);
    return true;
  }
  throw new Error(detail || label);
}

async function scenario(name, fn) {
  console.log(`\n=== ${name} ===`);
  try {
    await fn();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    fail(`${name} (aborted)`, message.slice(0, 500));
  }
}

async function api(path, { method = 'GET', token, body } = {}) {
  const headers = { Origin: BASE_URL };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  return { status: response.status, ok: response.ok, data, headers: response.headers };
}

async function customerLoginApi(email, password) {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const response = await api('/api/customer/auth/login', {
      method: 'POST',
      body: { email, password },
    });
    if (response.ok && response.data?.access_token) return response.data.access_token;
    if (response.status === 429) {
      const retryAfter = Number(response.headers.get('retry-after') || 20);
      await sleep(Math.min(Math.max(retryAfter, 5), 65) * 1000);
      continue;
    }
    throw new Error(`Customer API login failed: status ${response.status}`);
  }
  throw new Error('Customer API login was rate limited repeatedly.');
}

function runBackendPython(code) {
  let stdout;
  try {
    stdout = execFileSync('docker', ['exec', '-i', BACKEND_CONTAINER, 'python', '-'], {
      input: code,
      encoding: 'utf8',
      maxBuffer: 10 * 1024 * 1024,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
  } catch (error) {
    const stderr = error && error.stderr ? String(error.stderr).slice(0, 600) : '';
    throw new Error(`Backend fixture script failed. ${stderr}`);
  }
  const lines = stdout
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    try {
      return JSON.parse(lines[i]);
    } catch {
      // Keep looking for the JSON result line.
    }
  }
  throw new Error('Backend fixture script returned no JSON result.');
}

function createVerifiedAccount() {
  return runBackendPython(`
import json, secrets
from datetime import datetime, timezone
from app.database import SessionLocal
from app.models import CustomerAccount
from app.security import hash_password
email = "e2e.plain+" + secrets.token_hex(4) + "@example.com"
password = "E2ePlain-" + secrets.token_urlsafe(12) + "!9a"
db = SessionLocal()
try:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    account = CustomerAccount(email=email, full_name="E2E Isolation Customer", hashed_password=hash_password(password), is_active=True, email_verified_at=now, returning_customer=True, theme_preference="dark")
    db.add(account)
    db.commit()
    db.refresh(account)
    print(json.dumps({"email": email, "password": password, "id": account.id}))
finally:
    db.close()
`);
}

function createVerifiedPurchaseAccount() {
  return runBackendPython(`
import json, secrets
from datetime import datetime, timezone
from app.customers.relationships import get_or_create_relationship
from app.database import SessionLocal
from app.models import Company, CustomerAccount, CustomerCompanyRelationship, CustomerPurchase
from app.security import hash_password

email = "e2e.verify+" + secrets.token_hex(4) + "@example.com"
password = "E2eVerify-" + secrets.token_urlsafe(12) + "!9a"
db = SessionLocal()
try:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    account = CustomerAccount(email=email, full_name="E2E Verified Purchase Customer", hashed_password=hash_password(password), is_active=True, email_verified_at=now, returning_customer=True, theme_preference="dark")
    db.add(account)
    db.commit()
    db.refresh(account)
    company = db.query(Company).filter(Company.slug == "brandora-group").one()
    relationship = get_or_create_relationship(db, account, company)
    code = None
    for _ in range(40):
        candidate = "BRA-E2E-" + str(secrets.randbelow(9000) + 1000)
        exists = (
            db.query(CustomerCompanyRelationship.id)
            .filter(
                CustomerCompanyRelationship.company_id == company.id,
                CustomerCompanyRelationship.customer_code == candidate,
            )
            .first()
        )
        if exists is None:
            code = candidate
            break
    if code is None:
        raise RuntimeError("Could not allocate a unique fixture code")
    relationship.customer_code = code
    relationship.code_verified_at = None
    marker = "E2E-PRIVATE-" + secrets.token_hex(4).upper()
    purchase_ref = "E2E-ORD-" + secrets.token_hex(3).upper()
    service_name = "Logo Essentials"
    db.add(CustomerPurchase(
        company_id=company.id,
        customer_id=relationship.company_customer_id,
        service_name=service_name,
        purchase_ref=purchase_ref,
        amount_cents=17900,
        currency="USD",
        status="in_progress",
        details="Private delivery marker " + marker + ".",
        purchased_at=now,
    ))
    db.commit()
    print(json.dumps({
        "email": email,
        "password": password,
        "code": code,
        "companyId": company.id,
        "purchaseRef": purchase_ref,
        "serviceName": service_name,
        "marker": marker,
        "id": account.id,
    }))
finally:
    db.close()
`);
}

async function getOtpFromMailpit(email) {
  const deadline = Date.now() + 35000;
  while (Date.now() < deadline) {
    let list = null;
    try {
      const response = await fetch(`${MAILPIT_URL}/api/v1/messages?limit=100`);
      if (response.ok) list = await response.json();
    } catch {
      // Mailpit may still be starting.
    }
    const messages = list?.messages || [];
    for (const message of messages) {
      const rawTo = message.To;
      const recipients = Array.isArray(rawTo)
        ? rawTo.map((entry) => (typeof entry === 'string' ? entry : entry?.Address || '').toLowerCase())
        : typeof rawTo === 'string'
          ? [rawTo.toLowerCase()]
          : [];
      if (!recipients.includes(email.toLowerCase())) continue;
      const detailResponse = await fetch(`${MAILPIT_URL}/api/v1/message/${encodeURIComponent(message.ID)}`);
      if (!detailResponse.ok) continue;
      const detail = await detailResponse.json();
      const body = `${detail.Text || ''}\n${detail.HTML || ''}`;
      const explicit = body.match(/verification code is:\s*(\d{6})/i);
      const fallback = body.replace(/<[^>]+>/g, ' ').match(/\b(\d{6})\b/);
      const code = explicit ? explicit[1] : fallback ? fallback[1] : null;
      if (code) return code;
    }
    await sleep(700);
  }
  throw new Error('Verification email did not arrive in Mailpit in time.');
}

async function loginCustomerViaUi(page, email, password) {
  await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
  await page.getByText('Sign in to your account').waitFor({ timeout: 30000 });
  await page.getByPlaceholder('you@example.com').fill(email);
  await page.getByPlaceholder('Your password').fill(password);
  await page.locator('form button[type="submit"]').click();
  await page.locator('nav[aria-label="Customer portal sections"]').waitFor({ timeout: 30000 });
  await page.waitForTimeout(900);
}

async function openSection(page, label) {
  const nav = page.locator('nav[aria-label="Customer portal sections"]');
  const button = nav.getByRole('button', { name: label, exact: true });
  await button.scrollIntoViewIfNeeded();
  await button.click();
  await page.waitForTimeout(500);
  await page.waitForLoadState('networkidle', { timeout: 3500 }).catch(() => {});
}

function supportDrawer(page) {
  return page.locator('div.fixed.inset-0.z-\\[80\\]');
}

async function askSupport(page, question) {
  const drawer = supportDrawer(page);
  const input = drawer.locator('input[id^="company-support-message-"]');
  await input.waitFor({ timeout: 10000 });
  await input.fill(question);
  await drawer.getByRole('button', { name: /^Send$/ }).click();
  const cancel = drawer.getByRole('button', { name: /Cancel/i });
  await cancel.waitFor({ state: 'visible', timeout: 4000 }).catch(() => {});
  await cancel.waitFor({ state: 'detached', timeout: 120000 });
  await page.waitForTimeout(450);
  const bubbles = drawer.locator('div.whitespace-pre-wrap.break-words.rounded-2xl');
  const count = await bubbles.count();
  const last = count ? await bubbles.nth(count - 1).innerText() : '';
  const alerts = await drawer.locator('[role="alert"]').allTextContents();
  return { last, alerts, text: await drawer.innerText() };
}

async function run() {
  const browser = await launchBrowser();
  let fresh = null;
  let freshToken = null;
  let brandoraId = null;

  try {
    await scenario('New registration, email verification, empty My Companies, Brandora browsing and general support', async () => {
      const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const page = await newPage(context);
      const stamp = Date.now();
      const email = `e2e.reg+${stamp}@example.com`;
      const password = `E2eReg-${stamp.toString(36)}!9a`;
      const fullName = 'E2E Regression Customer';

      await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
      await page.getByText('Sign in to your account').waitFor({ timeout: 30000 });
      await page.getByRole('button', { name: 'Create Account', exact: true }).click();
      await page.getByText('Create your account').waitFor({ timeout: 10000 });
      await page.getByPlaceholder('Your full name').fill(fullName);
      await page.getByPlaceholder('you@example.com').fill(email);
      await page.getByPlaceholder('At least 8 characters').fill(password);
      await page.getByPlaceholder('Repeat the password').fill(password);
      await page.locator('form button[type="submit"]').click();

      await page.getByText('Verify your email').waitFor({ timeout: 30000 });
      pass('registration submits and opens email verification');

      const otp = await getOtpFromMailpit(email);
      await page.getByPlaceholder('000000').fill(otp);
      await page.locator('form button[type="submit"]').click();
      await page.locator('nav[aria-label="Customer portal sections"]').waitFor({ timeout: 30000 });
      await page.waitForTimeout(900);
      pass('email verification code activates the account and signs in');

      fresh = { email, password };
      freshToken = await customerLoginApi(email, password);
      const me = await api('/api/customer/auth/me', { token: freshToken });
      expect(me.status === 200 && me.data?.email === email && me.data?.email_verified === true,
        'backend session reports verified read-only email',
        `status=${me.status} verified=${me.data?.email_verified}`);

      await openSection(page, 'My companies');
      await page.getByText('You have no company relationships yet.').waitFor({ timeout: 15000 });
      pass('new account has an empty My Companies state');
      const relA = await api('/api/customer/relationships', { token: freshToken });
      expect(relA.status === 200 && Array.isArray(relA.data) && relA.data.length === 0,
        'new account has no relationships in the backend',
        `count=${Array.isArray(relA.data) ? relA.data.length : 'n/a'}`);

      // Browse Brandora without creating a relationship.
      await openSection(page, 'Discover');
      const card = page.locator('article').filter({ hasText: 'Brandora Group' }).first();
      await card.waitFor({ timeout: 15000 });
      await card.getByRole('button', { name: /Profile, services & pricing/i }).click();
      await page.getByRole('heading', { name: 'Brandora Group', exact: true }).waitFor({ timeout: 15000 });
      const detailText = await page.locator('main').innerText();
      expect(/Daniyal Farooq/.test(detailText) && /Founder & Managing Partner/.test(detailText),
        'Brandora company detail displays the persisted owner profile');
      expect(/Logo Design/.test(detailText) && /Logo Essentials/.test(detailText) && /\$179/.test(detailText),
        'Brandora company detail displays services and demo pricing');
      expect(!detailText.includes('BRA-8874') && !detailText.includes('Company customer code:'),
        'company detail does not expose verification codes');
      pass('browsing Brandora profile loads public company data');

      const relAfterBrowse = await api('/api/customer/relationships', { token: freshToken });
      expect(Array.isArray(relAfterBrowse.data) && relAfterBrowse.data.length === 0,
        'browsing a company profile creates no relationship');

      await page.getByRole('button', { name: /Open company support/i }).click();
      const drawer = supportDrawer(page);
      await drawer.waitFor({ timeout: 10000 });
      await drawer.getByText('Verification states', { exact: true }).waitFor({ timeout: 10000 });
      await page.waitForTimeout(600);
      const initialDrawer = await drawer.innerText();
      expect(/Not linked/.test(initialDrawer) && (await drawer.getByPlaceholder('Company customer code').count()) === 0,
        'general support opens without a relationship or verification-code prompt');

      const ownerAnswer = await askSupport(page, 'Who is the owner of Brandora Group?');
      expect(ownerAnswer.alerts.length === 0, 'owner question completes without an assistant error', ownerAnswer.alerts.join(' | '));
      expect(/Daniyal Farooq/i.test(ownerAnswer.last),
        'AI answers the Brandora owner question from persisted owner data',
        ownerAnswer.last.replace(/\s+/g, ' ').slice(0, 160));
      expect(!/verification required|must verify|customer code/i.test(ownerAnswer.last),
        'owner answer contains no unnecessary verification warning');

      const servicesAnswer = await askSupport(page, 'What services does Brandora Group offer?');
      expect(servicesAnswer.alerts.length === 0, 'services question completes without an assistant error', servicesAnswer.alerts.join(' | '));
      expect(/Logo Design/i.test(servicesAnswer.last) && /Brand Strategy/i.test(servicesAnswer.last),
        'AI answers the Brandora services question from persisted catalogue data',
        servicesAnswer.last.replace(/\s+/g, ' ').slice(0, 160));
      expect(!/verification required|must verify|customer code/i.test(servicesAnswer.last),
        'services answer contains no unnecessary verification warning');

      const pricingAnswer = await askSupport(page, 'How much does the Logo Essentials package cost?');
      expect(pricingAnswer.alerts.length === 0, 'pricing question completes without an assistant error', pricingAnswer.alerts.join(' | '));
      expect(/\b179\b/.test(pricingAnswer.last),
        'AI answers the Brandora pricing question from persisted package data',
        pricingAnswer.last.replace(/\s+/g, ' ').slice(0, 160));
      expect(!/verification required|must verify|customer code/i.test(pricingAnswer.last),
        'pricing answer contains no unnecessary verification warning');

      const finalDrawer = await drawer.innerText();
      expect((await drawer.getByPlaceholder('Company customer code').count()) === 0 &&
        !finalDrawer.includes('BRA-8874') && !/verify customer code for Brandora Group/i.test(finalDrawer),
        'general Brandora questions never show a redundant verification-code form or expose codes');
      pass('no repeated verification warnings were shown for general questions');

      await drawer.getByRole('button', { name: 'Close', exact: true }).click();
      await page.waitForTimeout(300);
      await page.getByRole('button', { name: /All companies/i }).click();
      await page.waitForTimeout(400);
      const relAfterChat = await api('/api/customer/relationships', { token: freshToken });
      expect(Array.isArray(relAfterChat.data) && relAfterChat.data.length === 0,
        'support conversation without a relationship creates no relationship');
      await openSection(page, 'My companies');
      await page.getByText('You have no company relationships yet.').waitFor({ timeout: 15000 });
      pass('My Companies remains empty after browsing and general support');

      const layout = await auditOverflow(page, 'e2e-desktop-customer');
      expect(layout.ok, 'desktop customer portal has no horizontal overflow', JSON.stringify(layout.offenders.slice(0, 2)));
      await context.close();
    });

    await scenario('Cross-customer isolation and unauthorized order denial', async () => {
      const accountB = createVerifiedAccount();
      const tokenB = await customerLoginApi(accountB.email, accountB.password);

      const directory = await api('/api/customer/companies', { token: tokenB });
      const brandora = directory.data.companies.find((row) => row.slug === 'brandora-group');
      brandoraId = brandora.id;
      const detail = await api(`/api/customer/companies/${brandoraId}`, { token: tokenB });
      const packages = detail.data.services.flatMap((service) =>
        service.packages.map((pkg) => ({ serviceId: service.id, ...pkg })),
      );
      const chosen = packages.find((pkg) => !pkg.is_quote_based && pkg.price_cents > 0) || packages[0];
      expect(Boolean(chosen), 'Brandora catalogue exposes an orderable package for the isolation fixture');

      const created = await api('/api/customer/orders', {
        method: 'POST',
        token: tokenB,
        body: { company_id: brandoraId, package_id: chosen.id },
      });
      expect(created.status === 201 && created.data?.id, 'intentional order draft is created for customer B',
        `status=${created.status} ref=${created.data?.order_ref || ''}`);
      const orderB = created.data;

      const relB = await api('/api/customer/relationships', { token: tokenB });
      expect(Array.isArray(relB.data) && relB.data.length === 1 && relB.data[0].company_id === brandoraId,
        'order action intentionally creates the relationship for customer B');
      expect(!JSON.stringify(relB.data).includes('customer_code'),
        'relationship API response exposes no verification code field');

      const relA = await api('/api/customer/relationships', { token: freshToken });
      expect(Array.isArray(relA.data) && relA.data.length === 0,
        'customer A still has no relationship after customer B placed an order');
      const crossRelation = await api(`/api/customer/relationships/${brandoraId}`, { token: freshToken });
      expect(crossRelation.status === 404,
        'customer A cannot read customer B relationship detail',
        `status=${crossRelation.status}`);

      const listA = await api('/api/customer/orders', { token: freshToken });
      expect(listA.status === 200 && Array.isArray(listA.data) && !listA.data.some((row) => row.id === orderB.id),
        'customer A order list never includes customer B order');
      const readA = await api(`/api/customer/orders/${orderB.id}`, { token: freshToken });
      expect(readA.status === 404, 'unauthorized order read is denied', `status=${readA.status}`);
      const confirmA = await api(`/api/customer/orders/${orderB.id}/confirm`, { method: 'POST', token: freshToken });
      expect(confirmA.status === 404, 'unauthorized order confirmation is denied', `status=${confirmA.status}`);
      const cancelA = await api(`/api/customer/orders/${orderB.id}/cancel`, {
        method: 'POST',
        token: freshToken,
        body: { reason: 'isolation probe' },
      });
      expect(cancelA.status === 404, 'unauthorized order cancellation is denied', `status=${cancelA.status}`);
      const requirementsA = await api(`/api/customer/orders/${orderB.id}/requirements`, {
        method: 'PUT',
        token: freshToken,
        body: { requirements: { note: 'isolation probe' }, customer_notes: 'isolation probe' },
      });
      expect(requirementsA.status === 404, 'unauthorized order requirement edit is denied', `status=${requirementsA.status}`);

      const stillB = await api(`/api/customer/orders/${orderB.id}`, { token: tokenB });
      expect(stillB.status === 200 && stillB.data?.status === 'draft',
        'customer B order remains intact as an unconfirmed draft',
        `status=${stillB.data?.status}`);
      artifacts.isolationOrderRef = orderB.order_ref;
    });

    await scenario('Legitimate customer-code verification and purchase-specific support', async () => {
      brandoraId = brandoraId || 36;
      const fixture = createVerifiedPurchaseAccount();
      const tokenV = await customerLoginApi(fixture.email, fixture.password);

      const beforeRels = await api('/api/customer/relationships', { token: tokenV });
      const beforeRel = Array.isArray(beforeRels.data)
        ? beforeRels.data.find((row) => row.company_id === fixture.companyId)
        : null;
      expect(Boolean(beforeRel) && beforeRel.code_verified === false,
        'fixture relationship exists but is not verified');
      expect(!JSON.stringify(beforeRels.data).includes(fixture.code),
        'relationship list never exposes the verification code');
      const beforeDetail = await api(`/api/customer/relationships/${fixture.companyId}`, { token: tokenV });
      expect(beforeDetail.status === 200 &&
        JSON.stringify(beforeDetail.data).includes(fixture.purchaseRef) &&
        !JSON.stringify(beforeDetail.data).includes(fixture.code),
        'relationship detail shows purchase history without exposing the verification code');

      const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const page = await newPage(context);
      await loginCustomerViaUi(page, fixture.email, fixture.password);
      await openSection(page, 'My companies');
      const card = page.locator('article').filter({ hasText: 'Brandora Group' }).first();
      await card.waitFor({ timeout: 15000 });
      await card.getByText(fixture.purchaseRef).waitFor({ timeout: 10000 });
      const cardText = await card.innerText();
      expect(/Customer code not verified/.test(cardText),
        'relationship card shows the unverified state before verification');
      expect(!(await page.locator('body').innerText()).includes(fixture.code),
        'verification code is not displayed anywhere on the page before entry');

      // Purchase-specific question before verification: hidden data + contextual request.
      await card.getByRole('button', { name: 'Support', exact: true }).click();
      const drawer = supportDrawer(page);
      await drawer.waitFor({ timeout: 10000 });
      await drawer.getByText('Verification states', { exact: true }).waitFor({ timeout: 10000 });
      await page.waitForTimeout(700);
      const preAnswer = await askSupport(page, 'How do I pay for my order?');
      expect(preAnswer.alerts.length === 0, 'pre-verification payment answer completes without error');
      expect(/customer code is verified/i.test(preAnswer.last),
        'pre-verification payment answer asks for backend verification',
        preAnswer.last.replace(/\s+/g, ' ').slice(0, 140));
      expect(!preAnswer.last.includes(fixture.purchaseRef) &&
        !preAnswer.last.includes(fixture.serviceName) &&
        !preAnswer.last.includes(fixture.marker),
        'purchase-specific data stays hidden until the code is verified');
      const codeInput = drawer.locator(`#support-customer-code-${fixture.companyId}`);
      await codeInput.waitFor({ timeout: 5000 });
      expect((await codeInput.inputValue()) === '',
        'contextual verification form appears empty and never prefilled with a code');
      expect(!(await drawer.innerText()).includes(fixture.code),
        'support drawer does not expose the expected verification code');
      await drawer.getByRole('button', { name: 'Close', exact: true }).click();
      await page.waitForTimeout(350);

      // Wrong code is rejected, correct code is accepted and persisted.
      const codeField = card.getByPlaceholder('Company customer code');
      await codeField.fill('BRA-0000');
      await card.getByRole('button', { name: 'Verify customer code', exact: true }).click();
      await card.getByRole('alert').waitFor({ timeout: 10000 });
      expect(/could not verify|could not be verified/i.test(await card.getByRole('alert').innerText()),
        'incorrect customer code is rejected by the backend');
      expect(/Customer code not verified/.test(await card.innerText()),
        'wrong code leaves the relationship unverified');

      await codeField.fill(fixture.code);
      await card.getByRole('button', { name: 'Verify customer code', exact: true }).click();
      await card.getByText('Customer code verified by the backend. Purchase-specific support is now available.').waitFor({ timeout: 15000 });
      await card.getByText('Customer code verified', { exact: true }).waitFor({ timeout: 10000 });
      expect((await card.getByPlaceholder('Company customer code').count()) === 0 &&
        !(await page.locator('body').innerText()).includes(fixture.code),
        'verified card clears the code input and never echoes the code');
      pass('legitimate customer code is verified by the backend in the UI');

      const afterRels = await api('/api/customer/relationships', { token: tokenV });
      const afterRel = afterRels.data.find((row) => row.company_id === fixture.companyId);
      expect(afterRel?.code_verified === true && !JSON.stringify(afterRels.data).includes(fixture.code),
        'verification state is persisted and code stays out of API responses');

      // Verified purchase-specific support now returns grounded data.
      await card.getByRole('button', { name: 'Support', exact: true }).click();
      const drawer2 = supportDrawer(page);
      await drawer2.waitFor({ timeout: 10000 });
      await drawer2.getByText('Customer code verified by the backend', { exact: true }).waitFor({ timeout: 15000 });
      await page.waitForTimeout(500);
      const postAnswer = await askSupport(page, 'How do I pay for my order?');
      expect(postAnswer.alerts.length === 0, 'verified payment answer completes without error');
      expect(postAnswer.last.includes(fixture.purchaseRef) && postAnswer.last.includes(fixture.serviceName),
        'verified support returns the purchase-specific record from the backend',
        postAnswer.last.replace(/\s+/g, ' ').slice(0, 160));
      expect((await drawer2.getByPlaceholder('Company customer code').count()) === 0,
        'verified support does not show a verification-code form');
      expect(!(await drawer2.innerText()).includes(fixture.code),
        'verified support answer never exposes the verification code');
      await drawer2.getByRole('button', { name: 'Close', exact: true }).click();
      await context.close();
    });

    await scenario('Staff portal regressions', async () => {
      const staff = loadStaffCredentials();
      const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const page = await newPage(context);
      await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
      await page.getByRole('button', { name: /Company staff sign in/i }).click();
      await page.getByPlaceholder('you@company.com').waitFor({ timeout: 15000 });
      await page.getByPlaceholder('you@company.com').fill(staff.email);
      await page.locator('#auth-password').fill(staff.password);
      if (staff.access_code) await page.locator('#auth-company-code').fill(staff.access_code);
      await page.getByRole('button', { name: /^Sign in$/ }).click();
      const sidebar = page.locator('aside[aria-label="Primary navigation"]');
      await sidebar.waitFor({ state: 'visible', timeout: 30000 });
      await page.waitForTimeout(1200);
      await page.getByText('Welcome back!').waitFor({ timeout: 15000 });
      pass('staff login with company access code reaches the dashboard');

      const visits = [
        ['Support Workspace', /Support Workspace|Conversation/i],
        ['Orders & Quotations', /Orders|Quotation/i],
        ['Knowledge Base', /Knowledge Base/i],
        ['Team Management', /Team/i],
        ['Company', /Company Settings|Webora/i],
      ];
      for (const [label, contentPattern] of visits) {
        const item = sidebar.locator('button').filter({ hasText: new RegExp(`^(${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})$`) }).first();
        await item.click();
        await page.waitForTimeout(700);
        await page.waitForLoadState('networkidle', { timeout: 4000 }).catch(() => {});
        const mainText = await page.locator('main').innerText();
        expect(contentPattern.test(mainText),
          `staff view "${label}" loads expected content`,
          mainText.replace(/\s+/g, ' ').slice(0, 120));
        expect(!/Something went wrong|Failed to load|Unexpected error/i.test(mainText),
          `staff view "${label}" has no error state`);
      }
      pass('staff portal regression views render without errors');
      await context.close();
    });
  } finally {
    await browser.close();
  }

  artifacts.finishedAt = new Date().toISOString();
  const failed = results.filter((entry) => !entry.ok);
  artifacts.results = results;
  artifacts.failed = failed.length;
  artifacts.passed = results.length - failed.length;
  const outDir = join(REPO_ROOT, 'frontend', 'test-results');
  mkdirSync(outDir, { recursive: true });
  writeFileSync(join(outDir, 'e2e-regression-report.json'), JSON.stringify(artifacts, null, 2));
  console.log(`\nE2E SUMMARY: ${artifacts.passed}/${results.length} checks passed; ${failed.length} failed.`);
  if (failed.length > 0) {
    console.log(failed.map((entry) => ` - ${entry.label}: ${entry.detail}`).join('\n'));
    process.exitCode = 1;
  }
}

await run();
