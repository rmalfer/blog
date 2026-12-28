'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { Cookie, ShieldCheck, X } from 'lucide-react';

export const COOKIE_CONSENT_STORAGE_KEY = 'ufp_cookie_consent_v1';
export const OPEN_COOKIE_SETTINGS_EVENT = 'ufp:open-cookie-settings';

type ConsentChoice = 'accepted' | 'essential';

function pushConsentUpdate(choice: ConsentChoice) {
  if (typeof window === 'undefined') return;
  const w = window as unknown as {
    dataLayer?: unknown[];
    gtag?: (...args: unknown[]) => void;
  };
  w.dataLayer = w.dataLayer || [];
  const gtag =
    w.gtag ||
    function (...args: unknown[]) {
      w.dataLayer!.push(args);
    };

  const state = choice === 'accepted' ? 'granted' : 'denied';
  gtag('consent', 'update', {
    ad_storage: state,
    ad_user_data: state,
    ad_personalization: state,
    analytics_storage: state,
  });
  w.dataLayer.push({
    event: 'ufp_cookie_consent_updated',
    cookie_consent_choice: choice,
  });
}

export function CookieConsentBanner() {
  const [visible, setVisible] = useState(false);
  const [currentChoice, setCurrentChoice] = useState<ConsentChoice | null>(null);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(COOKIE_CONSENT_STORAGE_KEY);
      if (saved === 'accepted' || saved === 'essential') {
        setCurrentChoice(saved);
        setVisible(false);
      } else {
        setVisible(true);
      }
    } catch {
      setVisible(true);
    }

    const handleOpenSettings = () => {
      try {
        const saved = window.localStorage.getItem(COOKIE_CONSENT_STORAGE_KEY);
        if (saved === 'accepted' || saved === 'essential') {
          setCurrentChoice(saved);
        }
      } catch {
        // Ignora indisponibilidade de storage
      }
      setVisible(true);
    };

    window.addEventListener(OPEN_COOKIE_SETTINGS_EVENT, handleOpenSettings);
    return () => {
      window.removeEventListener(OPEN_COOKIE_SETTINGS_EVENT, handleOpenSettings);
    };
  }, []);

  const handleSelect = (choice: ConsentChoice) => {
    try {
      window.localStorage.setItem(COOKIE_CONSENT_STORAGE_KEY, choice);
    } catch {
      // Ignora indisponibilidade de storage
    }
    setCurrentChoice(choice);
    pushConsentUpdate(choice);
    setVisible(false);
  };

  if (!visible) return null;

  return (
    <div
      role="dialog"
      aria-label="Preferências de Cookies e Privacidade"
      aria-live="polite"
      className="fixed bottom-4 left-4 right-4 sm:left-6 sm:right-6 z-50 max-w-4xl mx-auto"
    >
      <div className="bg-neutral-950 text-neutral-200 border border-neutral-800 border-l-4 border-l-emerald-500 rounded-2xl shadow-2xl p-5 sm:p-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-5">
          <div className="space-y-2 flex-1">
            <div className="flex items-center justify-between gap-3">
              <div className="inline-flex items-center gap-2 text-emerald-400 text-xs font-black uppercase tracking-wider">
                <Cookie className="w-4 h-4 shrink-0" />
                <span>Privacidade & Cookies (LGPD)</span>
              </div>
              {currentChoice && (
                <button
                  type="button"
                  onClick={() => setVisible(false)}
                  aria-label="Fechar aviso de cookies"
                  className="text-neutral-400 hover:text-white p-1 rounded transition-colors"
                >
                  <X className="w-4 h-4" />
                </button>
              )}
            </div>
            <p className="text-xs sm:text-sm text-neutral-300 leading-relaxed">
              Utilizamos cookies essenciais, métricas agregadas de audiência (Google Analytics) e
              cookies de publicidade (Google AdSense) para manter este portal gratuito. Você pode
              aceitar todos os cookies ou manter apenas os essenciais, conforme nossa{' '}
              <Link
                href="/privacidade"
                className="text-emerald-400 hover:text-emerald-300 underline font-semibold"
              >
                Política de Privacidade e Cookies
              </Link>
              .
            </p>
            {currentChoice && (
              <p className="text-[11px] text-neutral-400 inline-flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" />
                <span>
                  Preferência atual:{' '}
                  <strong className="text-neutral-200">
                    {currentChoice === 'accepted' ? 'Todos os cookies' : 'Apenas essenciais'}
                  </strong>
                </span>
              </p>
            )}
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={() => handleSelect('essential')}
              className="px-4 py-2.5 rounded-lg bg-neutral-800 hover:bg-neutral-700 text-neutral-100 text-xs font-bold uppercase tracking-wider transition-colors cursor-pointer whitespace-nowrap"
            >
              Apenas essenciais
            </button>
            <button
              type="button"
              onClick={() => handleSelect('accepted')}
              className="px-5 py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-black text-xs font-black uppercase tracking-wider transition-colors cursor-pointer whitespace-nowrap"
            >
              Aceitar todos
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
