'use client';

import React, { useRef, useState } from 'react';
import Link from 'next/link';
import { Headphones, Pause, Play, Radio, Volume2 } from 'lucide-react';

interface ArticleAudioPlayerProps {
  audioUrl: string;
  durationSec?: number | null;
  voiceLabel?: string | null;
  articleTitle: string;
}

const SPEEDS = [1, 1.25, 1.5, 1.75];

function formatClock(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '00:00';
  const s = Math.round(seconds);
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

export function ArticleAudioPlayer({
  audioUrl,
  durationSec,
  voiceLabel,
  articleTitle,
}: ArticleAudioPlayerProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [totalDuration, setTotalDuration] = useState(durationSec || 0);
  const [speedIdx, setSpeedIdx] = useState(0);

  const togglePlay = async () => {
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause();
      setPlaying(false);
    } else {
      try {
        await el.play();
        setPlaying(true);
      } catch (err) {
        console.warn('Audio play interrupted:', err);
      }
    }
  };

  const cycleSpeed = () => {
    const nextIdx = (speedIdx + 1) % SPEEDS.length;
    setSpeedIdx(nextIdx);
    if (audioRef.current) {
      audioRef.current.playbackRate = SPEEDS[nextIdx];
    }
  };

  const handleSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
    const nextVal = Number(e.target.value);
    setCurrentTime(nextVal);
    if (audioRef.current) {
      audioRef.current.currentTime = nextVal;
    }
  };

  const progressPct =
    totalDuration > 0 ? Math.min(100, (currentTime / totalDuration) * 100) : 0;

  return (
    <div
      className="bg-gradient-to-r from-neutral-950 via-neutral-900 to-black text-white rounded-xl p-4 sm:p-5 border border-neutral-800 border-l-4 border-l-emerald-500 shadow-sm"
      aria-label={`Ouvir matéria: ${articleTitle}`}
    >
      <audio
        ref={audioRef}
        src={audioUrl}
        preload="metadata"
        onLoadedMetadata={(e) => {
          const dur = e.currentTarget.duration;
          if (Number.isFinite(dur) && dur > 0) setTotalDuration(dur);
        }}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
        onEnded={() => {
          setPlaying(false);
          setCurrentTime(0);
        }}
        onPause={() => setPlaying(false)}
        onPlay={() => setPlaying(true)}
      />

      <div className="flex flex-col sm:flex-row sm:items-center gap-4">
        {/* Play / Pause Button */}
        <div className="flex items-center gap-3.5 flex-1 min-w-0">
          <button
            type="button"
            onClick={togglePlay}
            aria-label={playing ? 'Pausar narração' : 'Ouvir esta matéria'}
            className="w-12 h-12 rounded-full bg-emerald-500 hover:bg-emerald-400 text-black flex items-center justify-center shrink-0 transition-all shadow-md"
          >
            {playing ? (
              <Pause className="w-5 h-5 fill-current" />
            ) : (
              <Play className="w-5 h-5 fill-current ml-0.5" />
            )}
          </button>

          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Headphones className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span className="text-xs font-black uppercase tracking-wider text-emerald-400">
                  Ouvir esta matéria
                </span>
                <span className="hidden sm:inline text-neutral-600">•</span>
                <span className="hidden sm:inline text-xs text-neutral-300 font-medium truncate">
                  Narração na voz de {voiceLabel || 'Riccardo Malfer'}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <span className="text-xs font-mono text-neutral-400">
                  {formatClock(currentTime)}
                  {totalDuration > 0 ? ` / ${formatClock(totalDuration)}` : ''}
                </span>
                <button
                  type="button"
                  onClick={cycleSpeed}
                  title="Alterar velocidade da narração"
                  className="text-[11px] font-black px-2 py-0.5 rounded bg-neutral-800 hover:bg-neutral-700 text-emerald-400 border border-neutral-700 transition-colors"
                >
                  {SPEEDS[speedIdx]}x
                </button>
              </div>
            </div>

            {/* Scrubber */}
            <div className="relative flex items-center">
              <input
                type="range"
                min={0}
                max={totalDuration > 0 ? totalDuration : 100}
                step={0.5}
                value={currentTime}
                onChange={handleSeek}
                aria-label="Progresso do áudio"
                className="w-full h-1.5 rounded-lg appearance-none cursor-pointer bg-neutral-800 accent-emerald-500"
                style={{
                  background: `linear-gradient(to right, #10b981 ${progressPct}%, #262626 ${progressPct}%)`,
                }}
              />
            </div>
          </div>
        </div>

        {/* Podcast & Apple Podcasts CTA Links */}
        <div className="flex items-center gap-2 shrink-0 self-start sm:self-center">
          <a
            href="https://podcasts.apple.com/br/podcast/um-futuro-pr%C3%B3ximo/id6852611857"
            target="_blank"
            rel="noopener noreferrer"
            title="Abrir no app Apple Podcasts (iPhone / iPad / Mac)"
            className="inline-flex items-center justify-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider bg-purple-600/20 hover:bg-purple-600/35 text-purple-200 hover:text-white px-2.5 py-2 rounded-lg border border-purple-500/40 transition-colors"
          >
            <Headphones className="w-3.5 h-3.5 text-purple-300" />
            <span>Apple</span>
          </a>
          <a
            href="https://open.spotify.com/show/32SuBRaTD1HIymTta3I7kI"
            target="_blank"
            rel="noopener noreferrer"
            title="Abrir no app Spotify"
            className="inline-flex items-center justify-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider bg-[#1DB954]/20 hover:bg-[#1DB954]/35 text-emerald-200 hover:text-white px-2.5 py-2 rounded-lg border border-[#1DB954]/45 transition-colors"
          >
            <Headphones className="w-3.5 h-3.5 text-[#1DB954]" />
            <span>Spotify</span>
          </a>
          <Link
            href="/podcast"
            className="inline-flex items-center justify-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider bg-neutral-900 hover:bg-neutral-800 text-neutral-200 hover:text-emerald-400 px-2.5 py-2 rounded-lg border border-neutral-800 transition-colors"
          >
            <Radio className="w-3.5 h-3.5 text-emerald-400" />
            <span>Podcast</span>
          </Link>
        </div>
      </div>
    </div>
  );
}
