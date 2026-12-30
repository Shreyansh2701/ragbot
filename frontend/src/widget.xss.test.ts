import { describe, expect, it, beforeEach } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

describe('widget.js XSS hardening', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
    sessionStorage.clear();
  });

  it('does not execute or render raw HTML from bot messages or tampered sessionStorage', () => {
    // Tamper sessionStorage with an HTML/XSS payload before widget loads
    sessionStorage.setItem(
      'gcb_chat_messages',
      JSON.stringify([
        {
          role: 'bot',
          text: '<img src=x onerror="window.__xss=1"> **bold** [bad](javascript:alert(1)) [ok](https://example.com)',
        },
        {
          role: 'user',
          text: '<script>window.__xss=2</script>',
        },
      ])
    );

    const widgetCode = fs.readFileSync(
      path.resolve(__dirname, '../../static/widget.js'),
      'utf-8'
    );
    const fn = new Function(widgetCode);
    fn();

    const host = document.getElementById('globalchatbot-widget-host');
    expect(host).not.toBeNull();
    const shadow = host!.shadowRoot!;
    expect(shadow).not.toBeNull();

    // No img/script elements injected from messages
    expect(shadow.querySelectorAll('#gcb-messages img').length).toBe(0);
    expect(shadow.querySelectorAll('#gcb-messages script').length).toBe(0);

    // Safe markdown rendered properly; javascript: link NOT converted to <a>
    const links = Array.from(shadow.querySelectorAll('#gcb-messages a'));
    expect(links.length).toBe(1);
    expect(links[0].getAttribute('href')).toBe('https://example.com');

    const botBubble = shadow.querySelector('#gcb-messages .gcb-msg.bot');
    expect(botBubble?.textContent).toContain('<img src=x onerror="window.__xss=1">');
    expect(botBubble?.querySelector('strong')?.textContent).toBe('bold');
  });
});
