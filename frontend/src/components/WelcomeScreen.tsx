import React from 'react';
import { ArrowRight, BookOpen, Package, RotateCcw, Sparkles, Truck } from 'lucide-react';

interface WelcomeScreenProps {
  onSelectPrompt: (promptText: string) => void;
}

interface SuggestedPrompt {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  description: string;
  prompt: string;
  badgeColor: string;
}

export const WelcomeScreen: React.FC<WelcomeScreenProps> = ({ onSelectPrompt }) => {
  const suggestedPrompts: SuggestedPrompt[] = [
    {
      icon: Package,
      title: 'Order help',
      description: 'Check order status, items or modification eligibility. Have your Order ID ready.',
      prompt: 'Please check my order status.',
      badgeColor: 'border-brand-500/25 bg-brand-500/10 text-brand-300',
    },
    {
      icon: Truck,
      title: 'Delivery question',
      description: 'Inspect tenant-scoped tracking details and confirmed delivery estimates.',
      prompt: 'Can you help me with a delivery issue?',
      badgeColor: 'border-cyan-400/25 bg-cyan-400/10 text-cyan-300',
    },
    {
      icon: RotateCcw,
      title: 'Refund eligibility',
      description: 'Evaluate the current policy outcome. No refund is issued automatically.',
      prompt: 'I want to check refund eligibility for my order.',
      badgeColor: 'border-gold-400/25 bg-gold-400/10 text-gold-300',
    },
    {
      icon: BookOpen,
      title: 'Company knowledge',
      description: 'Search your company FAQ and indexed documents for a policy answer.',
      prompt: 'What is your return policy?',
      badgeColor: 'border-violet-500/25 bg-violet-500/10 text-violet-300',
    },
  ];

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-1 flex-col items-center justify-center p-6">
      <div className="relative mb-5">
        <div className="absolute -inset-1 animate-pulse rounded-3xl bg-gradient-to-r from-brand-400 to-violet-500 opacity-25 blur-xl motion-reduce:animate-none" />
        <div className="relative flex h-16 w-16 items-center justify-center rounded-2xl border border-brand-500/25 bg-ink-900 text-brand-300 shadow-2xl">
          <Sparkles className="h-8 w-8" />
        </div>
      </div>

      <h2 className="mb-2 text-center text-xl font-semibold tracking-tight text-ink-100 md:text-2xl">
        How can I help today?
      </h2>
      <p className="mb-8 max-w-lg text-center text-xs leading-relaxed text-ink-400 md:text-sm">
        Ask about orders, delivery, refunds, products or your company&apos;s support knowledge.
        Include an Order ID when you have one so the agent can verify the right records.
      </p>

      <div className="grid w-full grid-cols-1 gap-3 md:grid-cols-2">
        {suggestedPrompts.map((item) => {
          const IconComponent = item.icon;
          return (
            <button
              key={item.title}
              type="button"
              onClick={() => onSelectPrompt(item.prompt)}
              className="group relative flex flex-col rounded-2xl border border-ink-800 bg-ink-900/60 p-4 text-left shadow-sm transition-all duration-200 hover:border-brand-500/30 hover:bg-ink-900 hover:shadow-lg hover:shadow-brand-500/5"
            >
              <div className="mb-3 flex items-center justify-between">
                <div className={`rounded-xl border p-2 ${item.badgeColor}`}>
                  <IconComponent className="h-4 w-4" />
                </div>
                <div className="rounded-full bg-ink-800 p-1.5 text-ink-400 transition-all group-hover:bg-brand-500 group-hover:text-ink-950">
                  <ArrowRight className="h-3.5 w-3.5" />
                </div>
              </div>
              <h3 className="mb-1 text-xs font-semibold text-ink-200 transition-colors group-hover:text-brand-200">
                {item.title}
              </h3>
              <p className="text-[10px] leading-relaxed text-ink-400">{item.description}</p>
            </button>
          );
        })}
      </div>
    </div>
  );
};
