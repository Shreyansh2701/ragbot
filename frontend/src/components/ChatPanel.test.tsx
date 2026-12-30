import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import '@testing-library/jest-dom/vitest';
import { render, screen, fireEvent, act, waitFor } from '@testing-library/react';
import { ThemeProvider } from '../context/ThemeContext';
import { ChatPanel } from './ChatPanel';
import { kbApi } from '../api/client';
import { ChatMessage, KnowledgeBase } from '../types';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client');
  return {
    ...actual,
    kbApi: {
      ...actual.kbApi,
      getDocumentContent: vi.fn(),
    },
  };
});

const readyKb: KnowledgeBase = {
  id: 'kb-1',
  display_name: 'Support Docs',
  environment: 'test',
  state: 'ready',
  vectors_count: 12,
  chunk_count: 12,
  document_count: 1,
  indexed_document_count: 1,
  failed_document_count: 0,
  indexing_document_count: 0,
  created_at: new Date().toISOString(),
};

function renderChatPanel(props: Partial<React.ComponentProps<typeof ChatPanel>> = {}) {
  return render(
    <ThemeProvider>
      <ChatPanel
        kb={readyKb}
        kbsCount={1}
        userEmail="user@example.com"
        messages={[]}
        sending={false}
        onSendMessage={vi.fn()}
        onResetChat={vi.fn()}
        onSubmitFeedback={vi.fn().mockResolvedValue(undefined)}
        {...props}
      />
    </ThemeProvider>
  );
}

describe('ChatPanel Phase 1', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('renders GFM markdown safely without raw HTML or javascript links', () => {
    const messages: ChatMessage[] = [
      {
        id: 'm1',
        role: 'bot',
        content: [
          '# Heading',
          '',
          'Here is **bold** text and `inlineCode`.',
          '',
          '- Item one',
          '- Item two',
          '',
          '| Plan | Limit |',
          '| --- | --- |',
          '| Pro | 100k |',
          '',
          '[Safe link](https://example.com) and [Bad link](javascript:alert(1))',
          '',
          '<img src="x" onerror="window.__xss=1" />',
          '<script>window.__xss=2</script>',
        ].join('\n'),
        timestamp: 'Just now',
      },
    ];

    const { container } = renderChatPanel({ messages });

    expect(screen.getByRole('heading', { name: 'Heading' })).toBeInTheDocument();
    expect(screen.getByText('bold').tagName).toBe('STRONG');
    expect(screen.getByText('inlineCode').tagName).toBe('CODE');
    expect(screen.getByText('Item one')).toBeInTheDocument();
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByText('Pro')).toBeInTheDocument();

    const safeLink = screen.getByRole('link', { name: 'Safe link' });
    expect(safeLink).toHaveAttribute('href', 'https://example.com');
    expect(safeLink).toHaveAttribute('rel', 'noopener noreferrer');

    expect(screen.queryByRole('link', { name: 'Bad link' })).not.toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('script')).toBeNull();
    expect((window as unknown as { __xss?: number }).__xss).toBeUndefined();
  });

  it('shows progressive generic slow-response loading copy without mentioning Groq', () => {
    vi.useFakeTimers();
    renderChatPanel({ sending: true });

    const loading = screen.getByTestId('chat-loading');
    expect(loading).toHaveTextContent('Searching your documents...');
    expect(loading.textContent).not.toMatch(/groq/i);

    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(loading).toHaveTextContent('Still working on your answer...');
    expect(loading).toHaveTextContent('4s');
    expect(loading.textContent).not.toMatch(/groq/i);

    act(() => {
      vi.advanceTimersByTime(6000);
    });
    expect(loading).toHaveTextContent('This is taking longer than usual. Thanks for waiting...');
    expect(loading).toHaveTextContent('10s');
    expect(loading.textContent).not.toMatch(/groq/i);
  });

  it('shows an accessible error state with Retry button that triggers onRetryMessage', () => {
    const onRetryMessage = vi.fn();
    const messages: ChatMessage[] = [
      { id: 'u1', role: 'user', content: 'What is our SLA?', timestamp: 'Just now' },
      {
        id: 'e1',
        role: 'system',
        content: 'Error: Request timed out.',
        retryQuery: 'What is our SLA?',
        timestamp: 'Just now',
      },
    ];

    renderChatPanel({ messages, onRetryMessage });

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Error: Request timed out.');

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(onRetryMessage).toHaveBeenCalledTimes(1);
    expect(onRetryMessage).toHaveBeenCalledWith('e1', 'What is our SLA?');
  });

  it('opens an accessible citation drawer with Retry on load error and closes on Escape', async () => {
    vi.mocked(kbApi.getDocumentContent)
      .mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValueOnce({
        data: {
          kb_id: 'kb-1',
          filename: 'guide.pdf',
          document_id: 'd1',
          raw_text: '',
          chunks: [{ chunk_index: 2, text: 'Support hours are 9 AM to 6 PM UTC.' }],
        },
      } as never);

    const messages: ChatMessage[] = [
      {
        id: 'b1',
        role: 'bot',
        content: 'Support is available weekdays.',
        sources: [
          {
            file: 'guide.pdf',
            type: 'pdf',
            location: { chunk_index: 2 },
            relevance_score: 0.91,
            excerpt: 'Support hours are 9 AM to 6 PM UTC.',
          },
        ],
        timestamp: 'Just now',
      },
    ];

    renderChatPanel({ messages });

    const chip = screen.getByRole('button', { name: /guide\.pdf/i });
    fireEvent.click(chip);

    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(await screen.findByText('Could not load the full source document.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Chunk 2')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
  });
});
