import React from 'react';
import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

interface ThemeToggleProps {
  compact?: boolean;
  className?: string;
}

export const ThemeToggle: React.FC<ThemeToggleProps> = ({ compact = false, className = '' }) => {
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === 'dark';

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      className={`inline-flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] text-[#17171c] dark:text-white hover:border-[#17171c] dark:hover:border-white/50 transition-colors ${
        compact ? 'p-1.5' : 'px-3 py-1.5 text-xs font-medium'
      } ${className}`}
    >
      {isDark ? (
        <Sun className="w-3.5 h-3.5 text-[#ffad9b]" />
      ) : (
        <Moon className="w-3.5 h-3.5 text-[#003c33]" />
      )}
      {!compact && <span>{isDark ? 'Light' : 'Dark'}</span>}
    </button>
  );
};
