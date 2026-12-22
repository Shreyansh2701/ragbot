import React, { useState } from 'react';
import { X } from 'lucide-react';
import { KBEnvironment } from '../types';

interface CreateKbModalProps {
  open: boolean;
  creating: boolean;
  error?: string | null;
  onClose: () => void;
  onCreate: (name: string, environment: KBEnvironment) => Promise<void>;
}

export const CreateKbModal: React.FC<CreateKbModalProps> = ({
  open,
  creating,
  error,
  onClose,
  onCreate,
}) => {
  const [name, setName] = useState('');
  const [environment, setEnvironment] = useState<KBEnvironment>('test');
  const [localError, setLocalError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 3 || trimmed.length > 60) {
      setLocalError('Name must be between 3 and 60 characters.');
      return;
    }
    setLocalError(null);
    try {
      await onCreate(trimmed, environment);
      setName('');
      setEnvironment('test');
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } }; message?: string };
      setLocalError(axiosErr.response?.data?.detail || axiosErr.message || 'Failed to create knowledge base.');
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/50 dark:bg-black/70 backdrop-blur-[1px] flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[22px] p-6 sm:p-7 shadow-[0_24px_48px_rgba(0,0,0,0.18)]">
        <div className="flex items-center justify-between mb-5">
          <h2 className="font-display text-2xl font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
            Create Knowledge Base
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-full text-[#616161] dark:text-[#93939f] hover:text-[#17171c] dark:hover:text-white hover:bg-[#eeece7] dark:hover:bg-white/10 transition-colors"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {(localError || error) && (
          <div className="mb-4 p-3 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000] text-[#b30000] dark:text-[#ffad9b] text-xs">
            {localError || error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5">
              Knowledge Base Name
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Support Documentation"
              minLength={3}
              maxLength={60}
              required
              autoFocus
              className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] focus:border-[#9b60aa] rounded-[4px] px-3.5 py-2.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] focus:outline-none"
            />
            <p className="text-[11px] text-[#555562] dark:text-[#93939f] mt-1.5">
              3–60 characters; unique within your workspace and environment.
            </p>
          </div>

          <div>
            <label className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5">
              Environment
            </label>
            <div className="grid grid-cols-2 gap-2">
              {(['test', 'live'] as const).map((env) => (
                <button
                  key={env}
                  type="button"
                  onClick={() => setEnvironment(env)}
                  className={`px-3 py-2 rounded-[8px] border text-left transition-colors ${
                    environment === env
                      ? 'border-[#17171c] dark:border-white bg-[#eeece7] dark:bg-[#222229]'
                      : 'border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115]'
                  }`}
                >
                  <div className="font-mono text-xs uppercase text-[#17171c] dark:text-white flex items-center justify-between gap-1">
                    <span>{env}</span>
                  </div>
                  <div className="text-[11px] text-[#555562] dark:text-[#93939f]">
                    {env === 'test' ? 'Sandbox (wk_test_)' : 'Production (wk_live_)'}
                  </div>
                </button>
              ))}
            </div>
            <p className="text-[11px] text-[#555562] dark:text-[#93939f] mt-1.5">
              Test knowledge bases are isolated from live traffic and use wk_test_ widget keys. Live knowledge bases are for production traffic and use wk_live_ keys.
            </p>
          </div>

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-xs font-medium text-[#212121] dark:text-[#d9d9dd] hover:border-[#17171c] dark:hover:border-white/50 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating || name.trim().length < 3}
              className="px-5 py-2 rounded-[32px] text-xs font-medium bg-[#17171c] dark:bg-white hover:bg-[#003c33] dark:hover:bg-[#edfce9] disabled:opacity-40 text-white dark:text-[#17171c] transition-colors"
            >
              {creating ? 'Creating...' : 'Create knowledge base'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
