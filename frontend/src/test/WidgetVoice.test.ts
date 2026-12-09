import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

interface MockSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: ReturnType<typeof vi.fn>;
  stop: ReturnType<typeof vi.fn>;
  abort: ReturnType<typeof vi.fn>;
}

describe('Embeddable Widget (static/widget.js) Voice Input', () => {
  const widgetPath = path.resolve(__dirname, '../../../static/widget.js');
  const widgetSource = fs.readFileSync(widgetPath, 'utf-8');

  let recInstances: MockSpeechRecognition[] = [];
  const win = window as unknown as {
    SpeechRecognition?: new () => MockSpeechRecognition;
    webkitSpeechRecognition?: new () => MockSpeechRecognition;
    speechSynthesis?: {
      speak: ReturnType<typeof vi.fn>;
      cancel: ReturnType<typeof vi.fn>;
      getVoices: ReturnType<typeof vi.fn>;
      onvoiceschanged: (() => void) | null;
    };
  };

  const originalSpeechRecognition = win.SpeechRecognition;
  const originalWebkitSpeechRecognition = win.webkitSpeechRecognition;
  const originalSpeechSynthesis = win.speechSynthesis;
  const originalFetch = globalThis.fetch;

  function loadWidget(withSpeechRecognition = true) {
    recInstances = [];
    if (withSpeechRecognition) {
      class FakeSpeechRecognition implements MockSpeechRecognition {
        continuous = false;
        interimResults = false;
        lang = 'en-US';
        onresult: MockSpeechRecognition['onresult'] = null;
        onerror: MockSpeechRecognition['onerror'] = null;
        onend: MockSpeechRecognition['onend'] = null;
        start = vi.fn();
        stop = vi.fn(() => {
          this.onend?.();
        });
        abort = vi.fn();

        constructor() {
          recInstances.push(this);
        }
      }
      win.SpeechRecognition = FakeSpeechRecognition;
      win.webkitSpeechRecognition = undefined;
    } else {
      win.SpeechRecognition = undefined;
      win.webkitSpeechRecognition = undefined;
    }

    win.speechSynthesis = {
      speak: vi.fn(),
      cancel: vi.fn(),
      getVoices: vi.fn(() => []),
      onvoiceschanged: null,
    };

    // Execute IIFE in current jsdom window
    const runner = new Function(widgetSource);
    runner();

    const host = document.getElementById('globalchatbot-widget-host');
    if (!host || !host.shadowRoot) {
      throw new Error('Widget shadow root was not mounted');
    }
    return host.shadowRoot;
  }

  beforeEach(() => {
    document.body.innerHTML = '';
    sessionStorage.clear();
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ answer: 'Voice query answered.' }),
    }) as unknown as typeof fetch;
  });

  afterEach(() => {
    document.body.innerHTML = '';
    sessionStorage.clear();
    win.SpeechRecognition = originalSpeechRecognition;
    win.webkitSpeechRecognition = originalWebkitSpeechRecognition;
    win.speechSynthesis = originalSpeechSynthesis;
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('captures speech into the widget input, updates doll status, and aborts cleanly on send', async () => {
    const shadow = loadWidget(true);

    const toggleBtn = shadow.getElementById('gcb-toggle-btn') as HTMLButtonElement;
    toggleBtn.click();

    const micBtn = shadow.getElementById('gcb-mic-btn') as HTMLButtonElement;
    const inputEl = shadow.getElementById('gcb-input') as HTMLTextAreaElement;
    const sendBtn = shadow.getElementById('gcb-send-btn') as HTMLButtonElement;
    const dollSpeech = shadow.getElementById('gcb-doll-speech') as HTMLElement;
    const voiceStatus = shadow.getElementById('gcb-voice-status') as HTMLElement;

    expect(micBtn).toBeTruthy();
    expect(micBtn.getAttribute('aria-pressed')).toBe('false');

    micBtn.click();

    expect(win.speechSynthesis?.cancel).toHaveBeenCalled();
    expect(recInstances).toHaveLength(1);
    const rec = recInstances[0];
    expect(rec.start).toHaveBeenCalledTimes(1);
    expect(micBtn.getAttribute('aria-pressed')).toBe('true');
    expect(micBtn.classList.contains('listening')).toBe(true);
    expect(dollSpeech.classList.contains('show')).toBe(true);
    expect(dollSpeech.textContent).toContain('Listening...');
    expect(voiceStatus.classList.contains('listening')).toBe(true);

    // Emit interim and final speech results
    rec.onresult?.({
      resultIndex: 0,
      results: {
        length: 1,
        0: { isFinal: false, 0: { transcript: 'What are the refund' } },
      },
    });
    expect(inputEl.value).toBe('What are the refund');

    rec.onresult?.({
      resultIndex: 0,
      results: {
        length: 1,
        0: { isFinal: true, 0: { transcript: 'What are the refund policies for annual plans?' } },
      },
    });
    expect(inputEl.value).toBe('What are the refund policies for annual plans?');

    // Click send while still listening
    sendBtn.click();
    expect(rec.abort).toHaveBeenCalledTimes(1);
    expect(inputEl.value).toBe('');
    expect(micBtn.classList.contains('listening')).toBe(false);

    // Late speech callback must not overwrite cleared input
    rec.onresult?.({
      resultIndex: 0,
      results: {
        length: 1,
        0: { isFinal: true, 0: { transcript: 'late chunk' } },
      },
    });
    expect(inputEl.value).toBe('');

    await vi.waitFor(() => {
      expect(globalThis.fetch).toHaveBeenCalledTimes(1);
    });
    const fetchCall = vi.mocked(globalThis.fetch).mock.calls[0];
    expect(JSON.parse(String(fetchCall[1]?.body))).toEqual({
      query: 'What are the refund policies for annual plans?',
    });
  });

  it('shows transient error status on unsupported browser without polluting sessionStorage', () => {
    const shadow = loadWidget(false);
    const micBtn = shadow.getElementById('gcb-mic-btn') as HTMLButtonElement;
    const voiceStatus = shadow.getElementById('gcb-voice-status') as HTMLElement;

    expect(micBtn.classList.contains('unsupported')).toBe(true);
    micBtn.click();

    expect(voiceStatus.classList.contains('show')).toBe(true);
    expect(voiceStatus.classList.contains('error')).toBe(true);
    expect(voiceStatus.textContent).toContain('Voice input is not supported in this browser');
    expect(sessionStorage.getItem('gcb_chat_messages')).toBeNull();
  });

  it('sends prior conversation history on follow-up questions', async () => {
    vi.mocked(globalThis.fetch)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ answer: 'Janumet XR® – Overview - Price: $249.99' }),
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          answer: 'Visit https://telyrx.com/medications/janumet-xr to order.',
        }),
      } as Response);

    const shadow = loadWidget(true);
    const toggleBtn = shadow.getElementById('gcb-toggle-btn') as HTMLButtonElement;
    toggleBtn.click();

    const inputEl = shadow.getElementById('gcb-input') as HTMLTextAreaElement;
    const sendBtn = shadow.getElementById('gcb-send-btn') as HTMLButtonElement;

    // Turn 1
    inputEl.value = 'provide me details about Jain you met XR';
    sendBtn.click();

    await vi.waitFor(() => {
      expect(globalThis.fetch).toHaveBeenCalledTimes(1);
      expect(shadow.textContent).toContain('Janumet XR® – Overview');
    });

    // Turn 2 follow-up
    inputEl.value = 'how can I buy this';
    sendBtn.click();

    await vi.waitFor(() => {
      expect(globalThis.fetch).toHaveBeenCalledTimes(2);
    });

    const secondCall = vi.mocked(globalThis.fetch).mock.calls[1];
    expect(JSON.parse(String(secondCall[1]?.body))).toEqual({
      query: 'how can I buy this',
      history: [
        { role: 'user', content: 'provide me details about Jain you met XR' },
        { role: 'assistant', content: 'Janumet XR® – Overview - Price: $249.99' },
      ],
    });
  });
});
