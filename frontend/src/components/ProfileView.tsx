import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Brain,
  Building2,
  CheckCircle2,
  ImagePlus,
  KeyRound,
  Loader2,
  Mail,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserRound,
} from 'lucide-react';
import type { ProfileOut, UserMemoryOut } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import type { ViewId } from '../navigation';
import {
  changePassword,
  getProfile,
  ProfileServiceError,
  removeAvatar,
  updateDisplayName,
  uploadAvatar,
} from '../services/profileService';
import {
  ConversationServiceError,
  deleteMemory,
  listMemories,
  saveMemory,
} from '../services/conversationService';
import { formatDateTime } from '../utils/format';
import { StatusPill } from './StatusPill';
import { UserAvatar } from './ui/UserAvatar';
import {
  EmptyState,
  ErrorBanner,
  PageHeader,
  SectionCard,
  SkeletonBlock,
} from './ui/primitives';

interface ProfileViewProps {
  request: AuthorizedRequest;
  onNavigate: (view: ViewId) => void;
  onLogout: () => void;
  onProfileChanged: () => Promise<void>;
  isBusy: boolean;
}

type Feedback = { tone: 'success' | 'error'; text: string } | null;

function message(error: unknown, fallback: string): string {
  if (error instanceof ProfileServiceError || error instanceof ConversationServiceError) {
    return error.message;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export const ProfileView: React.FC<ProfileViewProps> = ({
  request,
  onNavigate,
  onLogout,
  onProfileChanged,
  isBusy,
}) => {
  const [profile, setProfile] = useState<ProfileOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [displayName, setDisplayName] = useState('');
  const [savingName, setSavingName] = useState(false);
  const [nameFeedback, setNameFeedback] = useState<Feedback>(null);

  const [avatarBusy, setAvatarBusy] = useState(false);
  const [avatarFeedback, setAvatarFeedback] = useState<Feedback>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordFeedback, setPasswordFeedback] = useState<Feedback>(null);
  const [passwordChanged, setPasswordChanged] = useState(false);

  const [memories, setMemories] = useState<UserMemoryOut[]>([]);
  const [memoriesLoading, setMemoriesLoading] = useState(false);
  const [memoriesError, setMemoriesError] = useState<string | null>(null);
  const [memoryKey, setMemoryKey] = useState('');
  const [memoryValue, setMemoryValue] = useState('');
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [memoryFeedback, setMemoryFeedback] = useState<Feedback>(null);

  const loadProfile = async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const loaded = await getProfile(request);
      setProfile(loaded);
      setDisplayName(loaded.display_name ?? '');
    } catch (error: unknown) {
      setLoadError(message(error, 'Could not load your profile.'));
    } finally {
      setLoading(false);
    }
  };

  const loadMemory = async () => {
    setMemoriesLoading(true);
    setMemoriesError(null);
    try {
      setMemories(await listMemories(request));
    } catch (error: unknown) {
      setMemoriesError(message(error, 'Could not load saved memory.'));
    } finally {
      setMemoriesLoading(false);
    }
  };

  useEffect(() => {
    void loadProfile();
    void loadMemory();
    // Session-scoped request; the view is remounted per company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSaveName = async (event: React.FormEvent) => {
    event.preventDefault();
    setSavingName(true);
    setNameFeedback(null);
    try {
      const updated = await updateDisplayName(displayName, request);
      setProfile(updated);
      setDisplayName(updated.display_name ?? '');
      await onProfileChanged();
      setNameFeedback({ tone: 'success', text: 'Display name saved.' });
    } catch (error: unknown) {
      setNameFeedback({
        tone: 'error',
        text: message(error, 'Could not update your display name.'),
      });
    } finally {
      setSavingName(false);
    }
  };

  const handleAvatarFile = async (file: File | undefined) => {
    if (!file) return;
    setAvatarBusy(true);
    setAvatarFeedback(null);
    try {
      const updated = await uploadAvatar(file, request);
      setProfile(updated);
      await onProfileChanged();
      setAvatarFeedback({ tone: 'success', text: 'Profile picture updated.' });
    } catch (error: unknown) {
      setAvatarFeedback({
        tone: 'error',
        text: message(error, 'Could not upload the profile picture.'),
      });
    } finally {
      setAvatarBusy(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleRemoveAvatar = async () => {
    if (!window.confirm('Remove your profile picture?')) return;
    setAvatarBusy(true);
    setAvatarFeedback(null);
    try {
      const updated = await removeAvatar(request);
      setProfile(updated);
      await onProfileChanged();
      setAvatarFeedback({ tone: 'success', text: 'Profile picture removed.' });
    } catch (error: unknown) {
      setAvatarFeedback({
        tone: 'error',
        text: message(error, 'Could not remove the profile picture.'),
      });
    } finally {
      setAvatarBusy(false);
    }
  };

  const handlePassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setPasswordFeedback(null);
    if (newPassword !== confirmPassword) {
      setPasswordFeedback({ tone: 'error', text: 'New passwords do not match.' });
      return;
    }
    setPasswordBusy(true);
    try {
      const result = await changePassword(currentPassword, newPassword, request);
      setPasswordChanged(result.sessions_revoked);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordFeedback({
        tone: 'success',
        text: result.sessions_revoked
          ? 'Password changed. All sessions were revoked; sign in again.'
          : 'Password changed.',
      });
    } catch (error: unknown) {
      setPasswordFeedback({
        tone: 'error',
        text: message(error, 'Could not change your password.'),
      });
    } finally {
      setPasswordBusy(false);
    }
  };

  const handleSaveMemory = async (event: React.FormEvent) => {
    event.preventDefault();
    setMemoryBusy(true);
    setMemoryFeedback(null);
    try {
      const saved = await saveMemory(memoryKey, memoryValue, request);
      setMemories((prev) => [saved, ...prev.filter((entry) => entry.id !== saved.id)]);
      setMemoryKey('');
      setMemoryValue('');
      setMemoryFeedback({ tone: 'success', text: 'Memory saved for this account.' });
    } catch (error: unknown) {
      setMemoryFeedback({
        tone: 'error',
        text: message(error, 'Could not save memory.'),
      });
    } finally {
      setMemoryBusy(false);
    }
  };

  const handleDeleteMemory = async (entry: UserMemoryOut) => {
    if (!window.confirm(`Delete saved memory “${entry.key}”? This cannot be undone.`)) return;
    setMemoryBusy(true);
    setMemoryFeedback(null);
    try {
      await deleteMemory(entry.id, request);
      setMemories((prev) => prev.filter((item) => item.id !== entry.id));
      setMemoryFeedback({ tone: 'success', text: 'Memory deleted.' });
    } catch (error: unknown) {
      setMemoryFeedback({
        tone: 'error',
        text: message(error, 'Could not delete memory.'),
      });
    } finally {
      setMemoryBusy(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-[1200px] space-y-4 p-4 sm:p-5 lg:p-6">
      <PageHeader
        eyebrow="Account"
        title="Profile & Memory"
        description="Your account identity, profile picture, password and the explicit memory the AI may use. Company context still comes from your verified membership."
        actions={
          <>
            <button
              type="button"
              onClick={() => onNavigate('settings')}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              Workspace settings
            </button>
            <button
              type="button"
              onClick={() => void loadProfile()}
              disabled={loading}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              Refresh
            </button>
          </>
        }
      />

      {loadError && <ErrorBanner message={loadError} onRetry={() => void loadProfile()} />}

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.1fr_1fr]">
        <div className="space-y-3">
          <SectionCard
            title={
              <>
                <UserRound className="h-4 w-4 text-brand-400" /> Account identity
              </>
            }
            description="Email is an account identifier, never used as your display name."
          >
            {loading && !profile ? (
              <SkeletonBlock className="h-28" />
            ) : profile ? (
              <>
                <div className="flex flex-wrap items-center gap-4">
                  <UserAvatar size="lg" />
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-ink-100">
                      {profile.display_name || 'No display name set'}
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-ink-400">
                      <Mail className="h-3 w-3 shrink-0" />
                      <span className="truncate">{profile.email}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <StatusPill status={profile.role} />
                      <span className="text-[10px] text-ink-500">{profile.company_name}</span>
                      {profile.has_avatar && (
                        <span className="text-[10px] text-brand-300">picture set</span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="sr-only"
                    onChange={(event) => void handleAvatarFile(event.target.files?.[0])}
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={avatarBusy}
                    className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
                  >
                    {avatarBusy ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <ImagePlus className="h-3.5 w-3.5" />
                    )}
                    Upload picture
                  </button>
                  {profile.has_avatar && (
                    <button
                      type="button"
                      onClick={() => void handleRemoveAvatar()}
                      disabled={avatarBusy}
                      className="sp-btn-danger px-2.5 py-1.5 text-[10px]"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Remove
                    </button>
                  )}
                  <span className="text-[9px] text-ink-500">PNG, JPEG or WebP · max 1 MiB</span>
                </div>
                {avatarFeedback && (
                  <p
                    className={`mt-2 text-[10px] ${
                      avatarFeedback.tone === 'success' ? 'text-brand-300' : 'text-rose-300'
                    }`}
                  >
                    {avatarFeedback.text}
                  </p>
                )}
              </>
            ) : null}
          </SectionCard>

          <SectionCard
            title={
              <>
                <UserRound className="h-4 w-4 text-brand-400" /> Display name
              </>
            }
            description="The only name SupportPilot shows. It is never inferred from your email."
          >
            <form onSubmit={(event) => void handleSaveName(event)} className="space-y-2">
              <label className="block space-y-1">
                <span className="sp-label">Display name</span>
                <input
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  maxLength={120}
                  className="sp-input"
                  placeholder="e.g. Abdul Aziz"
                />
              </label>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-h-4 text-[10px]">
                  {nameFeedback && (
                    <span
                      className={
                        nameFeedback.tone === 'success' ? 'text-brand-300' : 'text-rose-300'
                      }
                    >
                      {nameFeedback.text}
                    </span>
                  )}
                </span>
                <button
                  type="submit"
                  disabled={savingName || !displayName.trim()}
                  className="sp-btn-primary px-3 py-1.5 text-[11px]"
                >
                  {savingName && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Save name
                </button>
              </div>
            </form>
            <p className="mt-2 rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-2 text-[10px] leading-relaxed text-ink-500">
              Email changes are not available: this deployment has no verification-email
              delivery. Contact an administrator for account recovery.
            </p>
          </SectionCard>

          <SectionCard
            title={
              <>
                <Building2 className="h-4 w-4 text-brand-400" /> Company memberships
              </>
            }
            description="Membership, not your user account, determines workspace access."
            bodyClassName="p-2"
          >
            {profile ? (
              <ul className="space-y-1">
                {profile.memberships.map((membership) => (
                  <li
                    key={membership.id}
                    className={`flex items-center gap-2 rounded-xl px-2.5 py-2 text-[11px] ${
                      membership.company_id === profile.company_id
                        ? 'border border-brand-500/20 bg-brand-500/5'
                        : ''
                    }`}
                  >
                    <Building2 className="h-3.5 w-3.5 shrink-0 text-ink-500" />
                    <span className="min-w-0 flex-1 truncate text-ink-300">
                      {membership.company_id === profile.company_id
                        ? profile.company_name
                        : membership.company_name || `Workspace #${membership.company_id}`}
                    </span>
                    <span className="capitalize text-ink-500">{membership.role}</span>
                    <StatusPill status={membership.status} />
                    {membership.company_id === profile.company_id && (
                      <span className="text-[9px] text-brand-300">current</span>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <SkeletonBlock className="m-2 h-16" />
            )}
          </SectionCard>
        </div>

        <div className="space-y-3">
          <SectionCard
            title={
              <>
                <KeyRound className="h-4 w-4 text-brand-400" /> Password
              </>
            }
            description="Changing your password revokes every existing session."
          >
            <form onSubmit={(event) => void handlePassword(event)} className="space-y-2">
              {[
                {
                  label: 'Current password',
                  value: currentPassword,
                  set: setCurrentPassword,
                  autoComplete: 'current-password',
                },
                {
                  label: 'New password',
                  value: newPassword,
                  set: setNewPassword,
                  autoComplete: 'new-password',
                },
                {
                  label: 'Confirm new password',
                  value: confirmPassword,
                  set: setConfirmPassword,
                  autoComplete: 'new-password',
                },
              ].map((field) => (
                <label key={field.label} className="block space-y-1">
                  <span className="sp-label">{field.label}</span>
                  <input
                    type="password"
                    value={field.value}
                    onChange={(event) => field.set(event.target.value)}
                    autoComplete={field.autoComplete}
                    className="sp-input"
                  />
                </label>
              ))}
              <p className="text-[9px] text-ink-500">
                Minimum 12 characters with at least one letter and one digit.
              </p>
              {passwordFeedback && (
                <p
                  className={`text-[10px] ${
                    passwordFeedback.tone === 'success' ? 'text-brand-300' : 'text-rose-300'
                  }`}
                >
                  {passwordFeedback.text}
                </p>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="submit"
                  disabled={
                    passwordBusy || !currentPassword || !newPassword || !confirmPassword
                  }
                  className="sp-btn-primary px-3 py-1.5 text-[11px]"
                >
                  {passwordBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Change password
                </button>
                {passwordChanged && (
                  <button
                    type="button"
                    onClick={onLogout}
                    disabled={isBusy}
                    className="sp-btn-secondary px-3 py-1.5 text-[11px]"
                  >
                    Sign in again
                  </button>
                )}
              </div>
            </form>
          </SectionCard>

          <SectionCard
            title={
              <>
                <Brain className="h-4 w-4 text-brand-400" /> Saved memory
              </>
            }
            description="Explicit facts included in your own AI context. Never shared with another user."
            actions={
              <button
                type="button"
                onClick={() => void loadMemory()}
                disabled={memoriesLoading}
                className="inline-flex items-center gap-1 text-[10px] font-medium text-brand-300 hover:text-brand-200 disabled:opacity-50"
              >
                {memoriesLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <RefreshCw className="h-3 w-3" />
                )}
                Reload
              </button>
            }
          >
            {memoriesError && (
              <ErrorBanner message={memoriesError} onRetry={() => void loadMemory()} />
            )}
            {memories.length === 0 ? (
              <EmptyState
                icon={Brain}
                title="No saved memory"
                description="Add a durable fact such as a preferred name or response preference."
                className="py-6"
              />
            ) : (
              <ul className="space-y-1.5">
                {memories.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex items-start gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-2.5 py-2"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="font-mono text-[10px] text-brand-300">{entry.key}</div>
                      <div className="break-words text-[11px] text-ink-300">{entry.value}</div>
                      <div className="mt-0.5 text-[9px] text-ink-500">
                        Updated {formatDateTime(entry.updated_at)}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteMemory(entry)}
                      disabled={memoryBusy}
                      className="rounded-lg p-1 text-ink-500 hover:bg-danger/10 hover:text-rose-300"
                      aria-label={`Delete memory ${entry.key}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <form onSubmit={(event) => void handleSaveMemory(event)} className="mt-3 space-y-2">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-[0.8fr_1.2fr]">
                <input
                  value={memoryKey}
                  onChange={(event) => setMemoryKey(event.target.value)}
                  placeholder="key (e.g. preferred_name)"
                  aria-label="Memory key"
                  className="sp-input py-2 text-[11px]"
                />
                <input
                  value={memoryValue}
                  onChange={(event) => setMemoryValue(event.target.value)}
                  placeholder="Value"
                  aria-label="Memory value"
                  className="sp-input py-2 text-[11px]"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-h-4 text-[10px]">
                  {memoryFeedback && (
                    <span
                      className={
                        memoryFeedback.tone === 'success' ? 'text-brand-300' : 'text-rose-300'
                      }
                    >
                      {memoryFeedback.text}
                    </span>
                  )}
                </span>
                <button
                  type="submit"
                  disabled={memoryBusy || !memoryKey.trim() || !memoryValue.trim()}
                  className="sp-btn-primary px-3 py-1.5 text-[11px]"
                >
                  {memoryBusy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Plus className="h-3.5 w-3.5" />
                  )}
                  Save memory
                </button>
              </div>
            </form>
          </SectionCard>

          <div className="rounded-2xl border border-ink-800 bg-surface/60 p-3 text-[10px] leading-relaxed text-ink-500">
            <div className="flex items-center gap-1.5 font-medium text-ink-300">
              <ShieldCheck className="h-3.5 w-3.5 text-brand-400" /> Privacy
            </div>
            <p className="mt-1">
              Conversations and memory are scoped to your user account and active company.
              Deleting a conversation removes its stored messages; deleting a memory entry
              removes it immediately.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
