import { useEffect, useRef, useState } from "react";
import {
  MicAnalyser,
  ToneEngine,
  clampAudioFreq,
  type MicStartResult,
} from "../../audio/audioEngine";

/**
 * Хук аудио: тон + микрофон с гарантированной очисткой
 * при размонтировании и переключении вкладки браузера.
 */
export function useWaveAudio(freqHz: number) {
  const toneRef = useRef<ToneEngine | null>(null);
  const micRef = useRef<MicAnalyser | null>(null);
  const [toneOn, setToneOn] = useState(false);
  const [micOn, setMicOn] = useState(false);
  const [micError, setMicError] = useState<string | null>(null);
  const freqRef = useRef(freqHz);
  freqRef.current = freqHz;

  useEffect(() => {
    toneRef.current?.setFrequency(clampAudioFreq(freqHz));
  }, [freqHz]);

  useEffect(() => {
    const stopAll = () => {
      toneRef.current?.stop();
      toneRef.current = null;
      micRef.current?.stop();
      micRef.current = null;
      setToneOn(false);
      setMicOn(false);
    };
    const onVisibility = () => {
      if (document.hidden) stopAll();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      stopAll();
    };
  }, []);

  const toggleTone = async (): Promise<void> => {
    if (toneRef.current) {
      toneRef.current.stop();
      toneRef.current = null;
      setToneOn(false);
      return;
    }
    const engine = new ToneEngine(clampAudioFreq(freqRef.current));
    await engine.start();
    toneRef.current = engine;
    setToneOn(true);
  };

  const toggleMic = async (): Promise<void> => {
    if (micRef.current) {
      micRef.current.stop();
      micRef.current = null;
      setMicOn(false);
      return;
    }
    setMicError(null);
    const mic = new MicAnalyser();
    const result: MicStartResult = await mic.start();
    if (result !== "ok") {
      setMicError(
        result === "denied"
          ? "Доступ к микрофону запрещён. Разрешите его в настройках браузера."
          : "Микрофон не поддерживается этим браузером.",
      );
      return;
    }
    micRef.current = mic;
    setMicOn(true);
  };

  return {
    toneOn,
    toggleTone,
    micOn,
    toggleMic,
    micError,
    mic: micRef,
  };
}