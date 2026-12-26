import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, readJson } from '../src/auth/api.ts';
import { friendlyError } from '../src/auth/session.ts';

test('422 login validation messages map to safe guidance', () => {
  for (const message of [
    'Email is required.',
    'Enter a valid email address.',
    'Password is required.',
  ]) {
    assert.equal(friendlyError(new ApiError(422, message), 'fallback'), message);
  }
  assert.equal(
    friendlyError(new ApiError(422, 'Field required'), 'fallback'),
    'Please check the email, password and company access code.',
  );
  assert.equal(
    friendlyError(new ApiError(422, 'internal detail'), 'fallback'),
    'Please check the email, password and company access code.',
  );
});

test('readJson extracts the first safe Pydantic validation message without input echo', async () => {
  const response = new Response(
    JSON.stringify({
      detail: [
        {
          type: 'value_error',
          loc: ['body', 'email'],
          msg: 'Value error, Enter a valid email address.',
          input: 'not-an-email',
        },
      ],
    }),
    { status: 422, headers: { 'content-type': 'application/json' } },
  );

  await assert.rejects(
    () => readJson(response),
    (error: unknown) =>
      error instanceof ApiError &&
      error.status === 422 &&
      error.message === 'Enter a valid email address.' &&
      !error.message.includes('not-an-email'),
  );
});

test('readJson ignores malformed non-string validation detail safely', async () => {
  const response = new Response(JSON.stringify({ detail: { unexpected: true } }), {
    status: 422,
    headers: { 'content-type': 'application/json' },
  });

  await assert.rejects(
    () => readJson(response),
    (error: unknown) =>
      error instanceof ApiError &&
      error.status === 422 &&
      error.message === 'Request failed (422).',
  );
});
