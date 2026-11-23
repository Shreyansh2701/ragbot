import { describe, it, expect, vi, afterEach } from 'vitest';
import { copyToClipboard } from '../utils/clipboard';

describe('copyToClipboard Utility', () => {
  const originalClipboard = navigator.clipboard;

  afterEach(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: originalClipboard,
      writable: true,
      configurable: true,
    });
    vi.restoreAllMocks();
  });

  it('returns false when text is empty', async () => {
    const res = await copyToClipboard('');
    expect(res).toBe(false);
  });

  it('uses navigator.clipboard.writeText when available (secure context / localhost)', async () => {
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: writeTextMock },
      writable: true,
      configurable: true,
    });

    const res = await copyToClipboard('test snippet');
    expect(res).toBe(true);
    expect(writeTextMock).toHaveBeenCalledWith('test snippet');
  });

  it('falls back to document.execCommand when navigator.clipboard is undefined (HTTP IP / insecure context)', async () => {
    // In insecure HTTP (e.g. http://0.0.0.0:8001), navigator.clipboard is undefined
    Object.defineProperty(navigator, 'clipboard', {
      value: undefined,
      writable: true,
      configurable: true,
    });

    const execCommandMock = vi.fn().mockReturnValue(true);
    document.execCommand = execCommandMock;

    const res = await copyToClipboard('<script src="http://0.0.0.0:8001/widget.js"></script>');
    expect(res).toBe(true);
    expect(execCommandMock).toHaveBeenCalledWith('copy');
  });

  it('falls back to document.execCommand when navigator.clipboard.writeText throws or rejects', async () => {
    const writeTextMock = vi.fn().mockRejectedValue(new Error('Permission denied'));
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: writeTextMock },
      writable: true,
      configurable: true,
    });

    const execCommandMock = vi.fn().mockReturnValue(true);
    document.execCommand = execCommandMock;

    const res = await copyToClipboard('fallback test');
    expect(res).toBe(true);
    expect(writeTextMock).toHaveBeenCalledWith('fallback test');
    expect(execCommandMock).toHaveBeenCalledWith('copy');
  });
});
