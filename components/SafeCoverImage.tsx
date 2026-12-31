'use client';

import React, { useEffect, useState } from 'react';

interface SafeCoverImageProps {
  src?: string | null;
  fallbackSrc: string;
  alt: string;
  className?: string;
  loading?: 'eager' | 'lazy';
}

/**
 * Renderiza imagem de capa com fallback automático para a capa editorial hospedada
 * caso uma URL externa falhe (404, bloqueio hotlink ou imagem corrompida).
 */
export function SafeCoverImage({
  src,
  fallbackSrc,
  alt,
  className = '',
  loading = 'lazy',
}: SafeCoverImageProps) {
  const initialSrc = (src || '').trim() || fallbackSrc;
  const [currentSrc, setCurrentSrc] = useState(initialSrc);

  useEffect(() => {
    setCurrentSrc((src || '').trim() || fallbackSrc);
  }, [src, fallbackSrc]);

  return (
    <img
      src={currentSrc}
      alt={alt}
      className={className}
      loading={loading}
      onError={() => {
        if (currentSrc !== fallbackSrc) {
          setCurrentSrc(fallbackSrc);
        }
      }}
    />
  );
}
