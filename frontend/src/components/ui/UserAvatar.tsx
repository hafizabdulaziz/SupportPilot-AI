import React, { useEffect, useState } from 'react';
import { UserRound } from 'lucide-react';
import { useAuth, useAuthState } from '../../auth/AuthContext.tsx';

const SIZES = {
  sm: 'h-7 w-7 rounded-lg text-[9px]',
  md: 'h-8 w-8 rounded-full text-[10px]',
  lg: 'h-12 w-12 rounded-2xl text-sm',
} as const;

export function realNameInitials(displayName: string | null | undefined): string {
  if (!displayName) return '';
  return displayName
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('');
}

/**
 * One authoritative avatar for the signed-in user. Real uploaded images come
 * from the authenticated backend endpoint; otherwise a real display-name
 * initial or a neutral account icon is shown. The email prefix is never used.
 */
export const UserAvatar: React.FC<{ size?: keyof typeof SIZES; className?: string }> = ({
  size = 'md',
  className = '',
}) => {
  const auth = useAuth();
  const state = useAuthState();
  const user = state.user;
  const [avatarUrl, setAvatarUrl] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;
    setAvatarUrl(null);
    if (!user?.has_avatar) return () => {};
    void auth
      .blob('/api/profile/avatar')
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setAvatarUrl(objectUrl);
      })
      .catch(() => {
        if (active) setAvatarUrl(null);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [auth, user?.has_avatar, user?.avatar_updated_at]);

  const initials = realNameInitials(user?.display_name);

  return (
    <span
      className={`flex shrink-0 items-center justify-center overflow-hidden border border-brand-500/25 bg-brand-500/10 font-semibold text-brand-200 ${SIZES[size]} ${className}`}
      aria-hidden="true"
    >
      {avatarUrl ? (
        <img src={avatarUrl} alt="" className="h-full w-full object-cover" />
      ) : initials ? (
        initials
      ) : (
        <UserRound className={size === 'lg' ? 'h-5 w-5' : 'h-4 w-4'} />
      )}
    </span>
  );
};
