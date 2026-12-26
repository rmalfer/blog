'use client';

import React, { Suspense, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { CheckCircle, Copy, KeyRound } from 'lucide-react';

function CallbackContent() {
  const searchParams = useSearchParams();
  const code = searchParams.get('code') || '';
  const state = searchParams.get('state') || '';
  const error = searchParams.get('error') || searchParams.get('error_description') || '';
  const [copied, setCopied] = useState(false);

  const copyCode = () => {
    if (!code) return;
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  return (
    <div className="max-w-xl mx-auto py-12 px-4">
      <div className="bg-neutral-950 text-white rounded-2xl p-8 border-2 border-emerald-500 space-y-5">
        <div className="inline-flex items-center gap-2 bg-emerald-500 text-black text-xs font-black uppercase tracking-wider px-3 py-1 rounded">
          <KeyRound className="w-3.5 h-3.5" />
          <span>OAuth Callback — Um Futuro Próximo</span>
        </div>

        {error ? (
          <>
            <h1 className="text-2xl font-black text-red-400">Autorização não concluída</h1>
            <p className="text-sm text-neutral-300 break-all">{error}</p>
          </>
        ) : code ? (
          <>
            <h1 className="text-2xl font-black text-white">Código de Autorização Recebido</h1>
            <p className="text-sm text-neutral-300">
              Copie o código abaixo e cole no terminal do script <code className="text-emerald-400">main_social.py</code>:
            </p>
            <div className="bg-neutral-900 border border-neutral-800 rounded-xl p-4 font-mono text-xs text-emerald-300 break-all">
              {code}
            </div>
            {state && (
              <p className="text-xs text-neutral-500 font-mono">State: {state}</p>
            )}
            <button
              onClick={copyCode}
              className="inline-flex items-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-black font-extrabold text-xs uppercase tracking-wider px-5 py-3 rounded-lg transition-colors"
            >
              {copied ? <CheckCircle className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
              <span>{copied ? 'Código Copiado!' : 'Copiar Código OAuth'}</span>
            </button>
          </>
        ) : (
          <>
            <h1 className="text-2xl font-black text-white">Endpoint OAuth Ativo</h1>
            <p className="text-sm text-neutral-400">
              Esta URL está configurada para receber redirecionamentos OAuth 2.0 das integrações oficiais Meta, TikTok e X.com do portal <strong>Um Futuro Próximo</strong>.
            </p>
          </>
        )}
      </div>
    </div>
  );
}

export default function SocialOAuthCallbackPage() {
  return (
    <Suspense fallback={<div className="py-16 text-center text-neutral-500">Processando callback OAuth...</div>}>
      <CallbackContent />
    </Suspense>
  );
}
