/**
 * Robust cross-browser, cross-origin clipboard utility.
 *
 * In modern browsers, `navigator.clipboard` is only exposed in Secure Contexts
 * (HTTPS and localhost/127.0.0.1). When accessing the application via IP addresses
 * (such as http://0.0.0.0:8001, http://192.168.x.x, or plain HTTP domains),
 * `navigator.clipboard` is undefined.
 *
 * This utility safely attempts `navigator.clipboard.writeText` first, and seamlessly
 * falls back to `document.execCommand('copy')` with a temporary off-screen textarea,
 * ensuring copy buttons work in all environments.
 */
export async function copyToClipboard(text: string): Promise<boolean> {
  if (!text) return false;

  // 1. Try modern Async Clipboard API if available in a secure context
  if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (err) {
      console.warn('[copyToClipboard] navigator.clipboard.writeText failed, falling back to execCommand:', err);
    }
  }

  // 2. Fallback: document.execCommand('copy')
  if (typeof document !== 'undefined') {
    try {
      const textArea = document.createElement('textarea');
      textArea.value = text;

      // Prevent scrolling and position far off-screen
      textArea.style.position = 'fixed';
      textArea.style.top = '0';
      textArea.style.left = '-9999px';
      textArea.style.width = '2em';
      textArea.style.height = '2em';
      textArea.style.padding = '0';
      textArea.style.border = 'none';
      textArea.style.outline = 'none';
      textArea.style.boxShadow = 'none';
      textArea.style.background = 'transparent';
      textArea.setAttribute('readonly', '');

      document.body.appendChild(textArea);

      // Select content
      textArea.focus();
      textArea.select();
      // For mobile Safari compatibility
      textArea.setSelectionRange(0, text.length);

      const successful = document.execCommand('copy');
      document.body.removeChild(textArea);
      return successful;
    } catch (err) {
      console.error('[copyToClipboard] document.execCommand fallback failed:', err);
    }
  }

  return false;
}

