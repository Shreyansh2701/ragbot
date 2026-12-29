import { describe, it, expect, beforeEach, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

interface DeferredFetch {
  body: { query: string; history?: Array<{ role: string; content: string }> };
  resolve: (answer: string) => void;
}

describe('widget.js FIFO query queue', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it('queues questions asked during retrieval/LLM processing, escapes HTML, allows removal, and drains FIFO', async () => {
    const calls: DeferredFetch[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn((_url: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body || '{}'));
        return new Promise((resolve) => {
          calls.push({
            body,
            resolve: (answer: string) =>
              resolve({
                ok: true,
                json: async () => ({ answer }),
              }),
          });
        });
      })
    );

    const widgetCode = fs.readFileSync(
      path.resolve(__dirname, '../../static/widget.js'),
      'utf-8'
    );
    new Function(widgetCode)();

    const host = document.getElementById('globalchatbot-widget-host')!;
    const shadow = host.shadowRoot!;
    const input = shadow.getElementById('gcb-input') as HTMLTextAreaElement;
    const sendBtn = shadow.getElementById('gcb-send-btn') as HTMLButtonElement;
    const queueContainer = shadow.getElementById('gcb-queue-container')!;

    const ask = (text: string) => {
      input.value = text;
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    };

    // First question fires immediately
    ask('First question');
    expect(calls).toHaveLength(1);
    expect(calls[0].body.query).toBe('First question');
    expect(sendBtn.disabled).toBe(false);

    // Follow-up questions while first is pending get queued instead of firing in parallel
    ask('Second question');
    ask('<img src=x onerror="window.__q_xss=1">');
    ask('Third question');

    expect(calls).toHaveLength(1);
    expect(queueContainer.classList.contains('show')).toBe(true);
    expect(queueContainer.querySelectorAll('.gcb-queue-item')).toHaveLength(3);
    expect(queueContainer.querySelectorAll('img')).toHaveLength(0);
    expect(queueContainer.textContent).toContain('Queued (3)');

    // Remove the XSS test item before it executes
    const removeButtons = Array.from(queueContainer.querySelectorAll('.gcb-queue-remove')) as HTMLButtonElement[];
    removeButtons[1].click();
    expect(queueContainer.querySelectorAll('.gcb-queue-item')).toHaveLength(2);

    // Resolve Q1 -> Q2 starts with updated history containing Q1 + A1
    calls[0].resolve('First answer');
    await vi.waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1].body.query).toBe('Second question');
    expect(calls[1].body.history).toEqual([
      { role: 'user', content: 'First question' },
      { role: 'assistant', content: 'First answer' },
    ]);
    expect(queueContainer.querySelectorAll('.gcb-queue-item')).toHaveLength(1);

    // Resolve Q2 -> Q3 starts with history containing Q1, A1, Q2, A2
    calls[1].resolve('Second answer');
    await vi.waitFor(() => expect(calls).toHaveLength(3));
    expect(calls[2].body.query).toBe('Third question');
    expect(calls[2].body.history).toEqual([
      { role: 'user', content: 'First question' },
      { role: 'assistant', content: 'First answer' },
      { role: 'user', content: 'Second question' },
      { role: 'assistant', content: 'Second answer' },
    ]);

    // Resolve Q3 -> third answer renders, queue stays hidden, and placeholder resets
    calls[2].resolve('Third answer');
    await vi.waitFor(() => {
      expect(shadow.getElementById('gcb-messages')!.textContent).toContain('Third answer');
    });
    expect(queueContainer.classList.contains('show')).toBe(false);
    await vi.waitFor(() => {
      expect(input.placeholder).toBe('Ask a question...');
    });
  });
});
