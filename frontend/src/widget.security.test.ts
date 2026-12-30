import { describe, expect, it, beforeEach } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

describe('widget.js security audit fixes', () => {
  const widgetCode = fs.readFileSync(
    path.resolve(__dirname, '../../static/widget.js'),
    'utf-8'
  );

  beforeEach(() => {
    document.body.innerHTML = '';
    sessionStorage.clear();
  });

  it('rejects credentialed URLs and adds nofollow ugc to rendered links', () => {
    sessionStorage.setItem(
      'gcb_chat_messages',
      JSON.stringify([
        {
          role: 'bot',
          text: '[creds](https://user:pass@evil.example/login) [safe](https://example.com)',
        },
      ])
    );

    new Function(widgetCode)();
    const shadow = document.getElementById('globalchatbot-widget-host')!.shadowRoot!;
    const links = Array.from(shadow.querySelectorAll('#gcb-messages a'));

    expect(links.length).toBe(1);
    expect(links[0].getAttribute('href')).toBe('https://example.com');
    expect(links[0].getAttribute('rel')).toContain('nofollow');
    expect(links[0].getAttribute('rel')).toContain('ugc');
  });

  it('respects data-persist="false" and data-allow-links="false" on script tag', () => {
    sessionStorage.setItem(
      'gcb_chat_messages',
      JSON.stringify([{ role: 'bot', text: 'Should not restore [x](https://example.com)' }])
    );

    const scriptEl = document.createElement('script');
    scriptEl.setAttribute('data-persist', 'false');
    scriptEl.setAttribute('data-allow-links', 'false');
    Object.defineProperty(document, 'currentScript', {
      configurable: true,
      get: () => scriptEl,
    });

    try {
      new Function(widgetCode)();
    } finally {
      Object.defineProperty(document, 'currentScript', {
        configurable: true,
        get: () => null,
      });
    }

    const shadow = document.getElementById('globalchatbot-widget-host')!.shadowRoot!;
    expect(shadow.querySelector('#gcb-messages')?.textContent).not.toContain('Should not restore');
    expect(shadow.querySelectorAll('#gcb-messages a').length).toBe(0);
  });
});
