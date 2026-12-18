import type { PasswordChangeResponse, ProfileOut } from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class ProfileServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ProfileServiceError';
  }
}

function toProfileError(error: unknown, fallback: string): ProfileServiceError {
  if (error instanceof ProfileServiceError) return error;
  if (error instanceof Error && error.message) return new ProfileServiceError(error.message);
  return new ProfileServiceError(fallback);
}

export async function getProfile(request: AuthorizedRequest): Promise<ProfileOut> {
  try {
    return await request<ProfileOut>('/api/profile', { method: 'GET' });
  } catch (error: unknown) {
    throw toProfileError(error, 'Could not load your profile.');
  }
}

export async function updateDisplayName(
  displayName: string,
  request: AuthorizedRequest,
): Promise<ProfileOut> {
  const clean = displayName.trim();
  if (!clean) throw new ProfileServiceError('Display name cannot be blank.');
  if (clean.length > 120) throw new ProfileServiceError('Display name is too long.');
  try {
    return await request<ProfileOut>('/api/profile', {
      method: 'PATCH',
      body: JSON.stringify({ display_name: clean }),
    });
  } catch (error: unknown) {
    throw toProfileError(error, 'Could not update your display name.');
  }
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
  request: AuthorizedRequest,
): Promise<PasswordChangeResponse> {
  if (!currentPassword) throw new ProfileServiceError('Enter your current password.');
  if (newPassword.length < 12) {
    throw new ProfileServiceError('New password must be at least 12 characters.');
  }
  if (!/[A-Za-z]/.test(newPassword) || !/[0-9]/.test(newPassword)) {
    throw new ProfileServiceError('New password must contain a letter and a digit.');
  }
  try {
    return await request<PasswordChangeResponse>('/api/profile/password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
  } catch (error: unknown) {
    throw toProfileError(error, 'Could not change your password.');
  }
}

export async function uploadAvatar(
  file: File,
  request: AuthorizedRequest,
): Promise<ProfileOut> {
  if (!file) throw new ProfileServiceError('Select an image to upload.');
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    throw new ProfileServiceError('Avatar must be a PNG, JPEG or WebP image.');
  }
  if (file.size > 1024 * 1024) {
    throw new ProfileServiceError('Avatar must be 1 MiB or smaller.');
  }
  const form = new FormData();
  form.append('file', file, file.name);
  try {
    return await request<ProfileOut>('/api/profile/avatar', {
      method: 'POST',
      body: form,
    });
  } catch (error: unknown) {
    throw toProfileError(error, 'Could not upload the avatar.');
  }
}

export async function removeAvatar(request: AuthorizedRequest): Promise<ProfileOut> {
  try {
    return await request<ProfileOut>('/api/profile/avatar', { method: 'DELETE' });
  } catch (error: unknown) {
    throw toProfileError(error, 'Could not remove the avatar.');
  }
}
