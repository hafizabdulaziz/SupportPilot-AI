import React from 'react';
import {
  Activity,
  BookOpen,
  Bot,
  Building2,
  LayoutDashboard,
  MessageSquare,
  Users,
  Wrench,
} from 'lucide-react';

export type WorkspaceView = 'workspace' | 'dashboard' | 'team' | 'company' | 'activity';

interface WorkspaceNavProps {
  activeView: WorkspaceView;
  onSelectView: (view: WorkspaceView) => void;
  canConfigureAgents: boolean;
  onOpenAgentSettings: () => void;
  canOpenKnowledge: boolean;
  onOpenKnowledgeBase: () => void;
  canOpenAutomation: boolean;
  onOpenAutomation: () => void;
}

interface NavItem {
  key: WorkspaceView | 'agents' | 'knowledge' | 'automation';
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

export const WorkspaceNav: React.FC<WorkspaceNavProps> = ({
  activeView,
  onSelectView,
  canConfigureAgents,
  onOpenAgentSettings,
  canOpenKnowledge,
  onOpenKnowledgeBase,
  canOpenAutomation,
  onOpenAutomation,
}) => {
  const items: NavItem[] = [
    { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { key: 'workspace', label: 'Support', icon: MessageSquare },
  ];
  if (canConfigureAgents) items.push({ key: 'agents', label: 'Agents', icon: Bot });
  if (canOpenKnowledge) items.push({ key: 'knowledge', label: 'Knowledge', icon: BookOpen });
  if (canOpenAutomation) items.push({ key: 'automation', label: 'Automation', icon: Wrench });
  items.push(
    { key: 'team', label: 'Team', icon: Users },
    { key: 'company', label: 'Company', icon: Building2 },
    { key: 'activity', label: 'Activity', icon: Activity },
  );

  const handleClick = (key: NavItem['key']) => {
    if (key === 'agents') {
      onOpenAgentSettings();
      return;
    }
    if (key === 'knowledge') {
      onOpenKnowledgeBase();
      return;
    }
    if (key === 'automation') {
      onOpenAutomation();
      return;
    }
    onSelectView(key as WorkspaceView);
  };

  return (
    <nav
      aria-label="Workspace sections"
      className="flex shrink-0 items-center gap-0.5 overflow-x-auto border-b border-slate-800 bg-slate-950/80 px-2 py-1 backdrop-blur-md sm:px-4"
    >
      {items.map((item) => {
        const Icon = item.icon;
        const isActive = item.key === activeView;
        return (
          <button
            key={item.key}
            type="button"
            onClick={() => handleClick(item.key)}
            aria-current={isActive ? 'page' : undefined}
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
              isActive
                ? 'bg-indigo-600/20 text-indigo-200'
                : 'text-slate-400 hover:bg-slate-900 hover:text-slate-200'
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            <span>{item.label}</span>
          </button>
        );
      })}
    </nav>
  );
};
