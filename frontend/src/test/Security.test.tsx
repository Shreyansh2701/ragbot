import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { AdminPage } from '../pages/AdminPage';
import { kbApi, widgetKeyApi } from '../api/client';

// Mock the API client
vi.mock('../api/client', () => ({
  kbApi: {
    list: vi.fn(),
    create: vi.fn(),
    delete: vi.fn(),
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

describe('Frontend Security & XSS Resistance Tests', () => {
  it('renders a KB named <img src=x onerror=alert(1)> as inert text without executing scripts or injecting tags', async () => {
    const maliciousName = '<img src=x onerror=alert(1)>';
    vi.mocked(kbApi.list).mockResolvedValue({
      data: [
        {
          id: 'test-uuid-1',
          display_name: maliciousName,
          vectors_count: 5,
          created_at: new Date().toISOString(),
        },
      ],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as any,
    });

    vi.mocked(widgetKeyApi.list).mockResolvedValue({
      data: [],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as any,
    });

    const { container } = render(<AdminPage />);

    // Wait for the KB elements to render
    await waitFor(() => {
      const elements = screen.getAllByText(maliciousName);
      expect(elements.length).toBeGreaterThan(0);
    });

    // Check that NO <img> element was injected into the DOM
    const imgElements = container.querySelectorAll('img');
    expect(imgElements.length).toBe(0);

    // Verify all matching elements render it as text, not an executable HTML node
    const matchingElements = screen.getAllByText(maliciousName);
    matchingElements.forEach((el) => {
      expect(el.textContent).toBe(maliciousName);
      expect(el.tagName.toLowerCase()).not.toBe('img');
    });
  });

  it('snippets panel strictly generates widget embeds with widget keys and NEVER leaks JWT access tokens', async () => {
    vi.mocked(kbApi.list).mockResolvedValue({
      data: [
        {
          id: 'kb-uuid-42',
          display_name: 'test_kb',
          vectors_count: 10,
          created_at: new Date().toISOString(),
        },
      ],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as any,
    });

    vi.mocked(widgetKeyApi.list).mockResolvedValue({
      data: [
        {
          id: 'wk-1',
          kb_id: 'kb-uuid-42',
          key_prefix: 'safe1234',
          label: 'Website Key',
          allowed_origins: null,
          created_at: new Date().toISOString(),
          revoked_at: null,
        },
      ],
      status: 200,
      statusText: 'OK',
      headers: {},
      config: {} as any,
    });

    const { container } = render(<AdminPage />);

    await waitFor(() => {
      expect(screen.getAllByText('test_kb').length).toBeGreaterThan(0);
    });

    // Check pre tag containing snippet code with widget key
    await waitFor(() => {
      const pre = container.querySelector('pre');
      expect(pre?.textContent || '').toContain('wk_safe1234');
    });

    const snippetText = container.querySelector('pre')?.textContent || '';

    // Crucial security check: Ensure Bearer access tokens are NEVER injected into snippets
    expect(snippetText).not.toContain('Bearer');
    expect(snippetText).not.toContain('access_token');
  });
});
