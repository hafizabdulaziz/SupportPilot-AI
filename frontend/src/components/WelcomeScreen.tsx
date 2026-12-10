import React from 'react';
import { Package, Truck, RotateCcw, HelpCircle, Sparkles, ArrowRight } from 'lucide-react';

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
      title: 'Order Status & Tracking',
      description: 'Check where your order is or inspect item details.',
      prompt: 'Where is my order #ORD-1001? Can you check its status and shipping details?',
      badgeColor: 'bg-blue-500/10 text-blue-400 border-blue-500/20',
    },
    {
      icon: Truck,
      title: 'Delivery Delay',
      description: 'Inquire about delayed shipments or courier issues.',
      prompt: 'My delivery for order #ORD-1002 is delayed. Can you check what happened with the courier?',
      badgeColor: 'bg-amber-500/10 text-amber-400 border-amber-500/20',
    },
    {
      icon: RotateCcw,
      title: 'Returns & Refunds',
      description: 'Initiate a return request or check refund status.',
      prompt: 'I want to request a return and refund for order #ORD-1003 because the item was damaged.',
      badgeColor: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
    },
    {
      icon: HelpCircle,
      title: 'Product Inquiries',
      description: 'Ask questions about product specifications or compatibility.',
      prompt: 'Can you help me understand the warranty and compatibility specifications for your smart home hub?',
      badgeColor: 'bg-purple-500/10 text-purple-400 border-purple-500/20',
    },
  ];

  return (
    <div className="flex flex-1 flex-col items-center justify-center p-6 max-w-4xl mx-auto w-full">
      {/* Hero Icon */}
      <div className="relative mb-6">
        <div className="absolute -inset-1 rounded-3xl bg-gradient-to-r from-indigo-500 to-purple-600 opacity-30 blur-xl animate-pulse" />
        <div className="relative flex h-20 w-20 items-center justify-center rounded-2xl border border-indigo-500/30 bg-slate-900 text-indigo-400 shadow-2xl">
          <Sparkles className="h-10 w-10 text-indigo-400" />
        </div>
      </div>

      {/* Title & Description */}
      <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-slate-100 text-center mb-3">
        How can I help you today?
      </h2>
      <p className="text-sm md:text-base text-slate-400 text-center max-w-lg mb-10 leading-relaxed">
        Welcome to <span className="text-indigo-400 font-medium">NexusSupport AI</span>. I am your automated customer support assistant, ready to assist with orders, delivery tracking, refunds, and product inquiries.
      </p>

      {/* Suggested Prompts Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 w-full">
        {suggestedPrompts.map((item, index) => {
          const IconComponent = item.icon;
          return (
            <button
              key={index}
              onClick={() => onSelectPrompt(item.prompt)}
              className="group relative flex flex-col text-left p-5 rounded-2xl border border-slate-800 bg-slate-900/60 hover:bg-slate-900 hover:border-indigo-500/40 transition-all duration-200 shadow-sm hover:shadow-xl hover:shadow-indigo-500/5"
            >
              <div className="flex items-center justify-between mb-3">
                <div className={`p-2.5 rounded-xl border ${item.badgeColor}`}>
                  <IconComponent className="h-5 w-5" />
                </div>
                <div className="rounded-full bg-slate-800 p-1.5 text-slate-400 group-hover:bg-indigo-600 group-hover:text-white transition-all">
                  <ArrowRight className="h-3.5 w-3.5" />
                </div>
              </div>
              <h3 className="text-sm font-semibold text-slate-200 group-hover:text-indigo-300 transition-colors mb-1">
                {item.title}
              </h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                {item.description}
              </p>
            </button>
          );
        })}
      </div>
    </div>
  );
};
