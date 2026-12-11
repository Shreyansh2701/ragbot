import { ChatHistoryTurn } from '../api/client';
import { ChatMessage } from '../types';

const REFUSAL_PATTERNS = [
  "i don't have enough information",
  'i cannot answer',
  'chat processing error',
];

export function buildChatHistory(messages: ChatMessage[]): ChatHistoryTurn[] {
  return messages
    .filter((m) => {
      if ((m.role !== 'user' && m.role !== 'bot') || m.id === 'welcome') {
        return false;
      }
      if (m.content.startsWith('Chat refreshed.') || m.content.startsWith('Indexed ')) {
        return false;
      }
      if (m.role === 'bot') {
        const lower = m.content.toLowerCase();
        if (REFUSAL_PATTERNS.some((p) => lower.includes(p))) {
          return false;
        }
      }
      return true;
    })
    .slice(-6)
    .map((m) => ({
      role: (m.role === 'bot' ? 'assistant' : 'user') as 'user' | 'assistant',
      content: m.content.slice(0, 4000),
    }));
}
