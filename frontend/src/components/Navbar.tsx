import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { Bot, Database, LogOut, User as UserIcon } from 'lucide-react';
import { BrandMark } from './BrandMark';
import { ThemeToggle } from './ThemeToggle';
import { useTheme } from '../context/ThemeContext';

export const Navbar: React.FC = () => {
  const { user, logout } = useAuth();
  const { theme } = useTheme();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <header className="sticky top-0 z-50 border-b border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] text-[#17171c] dark:text-white transition-colors">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2.5 font-display text-lg font-normal tracking-[-0.02em] text-[#17171c] dark:text-white">
            <BrandMark className="h-6 w-6" inverted={theme === 'dark'} />
            <span>GlobalChatbot</span>
          </div>

          <nav className="flex items-center gap-1.5">
            <NavLink
              to="/admin"
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-[32px] px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? 'bg-[#17171c] text-white dark:bg-white dark:text-[#17171c]'
                    : 'text-[#616161] dark:text-[#93939f] hover:bg-[#eeece7] dark:hover:bg-white/10 hover:text-[#17171c] dark:hover:text-white'
                }`
              }
            >
              <Database className="h-3.5 w-3.5" />
              <span>Knowledge Bases</span>
            </NavLink>

            <NavLink
              to="/chat"
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-[32px] px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? 'bg-[#17171c] text-white dark:bg-white dark:text-[#17171c]'
                    : 'text-[#616161] dark:text-[#93939f] hover:bg-[#eeece7] dark:hover:bg-white/10 hover:text-[#17171c] dark:hover:text-white'
                }`
              }
            >
              <Bot className="h-3.5 w-3.5" />
              <span>Agent Console</span>
            </NavLink>
          </nav>
        </div>

        <div className="flex items-center gap-3">
          <ThemeToggle />
          {user && (
            <div className="flex items-center gap-2.5">
              <div className="flex items-center gap-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7] dark:bg-[#1b1b22] px-3 py-1 text-xs text-[#212121] dark:text-white">
                <UserIcon className="h-3.5 w-3.5 text-[#003c33] dark:text-[#edfce9]" />
                <span className="max-w-[160px] truncate font-medium">{user.email}</span>
              </div>
              <button
                onClick={handleLogout}
                title="Log out"
                className="flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] px-3 py-1 text-xs font-medium text-[#212121] dark:text-white transition-colors hover:border-[#17171c] dark:hover:border-white/50 hover:bg-[#eeece7] dark:hover:bg-white/10"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>Log out</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
