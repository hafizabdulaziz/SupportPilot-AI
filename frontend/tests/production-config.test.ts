import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { DEFAULT_API_BASE_URL, resolveApiBaseUrl } from '../src/auth/api.ts';

test('explicit API base URL wins and is normalized', () => {
  assert.equal(resolveApiBaseUrl('https://api.example.com/', true), 'https://api.example.com');
  assert.equal(resolveApiBaseUrl('https://api.example.com', false), 'https://api.example.com');
  assert.equal(resolveApiBaseUrl('/gateway/', true), '/gateway');
  assert.equal(resolveApiBaseUrl('  https://api.example.com  ', true), 'https://api.example.com');
});

test('production builds never fall back to localhost', () => {
  assert.equal(resolveApiBaseUrl(undefined, true), '');
  assert.equal(resolveApiBaseUrl('', true), '');
  assert.equal(resolveApiBaseUrl('   ', true), '');
});

test('development keeps the convenient localhost default', () => {
  assert.equal(resolveApiBaseUrl(undefined, false), DEFAULT_API_BASE_URL);
  assert.equal(DEFAULT_API_BASE_URL, 'http://localhost:8000');
});

test('invalid API base URL configuration is rejected instead of silently defaulting', () => {
  assert.throws(() => resolveApiBaseUrl('api.example.com', true), /VITE_API_BASE_URL/);
  assert.throws(() => resolveApiBaseUrl('javascript:alert(1)', true), /VITE_API_BASE_URL/);
  assert.throws(() => resolveApiBaseUrl('ftp://api.example.com', false), /VITE_API_BASE_URL/);
});

function sourceFiles(directory: string): string[] {
  const files: string[] = [];
  for (const entry of readdirSync(directory)) {
    const full = join(directory, entry);
    if (statSync(full).isDirectory()) {
      files.push(...sourceFiles(full));
    } else if (/\.(ts|tsx)$/.test(entry)) {
      files.push(full);
    }
  }
  return files;
}

test('the frontend only references the public VITE_API_BASE_URL variable', () => {
  const root = join(process.cwd(), 'src');
  const referenced = new Set<string>();
  for (const file of sourceFiles(root)) {
    const contents = readFileSync(file, 'utf8');
    for (const match of contents.matchAll(/VITE_[A-Z0-9_]+/g)) {
      referenced.add(match[0]);
    }
  }
  assert.deepEqual([...referenced].sort(), ['VITE_API_BASE_URL']);
});
