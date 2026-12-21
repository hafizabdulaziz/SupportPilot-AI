import type { LucideIcon } from 'lucide-react';
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  Building2,
  ClipboardList,
  LayoutDashboard,
  MessageSquare,
  Plug,
  Settings,
  UserRound,
  Users,
  Workflow,
} from 'lucide-react';

export type ViewId =
  | 'dashboard'
  | 'support'
  | 'orders'
  | 'agents'
  | 'workflows'
  | 'integrations'
  | 'analytics'
  | 'knowledge'
  | 'team'
  | 'company'
  | 'activity'
  | 'settings'
  | 'profile';

export type NavGroup = 'workspace' | 'operations' | 'administration';

export interface NavItemDefinition {
  id: ViewId;
  label: string;
  shortLabel: string;
  description: string;
  group: NavGroup;
  icon: LucideIcon;
  /** Searchable words in addition to the label. */
  keywords?: string[];
}

export const NAV_GROUP_LABELS: Record<NavGroup, string> = {
  workspace: 'Workspace',
  operations: 'Operations',
  administration: 'Administration',
};

export const NAV_ITEMS: NavItemDefinition[] = [
  {
    id: 'dashboard',
    label: 'Dashboard',
    shortLabel: 'Dashboard',
    description: 'Operational overview and system health',
    group: 'workspace',
    icon: LayoutDashboard,
    keywords: ['overview', 'home', 'metrics'],
  },
  {
    id: 'support',
    label: 'Support Workspace',
    shortLabel: 'Support',
    description: 'Run and review support conversations',
    group: 'workspace',
    icon: MessageSquare,
    keywords: ['chat', 'conversation', 'ticket', 'assist'],
  },
  {
    id: 'orders',
    label: 'Orders & Quotations',
    shortLabel: 'Orders',
    description: 'Customer order requests, manual quotations and fulfilment',
    group: 'operations',
    icon: ClipboardList,
    keywords: ['orders', 'quotations', 'quotes', 'fulfilment', 'customers'],
  },
  {
    id: 'agents',
    label: 'Agent Studio',
    shortLabel: 'Agents',
    description: 'Configure agents, tools and execution history',
    group: 'operations',
    icon: Bot,
    keywords: ['agent', 'registry', 'tools', 'orchestration'],
  },
  {
    id: 'workflows',
    label: 'Workflow Builder',
    shortLabel: 'Workflows',
    description: 'Configure, validate and execute workflows',
    group: 'operations',
    icon: Workflow,
    keywords: ['automation', 'n8n', 'approvals', 'executions'],
  },
  {
    id: 'integrations',
    label: 'Integrations',
    shortLabel: 'Integrations',
    description: 'Provider connections, credentials and webhooks',
    group: 'operations',
    icon: Plug,
    keywords: ['providers', 'credentials', 'webhook', 'ollama', 'n8n'],
  },
  {
    id: 'analytics',
    label: 'Analytics',
    shortLabel: 'Analytics',
    description: 'Tenant-scoped performance and volume trends',
    group: 'operations',
    icon: BarChart3,
    keywords: ['metrics', 'charts', 'report', 'performance'],
  },
  {
    id: 'knowledge',
    label: 'Knowledge Base',
    shortLabel: 'Knowledge',
    description: 'Documents, indexing and retrieval testing',
    group: 'operations',
    icon: BookOpen,
    keywords: ['rag', 'documents', 'embeddings', 'search'],
  },
  {
    id: 'team',
    label: 'Team Management',
    shortLabel: 'Team',
    description: 'Members, roles and invitations',
    group: 'administration',
    icon: Users,
    keywords: ['members', 'roles', 'invite', 'people'],
  },
  {
    id: 'company',
    label: 'Company',
    shortLabel: 'Company',
    description: 'Workspace profile and membership details',
    group: 'administration',
    icon: Building2,
    keywords: ['workspace', 'organization', 'tenant', 'profile'],
  },
  {
    id: 'activity',
    label: 'Activity & Logs',
    shortLabel: 'Activity',
    description: 'Unified tenant-scoped audit trail',
    group: 'administration',
    icon: Activity,
    keywords: ['audit', 'logs', 'events', 'history'],
  },
  {
    id: 'settings',
    label: 'Settings',
    shortLabel: 'Settings',
    description: 'Profile, appearance, security and modules',
    group: 'administration',
    icon: Settings,
    keywords: ['preferences', 'profile', 'session', 'appearance'],
  },
];

export function navItemById(id: ViewId): NavItemDefinition {
  return (
    [...NAV_ITEMS, ...HIDDEN_NAV_ITEMS].find((item) => item.id === id) ?? NAV_ITEMS[0]
  );
}

/** Reachable from the account avatar rather than the primary sidebar. */
export const HIDDEN_NAV_ITEMS: NavItemDefinition[] = [
  {
    id: 'profile',
    label: 'Profile & Memory',
    shortLabel: 'Profile',
    description: 'Account details, avatar, password and saved memory',
    group: 'administration',
    icon: UserRound,
    keywords: ['account', 'avatar', 'password', 'memory', 'identity'],
  },
];
