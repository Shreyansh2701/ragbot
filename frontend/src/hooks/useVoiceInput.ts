import { useCallback, useEffect, useRef, useState } from 'react';

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  0?: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex?: number;
  results: {
    length: number;
    [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionErrorEventLike {
  error?: string;
}

export interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionInstance;

function getSpeechRecognitionCtor(): SpeechRecognitionConstructor | null {
  if (typeof window === 'undefined') return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

function joinTranscript(base: string, addition: string): string {
  if (!addition) return base;
  if (!base) return addition.replace(/^\s+/, '');
  if (/\s$/.test(base) || /^\s/.test(addition)) return base + addition;
  return `${base} ${addition}`;
}

function mapSpeechError(code: string): string {
  switch (code) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Microphone permission denied. Allow mic access in your browser.';
    case 'audio-capture':
      return 'No microphone found. Check your audio input device.';
    case 'no-speech':
      return 'No speech detected. Please try again.';
    case 'network':
      return 'Speech recognition network error. Please try again.';
    default:
      return 'Voice input failed. Please try again.';
  }
}

export interface UseVoiceInputOptions {
  value: string;
  onChange: (nextValue: string) => void;
  lang?: string;
}

export interface UseVoiceInputResult {
  isSupported: boolean;
  isListening: boolean;
  error: string | null;
  clearError: () => void;
  startListening: () => void;
  stopListening: (options?: { abort?: boolean }) => void;
  toggleListening: () => void;
}

/**
 * Shared React hook for browser Web Speech API dictation into a controlled text input.
 * Supports continuous interim + final transcription while preserving any pre-existing text.
 */
export function useVoiceInput({
  value,
  onChange,
  lang,
}: UseVoiceInputOptions): UseVoiceInputResult {
  const isSupported = getSpeechRecognitionCtor() !== null;
  const [isListening, setIsListening] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const valueRef = useRef(value);
  valueRef.current = value;

  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const sessionIdRef = useRef(0);
  const baseTextRef = useRef('');
  const finalTextRef = useRef('');
  const errorTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearError = useCallback(() => {
    if (errorTimerRef.current) {
      clearTimeout(errorTimerRef.current);
      errorTimerRef.current = null;
    }
    setError(null);
  }, []);

  const showError = useCallback((message: string) => {
    if (errorTimerRef.current) {
      clearTimeout(errorTimerRef.current);
    }
    setError(message);
    errorTimerRef.current = setTimeout(() => {
      errorTimerRef.current = null;
      setError(null);
    }, 4500);
  }, []);

  const stopListening = useCallback((options?: { abort?: boolean }) => {
    const abort = Boolean(options?.abort);
    sessionIdRef.current += 1;
    setIsListening(false);

    const activeRec = recognitionRef.current;
    recognitionRef.current = null;
    if (activeRec) {
      try {
        if (abort) {
          activeRec.abort();
        } else {
          activeRec.stop();
        }
      } catch {
        // Ignore errors if recognition already stopped
      }
    }
  }, []);

  const startListening = useCallback(() => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      showError('Voice input is not supported in this browser. Try Chrome, Edge, or Safari.');
      return;
    }

    clearError();
    const sessionId = ++sessionIdRef.current;
    baseTextRef.current = valueRef.current;
    finalTextRef.current = '';

    const rec = new Ctor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = lang || (typeof navigator !== 'undefined' && navigator.language) || 'en-US';

    rec.onresult = (event: SpeechRecognitionEventLike) => {
      if (sessionId !== sessionIdRef.current) return;

      let interimText = '';
      const startIndex = typeof event.resultIndex === 'number' ? event.resultIndex : 0;
      for (let i = startIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const transcript = result && result[0] ? result[0].transcript : '';
        if (!transcript) continue;
        if (result.isFinal) {
          finalTextRef.current = joinTranscript(finalTextRef.current, transcript);
        } else {
          interimText = joinTranscript(interimText, transcript);
        }
      }

      const spoken = joinTranscript(finalTextRef.current, interimText);
      onChangeRef.current(joinTranscript(baseTextRef.current, spoken));
    };

    rec.onerror = (event: SpeechRecognitionErrorEventLike) => {
      if (sessionId !== sessionIdRef.current) return;
      const errCode = event?.error || '';
      sessionIdRef.current += 1;
      recognitionRef.current = null;
      setIsListening(false);
      if (errCode !== 'aborted') {
        showError(mapSpeechError(errCode));
      }
    };

    rec.onend = () => {
      if (sessionId !== sessionIdRef.current) return;
      sessionIdRef.current += 1;
      recognitionRef.current = null;
      setIsListening(false);
    };

    recognitionRef.current = rec;
    setIsListening(true);

    try {
      rec.start();
    } catch {
      stopListening({ abort: true });
      showError('Could not start microphone. Please try again.');
    }
  }, [clearError, lang, showError, stopListening]);

  const toggleListening = useCallback(() => {
    if (isListening) {
      stopListening();
    } else {
      startListening();
    }
  }, [isListening, startListening, stopListening]);

  useEffect(() => {
    return () => {
      if (errorTimerRef.current) {
        clearTimeout(errorTimerRef.current);
      }
      sessionIdRef.current += 1;
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore cleanup errors
        }
        recognitionRef.current = null;
      }
    };
  }, []);

  return {
    isSupported,
    isListening,
    error,
    clearError,
    startListening,
    stopListening,
    toggleListening,
  };
}
