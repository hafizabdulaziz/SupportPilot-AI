import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import {
  BASE_URL,
  REPO_ROOT,
  VIEWPORTS,
  auditOverflow,
  launchBrowser,
  loadStaffCredentials,
  newPage,
  screenshot,
} from './helpers.mjs';

const SHOTS = process.env.E2E_SCREENSHOTS === '1';
const report = [];

function record(entry) {
  report.push(entry);
  const state = entry.ok ? 'OK' : 'FAIL';
  console.log(`[${state}] ${entry.label} overflow=${entry.pageOverflow}px offenders=${entry.offenders.length}`);
  if (!entry.ok) {
    for (const offender of entry.offenders) {
      console.log(`    - <${offender.tag}> L${offender.left} R${offender.right} W${offender.width} "${offender.text}" ${offender.cls}`);
    }
  }
}

async function check(page, label) {
  await page.waitForTimeout(350);
  record(await auditOverflow(page, label));
  await screenshot(page, label.replace(/[^a-z0-9_-]+/gi, '_'), SHOTS);
}

function labelFor(id) {
  switch (id) {
    case 'dashboard':
      return 'Dashboard';
    case 'support':
      return 'Support Workspace';
    case 'orders':
      return 'Orders & Quotations';
    case 'agents':
      return 'Agent Studio';
    case 'workflows':
      return 'Workflow Builder';
    case 'integrations':
      return 'Integrations';
    case 'analytics':
      return 'Analytics';
    case 'knowledge':
      return 'Knowledge Base';
    case 'team':
      return 'Team Management';
    case 'company':
      return 'Company';
    case 'activity':
      return 'Activity & Logs';
    case 'settings':
      return 'Settings';
    default:
      return id;
  }
}

async function run() {
  const browser = await launchBrowser();
  try {
    // 1. Unauthenticated entry and staff login, reusing one page to avoid
    // exhausting the strict refresh rate limit with repeated page loads.
    const entryContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const entryPage = await newPage(entryContext);
    await entryPage.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
    await entryPage.getByText('Sign in to your account').waitFor({ timeout: 30000 });

    for (const vp of VIEWPORTS) {
      await entryPage.setViewportSize({ width: vp.width, height: vp.height });
      if (await entryPage.getByText('Create your account').count()) {
        await entryPage.getByRole('button', { name: 'Login', exact: true }).click();
        await entryPage.getByText('Sign in to your account').waitFor({ timeout: 5000 });
      }
      await check(entryPage, `entry-login-${vp.name}`);
      await entryPage.getByRole('button', { name: 'Create Account', exact: true }).click();
      await entryPage.getByText('Create your account').waitFor({ timeout: 10000 });
      await check(entryPage, `entry-register-${vp.name}`);
    }

    await entryPage.getByRole('button', { name: /Company staff sign in/i }).click();
    await entryPage.getByText('Sign in to your workspace', { exact: false }).waitFor({ timeout: 15000 });
    for (const vp of VIEWPORTS) {
      await entryPage.setViewportSize({ width: vp.width, height: vp.height });
      await check(entryPage, `staff-login-${vp.name}`);
    }
    await entryPage.setViewportSize({ width: 1280, height: 900 });
    const staff = loadStaffCredentials();
    await entryPage.getByPlaceholder('you@company.com').fill(staff.email);
    await entryPage.locator('#auth-password').fill(staff.password);
    if (staff.access_code) await entryPage.locator('#auth-company-code').fill(staff.access_code);
    await entryPage.getByRole('button', { name: /^Sign in$/ }).click();
    await entryPage.locator('aside[aria-label="Primary navigation"]').waitFor({ state: 'visible', timeout: 30000 });
    await entryPage.waitForTimeout(1200);

    const navIds = [
      'dashboard',
      'support',
      'orders',
      'agents',
      'workflows',
      'integrations',
      'analytics',
      'knowledge',
      'team',
      'company',
      'activity',
      'settings',
    ];

    for (const vp of VIEWPORTS) {
      await entryPage.setViewportSize({ width: vp.width, height: vp.height });
      await entryPage.keyboard.press('Escape').catch(() => {});
      for (const id of navIds) {
        if (vp.width < 1024) {
          const opener = entryPage.getByRole('button', { name: 'Open navigation' });
          if (await opener.isVisible().catch(() => false)) {
            await opener.click();
            await entryPage.waitForTimeout(250);
            if (id === 'dashboard') await check(entryPage, `staff-sidebar-open-${vp.name}`);
          }
        }
        const sidebar = entryPage.locator('aside[aria-label="Primary navigation"]');
        const item = sidebar.locator('button').filter({ hasText: new RegExp(`^(${labelFor(id)})$`) }).first();
        const target = (await item.count()) > 0 ? item : sidebar.getByRole('button', { name: labelFor(id), exact: false }).first();
        await target.click();
        await entryPage.waitForTimeout(600);
        await entryPage.waitForLoadState('networkidle', { timeout: 4000 }).catch(() => {});
        if (vp.width < 1024) await entryPage.waitForTimeout(350);
        await check(entryPage, `staff-${vp.name}-${id}`);
        if (vp.width < 1024) {
          await entryPage.locator('aside[aria-label="Primary navigation"]').waitFor({ state: 'attached' });
        }
      }

      // Account menu and command palette.
      const accountButton = entryPage.locator('header button[aria-haspopup="menu"]');
      await accountButton.click();
      await entryPage.getByRole('menu', { name: 'Account menu' }).waitFor({ timeout: 5000 });
      await check(entryPage, `staff-${vp.name}-account-menu`);
      await entryPage.keyboard.press('Escape');
      await entryPage.waitForTimeout(200);
      if (vp.width < 640) {
        await entryPage.getByRole('button', { name: 'Open search' }).click();
      } else {
        await entryPage.keyboard.press('Control+k');
      }
      await entryPage.waitForTimeout(300);
      await check(entryPage, `staff-${vp.name}-command-palette`);
      await entryPage.keyboard.press('Escape');
      await entryPage.waitForTimeout(250);
    }
    await entryContext.close();

    // 2. Customer portal using one authenticated page.
    const credsFile = join(REPO_ROOT, 'frontend', 'test-results', 'e2e-customer.json');
    if (existsSync(credsFile)) {
      const customer = JSON.parse(readFileSync(credsFile, 'utf8'));
      const customerContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const customerPage = await newPage(customerContext);
      await customerPage.goto(BASE_URL, { waitUntil: 'domcontentloaded' });
      await customerPage.getByText('Sign in to your account').waitFor({ timeout: 30000 });
      await customerPage.getByPlaceholder('you@example.com').fill(customer.email);
      await customerPage.getByPlaceholder('Your password').fill(customer.password);
      await customerPage.getByRole('button', { name: /^Sign in$/ }).click();
      await customerPage.locator('nav[aria-label="Customer portal sections"]').waitFor({ timeout: 30000 });
      await customerPage.waitForTimeout(1200);

      const customerSections = [
        'Dashboard',
        'Discover',
        'Services',
        'Orders',
        'Quotes',
        'Payments',
        'Deliverables',
        'Support',
        'AI assistant',
        'Notifications',
        'My companies',
        'Profile',
      ];
      for (const vp of VIEWPORTS) {
        await customerPage.setViewportSize({ width: vp.width, height: vp.height });
        await customerPage.waitForTimeout(300);
        const nav = customerPage.locator('nav[aria-label="Customer portal sections"]');
        for (const section of customerSections) {
          const button = nav.getByRole('button', { name: section, exact: true });
          await button.scrollIntoViewIfNeeded();
          await button.click();
          await customerPage.waitForTimeout(500);
          await customerPage.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
          await check(customerPage, `customer-${vp.name}-${section.toLowerCase().replace(/\s+/g, '-')}`);
          if (section === 'ai-assistant') {
            // The AI assistant is a full-screen chat workspace; close it before
            // continuing to audit the remaining portal sections.
            await customerPage.getByRole('button', { name: 'Close', exact: true }).click();
            await customerPage.locator('div.fixed.inset-0.z-\\[80\\]').waitFor({ state: 'detached', timeout: 10000 });
            await customerPage.waitForTimeout(250);
          }
        }

        // Discover -> company detail -> support drawer.
        await nav.getByRole('button', { name: 'Discover', exact: true }).scrollIntoViewIfNeeded();
        await nav.getByRole('button', { name: 'Discover', exact: true }).click();
        await customerPage.waitForTimeout(500);
        const brandoraCard = customerPage.locator('article').filter({ hasText: 'Brandora Group' }).first();
        await brandoraCard.waitFor({ state: 'visible', timeout: 15000 }).catch(() => {});
        if (await brandoraCard.isVisible().catch(() => false)) {
          await brandoraCard.scrollIntoViewIfNeeded();
          await brandoraCard.getByRole('button', { name: /Profile, services & pricing/i }).click();
          await customerPage.waitForTimeout(650);
          await check(customerPage, `customer-${vp.name}-company-detail`);
          const prepareOrder = customerPage.getByRole('button', { name: /^Prepare order$/ }).first();
          if (await prepareOrder.isVisible().catch(() => false)) {
            await prepareOrder.scrollIntoViewIfNeeded();
            await prepareOrder.click();
            await customerPage.waitForTimeout(450);
            await check(customerPage, `customer-${vp.name}-order-composer`);
            await customerPage.getByRole('button', { name: 'Close', exact: true }).last().click();
            await customerPage.waitForTimeout(300);
          }
          await customerPage.getByRole('button', { name: /Open company support/i }).click();
          await customerPage.waitForTimeout(600);
          await check(customerPage, `customer-${vp.name}-support-drawer`);
          await customerPage.getByRole('button', { name: /^Close$/ }).click();
          await customerPage.waitForTimeout(300);
          const back = customerPage.getByRole('button', { name: /All companies/i }).first();
          if (await back.count()) await back.click().catch(() => {});
          await customerPage.waitForTimeout(400);
        } else {
          console.log(`[WARN] Brandora card not found at ${vp.name}`);
        }
      }
      await customerContext.close();
    } else {
      console.log('[SKIP] customer portal checks (no e2e-customer.json yet)');
    }
  } finally {
    await browser.close();
  }

  const failures = report.filter((entry) => !entry.ok);
  console.log(`\nSUMMARY: ${report.length - failures.length}/${report.length} checks passed; ${failures.length} overflow issues.`);
  if (failures.length > 0) {
    console.log(JSON.stringify(failures.map((f) => f.label), null, 2));
    process.exitCode = 1;
  }
}

await run();
