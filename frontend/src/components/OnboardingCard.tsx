import React from 'react';
import { CheckCircle2, Circle, Lock, Sparkles } from 'lucide-react';
import { OnboardingProgress } from '../types';

interface OnboardingCardProps {
  onCreateKb: () => void;
  onUseSampleDoc: () => void;
  usingSample?: boolean;
}

export const OnboardingCard: React.FC<OnboardingCardProps> = ({
  onCreateKb,
  onUseSampleDoc,
  usingSample = false,
}) => {
  return (
    <div className="max-w-2xl rounded-[16px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/45 dark:bg-[#1b1b22] p-6 sm:p-8">
      <h2 className="font-display text-[28px] font-normal tracking-[-0.02em] text-[#17171c] dark:text-white leading-tight mb-2">
        Welcome to GlobalChatbot
      </h2>
      <p className="text-sm text-[#4a4a55] dark:text-[#c7c7d1] mb-6">
        Get your first chatbot answering questions in about 3 minutes.
      </p>

      <div className="space-y-3 mb-6">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[#17171c]/20 dark:border-white/20 bg-white dark:bg-[#111115] px-4 py-3">
          <div className="flex items-center gap-3">
            <span className="w-6 h-6 rounded-full bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] font-mono text-xs flex items-center justify-center">
              1
            </span>
            <span className="text-sm font-medium text-[#17171c] dark:text-white">
              Create a knowledge base
            </span>
          </div>
          <button
            type="button"
            onClick={onCreateKb}
            className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] hover:bg-[#003c33] dark:hover:bg-[#edfce9] text-xs font-medium transition-colors"
          >
            Create knowledge base
          </button>
        </div>

        <div className="flex items-center justify-between gap-3 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white/60 dark:bg-[#111115]/50 px-4 py-3 opacity-75">
          <div className="flex items-center gap-3">
            <Lock className="w-4 h-4 text-[#616161] dark:text-[#93939f] ml-1" />
            <span className="text-sm text-[#4a4a55] dark:text-[#b4b4c0]">
              2. Upload a document
            </span>
          </div>
          <span className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
            Locked until step 1
          </span>
        </div>

        <div className="flex items-center justify-between gap-3 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white/60 dark:bg-[#111115]/50 px-4 py-3 opacity-75">
          <div className="flex items-center gap-3">
            <Lock className="w-4 h-4 text-[#616161] dark:text-[#93939f] ml-1" />
            <span className="text-sm text-[#4a4a55] dark:text-[#b4b4c0]">
              3. Ask a question
            </span>
          </div>
          <span className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
            Locked until a document is indexed
          </span>
        </div>

        <div className="flex items-center justify-between gap-3 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white/60 dark:bg-[#111115]/50 px-4 py-3 opacity-75">
          <div className="flex items-center gap-3">
            <Lock className="w-4 h-4 text-[#616161] dark:text-[#93939f] ml-1" />
            <span className="text-sm text-[#4a4a55] dark:text-[#b4b4c0]">
              4. Embed it on your site
            </span>
          </div>
          <span className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
            Locked until step 3
          </span>
        </div>
      </div>

      <div className="pt-4 border-t border-[#d9d9dd] dark:border-[#2c2c35] flex flex-wrap items-center justify-between gap-3">
        <span className="text-xs text-[#4a4a55] dark:text-[#c7c7d1]">
          Or try it instantly with a bundled guide (does not count toward quota):
        </span>
        <button
          type="button"
          onClick={onUseSampleDoc}
          disabled={usingSample}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] hover:border-[#17171c] dark:hover:border-white/50 text-xs font-medium text-[#17171c] dark:text-white disabled:opacity-50 transition-colors"
        >
          <Sparkles className="w-3.5 h-3.5 text-[#003c33] dark:text-[#edfce9]" />
          <span>{usingSample ? 'Creating & indexing sample...' : 'Use a sample document'}</span>
        </button>
      </div>
    </div>
  );
};

export const CompactOnboardingBar: React.FC<{
  progress: OnboardingProgress;
  onStepAction?: (step: keyof OnboardingProgress) => void;
}> = ({ progress, onStepAction }) => {
  const steps: Array<{ key: keyof OnboardingProgress; label: string }> = [
    { key: 'kb_created', label: 'Create knowledge base' },
    { key: 'doc_uploaded', label: 'Upload a document' },
    { key: 'chat_tested', label: 'Ask a question' },
    { key: 'widget_embedded', label: 'Embed on your site' },
  ];
  const completed = steps.filter((s) => progress[s.key]).length;
  if (completed >= 4) return null;

  return (
    <div className="mb-5 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/50 dark:bg-[#1b1b22] px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <span className="font-mono text-[11px] uppercase tracking-[0.03em] text-[#17171c] dark:text-white">
          Setup checklist · {completed} of 4 complete
        </span>
        <div className="w-28 h-1.5 rounded-full bg-[#d9d9dd] dark:bg-[#2c2c35] overflow-hidden">
          <div
            className="h-full bg-[#003c33] dark:bg-[#edfce9] transition-all"
            style={{ width: `${(completed / 4) * 100}%` }}
          />
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {steps.map((s) => {
          const done = progress[s.key];
          return (
            <button
              key={s.key}
              type="button"
              onClick={() => !done && onStepAction?.(s.key)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[30px] border text-[11px] transition-colors ${
                done
                  ? 'bg-[#edfce9] dark:bg-[#003c33] border-[#003c33]/20 dark:border-white/15 text-[#003c33] dark:text-[#edfce9]'
                  : 'bg-white dark:bg-[#111115] border-[#d9d9dd] dark:border-[#2c2c35] text-[#4a4a55] dark:text-[#c7c7d1] hover:border-[#17171c]'
              }`}
            >
              {done ? <CheckCircle2 className="w-3 h-3" /> : <Circle className="w-3 h-3" />}
              <span>{s.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
