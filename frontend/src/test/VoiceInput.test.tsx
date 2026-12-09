import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { ChatPage } from '../pages/ChatPage';
import { AdminPage } from '../pages/AdminPage';
import { kbApi, widgetKeyApi, chatApi } from '../api/client';
import type { SpeechRecognitionInstance } from '../hooks/useVoiceInput';

vi.mock('../api/client', () => ({
  kbApi: {
    list: vi.fn(),
    listDocuments: vi.fn(),
    create: vi.fn(),
    delete: vi.fn(),
    deleteDocument: vi.fn(),
  },
  widgetKeyApi: {
    list: vi.fn(),
    create: vi.fn(),
    revoke: vi.fn(),
  },
  uploadApi: {
    upload: vi.fn(),
  },
  chatApi: {
    send: vi.fn(),
  },
}));

class MockSpeechRecognition implements SpeechRecognitionInstance {
  static instances: MockSpeechRecognition[] = [];

  continuous = false;
  interimResults = false;
  lang = 'en-US';
  onresult: SpeechRecognitionInstance['onresult'] = null;
  onerror: SpeechRecognitionInstance['onerror'] = null;
  onend: SpeechRecognitionInstance['onend'] = null;
  start = vi.fn();
  stop = vi.fn(() => {
    this.onend?.();
  });
  abort = vi.fn();

  constructor() {
    MockSpeechRecognition.instances.push(this);
  }

  emitResult(results: Array<{ transcript: string; isFinal: boolean }>, resultIndex = 0) {
    const mapped = results.map((r) => ({
      isFinal: r.isFinal,
      length: 1,
      0: { transcript: r.transcript },
    }));
    this.onresult?.({
      resultIndex,
      results: Object.assign(mapped, { length: mapped.length }),
    });
  }

  emitError(error: string) {
    this.onerror?.({ error });
  }
}

describe('Voice Input in ChatPage & AdminPage', () => {
  const win = window as unknown as {
    SpeechRecognition?: unknown;
    webkitSpeechRecognition?: unknown;
  };
  const originalSpeechRecognition = win.SpeechRecognition;
  const originalWebkitSpeechRecognition = win.webkitSpeechRecognition;

  beforeEach(() => {
    MockSpeechRecognition.instances = [];
    win.SpeechRecognition = MockSpeechRecognition;
    win.webkitSpeechRecognition = undefined;

    vi.mocked(kbApi.list).mockResolvedValue({
      data: [
        {
          id: 'kb-1',
          display_name: 'Support Docs',
          vectors_count: 12,
          created_at: '2026-01-01T00:00:00Z',
        },
      ],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as never,
    });

    vi.mocked(kbApi.listDocuments).mockResolvedValue({
      data: [],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as never,
    });

    vi.mocked(widgetKeyApi.list).mockResolvedValue({
      data: [],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as never,
    });

    vi.mocked(chatApi.send).mockResolvedValue({
      data: {
        answer: 'Here is the grounded answer.',
        sources: [],
        query: 'How does billing work?',
        kb_id: 'kb-1',
      },
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as never,
    });
  });

  afterEach(() => {
    win.SpeechRecognition = originalSpeechRecognition;
    win.webkitSpeechRecognition = originalWebkitSpeechRecognition;
    vi.clearAllMocks();
  });

  it('dictates interim and final speech into ChatPage and appends cleanly to existing text', async () => {
    render(<ChatPage />);

    const textarea = (await screen.findByPlaceholderText(
      /Ask anything about Support Docs/i
    )) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: 'Please explain' } });

    const micBtn = screen.getByRole('button', { name: /start voice input/i });
    fireEvent.click(micBtn);

    expect(MockSpeechRecognition.instances).toHaveLength(1);
    const rec = MockSpeechRecognition.instances[0];
    expect(rec.continuous).toBe(true);
    expect(rec.interimResults).toBe(true);
    expect(rec.start).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Listening\.\.\. Speak your question/i)).toBeTruthy();

    act(() => {
      rec.emitResult([{ transcript: 'how billing', isFinal: false }], 0);
    });
    expect(textarea.value).toBe('Please explain how billing');

    act(() => {
      rec.emitResult([{ transcript: 'how billing works in detail', isFinal: true }], 0);
    });
    expect(textarea.value).toBe('Please explain how billing works in detail');

    // Sending aborts recognition and prevents late events from repopulating cleared input
    const sendBtn = screen.getByRole('button', { name: /send message/i });
    fireEvent.click(sendBtn);

    expect(rec.abort).toHaveBeenCalledTimes(1);
    expect(textarea.value).toBe('');

    act(() => {
      rec.emitResult([{ transcript: 'stale transcript', isFinal: true }], 0);
    });
    expect(textarea.value).toBe('');

    await waitFor(() => {
      expect(chatApi.send).toHaveBeenCalledWith('Please explain how billing works in detail', 'kb-1');
    });
  });

  it('shows clear permission error in AdminPage when microphone access is denied', async () => {
    render(<AdminPage />);

    await waitFor(() => {
      expect(screen.getAllByText('Support Docs').length).toBeGreaterThan(0);
    });

    const micBtn = screen.getByRole('button', { name: /start voice input/i });
    fireEvent.click(micBtn);

    const rec = MockSpeechRecognition.instances[0];
    act(() => {
      rec.emitError('not-allowed');
    });

    expect(
      screen.getByText(/Microphone permission denied\. Allow mic access in your browser\./i)
    ).toBeTruthy();
    expect(
      screen.getByRole('button', { name: /start voice input/i }).getAttribute('aria-pressed')
    ).toBe('false');
  });

  it('handles browsers without SpeechRecognition gracefully', async () => {
    win.SpeechRecognition = undefined;
    win.webkitSpeechRecognition = undefined;

    render(<AdminPage />);

    await waitFor(() => {
      expect(screen.getAllByText('Support Docs').length).toBeGreaterThan(0);
    });

    const micBtn = screen.getByRole('button', { name: /start voice input/i });
    fireEvent.click(micBtn);

    expect(
      screen.getByText(/Voice input is not supported in this browser/i)
    ).toBeTruthy();
  });

  it('forwards conversation history on follow-up questions in ChatPage', async () => {
    vi.mocked(chatApi.send)
      .mockResolvedValueOnce({
        data: {
          answer: 'Janumet XR® – Overview',
          sources: [],
          query: 'tell me about Janumet XR',
          kb_id: 'kb-1',
        },
        status: 200,
        statusText: 'OK',
        headers: {},
        config: {} as never,
      })
      .mockResolvedValueOnce({
        data: {
          answer: 'Visit https://telyrx.com/medications/janumet-xr',
          sources: [],
          query: 'how can I buy this',
          kb_id: 'kb-1',
        },
        status: 200,
        statusText: 'OK',
        headers: {},
        config: {} as never,
      });

    render(<ChatPage />);

    const textarea = (await screen.findByPlaceholderText(
      /Ask anything about Support Docs/i
    )) as HTMLTextAreaElement;
    const sendBtn = screen.getByRole('button', { name: /send message/i });

    fireEvent.change(textarea, { target: { value: 'tell me about Janumet XR' } });
    fireEvent.click(sendBtn);

    await screen.findByText('Janumet XR® – Overview');

    fireEvent.change(textarea, { target: { value: 'how can I buy this' } });
    fireEvent.click(sendBtn);

    await waitFor(() => {
      expect(chatApi.send).toHaveBeenCalledTimes(2);
    });

    expect(chatApi.send).toHaveBeenNthCalledWith(2, 'how can I buy this', 'kb-1', undefined, [
      { role: 'user', content: 'tell me about Janumet XR' },
      { role: 'assistant', content: 'Janumet XR® – Overview' },
    ]);
  });
});
