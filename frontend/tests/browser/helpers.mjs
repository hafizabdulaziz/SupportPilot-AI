import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = join(HERE, '..', '..', '..');
export const BASE_URL = (process.env.E2E_BASE_URL || 'http://127.0.0.1:8080').replace(/\/$/, '');

export const VIEWPORTS = [
  { name: '320', width: 320, height: 720 },
  { name: '360', width: 360, height: 800 },
  { name: '375', width: 375, height: 812 },
  { name: '390', width: 390, height: 844 },
  { name: '414', width: 414, height: 896 },
  { name: '430', width: 430, height: 932 },
  { name: '768', width: 768, height: 1024 },
  { name: '1280', width: 1280, height: 900 },
  { name: '1440', width: 1440, height: 1000 },
];

export function chromeExecutable() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  for (const candidate of candidates) {
    if (existsSync(candidate)) return candidate;
  }
  throw new Error('No local Chrome/Chromium/Edge browser found. Set CHROME_PATH.');
}

export async function launchBrowser() {
  return chromium.launch({
    executablePath: chromeExecutable(),
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
}

export async function newPage(context) {
  const page = await context.newPage();
  const consoleErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text().slice(0, 300));
  });
  page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${String(error).slice(0, 300)}`));
  page.__consoleErrors = consoleErrors;
  return page;
}

export function loadStaffCredentials() {
  const file = join(REPO_ROOT, 'deploy', 'demo-staff-credentials.json');
  const raw = JSON.parse(readFileSync(file, 'utf8'));
  const entries = Object.entries(raw.employees || {});
  if (entries.length === 0) throw new Error('No demo staff credentials available.');
  // Prefer a company owner account so every administration view is reachable.
  const ranked = entries
    .map(([email, details]) => {
      const item = details || {};
      const company = (raw.companies || {})[item.company_slug] || {};
      return { email, ...item, access_code: company.access_code || '' };
    })
    .sort((a, b) => {
      const aOwner = /owner|admin|manager/i.test(String(a.role || ''));
      const bOwner = /owner|admin|manager/i.test(String(b.role || ''));
      return Number(bOwner) - Number(aOwner);
    });
  return ranked[0];
}

export async function firstVisible(page, selector) {
  const locator = page.locator(selector);
  const count = await locator.count();
  for (let i = 0; i < count; i += 1) {
    if (await locator.nth(i).isVisible()) return locator.nth(i);
  }
  return null;
}

export async function auditOverflow(page, label) {
  const report = await page.evaluate(() => {
    const vw = window.innerWidth;
    const doc = document.documentElement;
    const body = document.body;
    const pageOverflow = Math.max(doc.scrollWidth, body ? body.scrollWidth : 0) - vw;
    const offenders = [];
    const all = document.querySelectorAll('body *');
    for (const el of all) {
      const style = getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      if (Number(style.opacity) === 0) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) continue;
      if (rect.right <= vw + 1 && rect.left >= -1) continue;
      const className = typeof el.className === 'string' ? el.className : '';
      if (className.includes('sr-only')) continue;
      if (className.includes('-translate-x-full')) continue;
      if (style.pointerEvents === 'none' && el.getAttribute('aria-hidden') === 'true') continue;
      let clippedByScroll = false;
      let offCanvas = false;
      let node = el.parentElement;
      while (node && node !== document.documentElement) {
        const ns = getComputedStyle(node);
        const nClass = typeof node.className === 'string' ? node.className : '';
        if (nClass.includes('-translate-x-full')) offCanvas = true;
        if (
          (ns.overflowX === 'auto' || ns.overflowX === 'scroll') &&
          node.getBoundingClientRect().right <= vw + 1 &&
          node.getBoundingClientRect().left >= -1
        ) {
          clippedByScroll = true;
          break;
        }
        if (
          (ns.overflowX === 'hidden' || ns.overflowX === 'clip') &&
          node !== document.body &&
          node.getBoundingClientRect().right <= vw + 1 &&
          node.getBoundingClientRect().left >= -1
        ) {
          clippedByScroll = true;
          break;
        }
        node = node.parentElement;
      }
      if (offCanvas || clippedByScroll) continue;
      offenders.push({
        tag: el.tagName.toLowerCase(),
        cls: className.slice(0, 110),
        left: Math.round(rect.left),
        right: Math.round(rect.right),
        width: Math.round(rect.width),
        text: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 70),
      });
      if (offenders.length >= 12) break;
    }
    return { vw, pageOverflow, offenders };
  });
  return { label, ...report, ok: report.pageOverflow <= 1 && report.offenders.length === 0 };
}

export async function screenshot(page, name, enabled) {
  if (!enabled) return;
  const dir = join(REPO_ROOT, 'frontend', 'test-results', 'responsive');
  mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: join(dir, `${name}.png`), fullPage: true });
}
