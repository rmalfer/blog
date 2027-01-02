import type { Metadata } from 'next';
import './globals.css';
import { Header } from '@/components/Header';
import { Footer } from '@/components/Footer';
import { CookieConsentBanner } from '@/components/CookieConsentBanner';
import Script from 'next/script';
import { SITE_URL } from '@/lib/utils';

const siteUrl = SITE_URL;
const adsenseId = process.env.NEXT_PUBLIC_ADSENSE_CLIENT_ID || 'ca-pub-9812172654623216';
const gaId = process.env.NEXT_PUBLIC_GA_ID || 'G-KX51DSGRWD';
const gtmId = process.env.NEXT_PUBLIC_GTM_ID || 'GTM-56FTJNTJ';

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  alternates: {
    canonical: siteUrl,
    types: {
      'application/rss+xml': [
        { url: `${siteUrl}/feed.xml`, title: 'Um Futuro Próximo — Feed RSS de Notícias' },
        { url: `${siteUrl}/podcast/feed.xml`, title: 'Um Futuro Próximo — Podcast Oficial' },
      ],
    },
  },
  title: {
    default: 'Um Futuro Próximo | Notícias de Inteligência Artificial e Robôs Humanoides',
    template: '%s | Um Futuro Próximo',
  },
  description:
    'Portal de referência em Inteligência Artificial, Robôs Humanoides, Saúde & Biotec, Exploração Espacial e Tecnologias Emergentes. Editado por Riccardo Malfer.',
  keywords: [
    'Inteligência Artificial',
    'Robôs Humanoides',
    'IA Generativa',
    'Riccardo Malfer',
    'Modelos Gemma',
    'Ollama',
    'Tecnologia',
    'Futuro',
    'Biotecnologia',
    'Exploração Espacial',
    'Foguetes',
    'Robótica Avançada',
  ],
  authors: [{ name: 'Riccardo Malfer', url: siteUrl }],
  creator: 'Riccardo Malfer',
  publisher: 'Um Futuro Próximo',
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      'max-video-preview': -1,
      'max-image-preview': 'large',
      'max-snippet': -1,
    },
  },
  openGraph: {
    type: 'website',
    locale: 'pt_BR',
    url: siteUrl,
    siteName: 'Um Futuro Próximo',
    title: 'Um Futuro Próximo | O Futuro da Inteligência Artificial e Robótica',
    description:
      'Acompanhe os principais avanços em IA, robôs humanoides, pesquisas científicas e novas tecnologias que estão moldando o futuro.',
    images: [
      {
        url: `${siteUrl}/images/brand/og-thumbnail.png`,
        width: 1200,
        height: 630,
        alt: 'Um Futuro Próximo — Inteligência Artificial, Robôs Humanoides, Saúde & Biotec e Exploração Espacial',
      },
    ],
  },
  twitter: {
    card: 'summary_large_image',
    title: 'Um Futuro Próximo | Riccardo Malfer',
    description:
      'Portal de notícias e análises sobre Inteligência Artificial, Robôs Humanoides, Saúde & Biotec e Exploração Espacial.',
    images: [`${siteUrl}/images/brand/og-thumbnail.png`],
  },
  other: {
    'geo.region': 'BR-SP',
    'geo.placename': 'São Paulo, Brasil',
    'geo.position': '-23.5505;-46.6333',
    'ICBM': '-23.5505, -46.6333',
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const jsonLdOrg = {
    '@context': 'https://schema.org',
    '@type': 'NewsMediaOrganization',
    name: 'Um Futuro Próximo',
    url: siteUrl,
    logo: `${siteUrl}/images/brand/logo-512.png`,
    sameAs: [
      'https://www.instagram.com/umfuturoproximonews/',
      'https://www.tiktok.com/@umfuturoproximonews',
      'https://twitter.com/rmalfer',
      'https://www.linkedin.com/in/malfer/',
    ],
    founder: {
      '@type': 'Person',
      name: 'Riccardo Malfer',
      jobTitle: 'Editor-Chefe & Especialista em IA',
      url: `${siteUrl}/sobre`,
      image: `${siteUrl}/images/author/riccardo-malfer.webp`,
      sameAs: ['https://www.linkedin.com/in/malfer/', 'https://twitter.com/rmalfer'],
    },
    contactPoint: {
      '@type': 'ContactPoint',
      contactType: 'editorial',
      email: 'rmalfer@gmail.com',
      url: `${siteUrl}/contato`,
    },
    publishingPrinciples: `${siteUrl}/sobre`,
  };

  return (
    <html lang="pt-BR">
      <head>
        {/* Schema.org Organization */}
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLdOrg) }}
        />

        {/* Google Consent Mode v2 (LGPD / EEA Compliance) */}
        <script
          dangerouslySetInnerHTML={{
            __html: `
              window.dataLayer = window.dataLayer || [];
              function gtag(){dataLayer.push(arguments);}
              gtag('consent', 'default', {
                ad_storage: 'denied',
                ad_user_data: 'denied',
                ad_personalization: 'denied',
                analytics_storage: 'denied',
                wait_for_update: 500,
                region: ['AT','BE','BG','HR','CY','CZ','DK','EE','FI','FR','DE','GR','HU','IS','IE','IT','LV','LI','LT','LU','MT','NL','NO','PL','PT','RO','SK','SI','ES','SE','GB','CH']
              });
              gtag('consent', 'default', {
                ad_storage: 'granted',
                ad_user_data: 'granted',
                ad_personalization: 'granted',
                analytics_storage: 'granted'
              });
              try {
                var savedConsent = localStorage.getItem('ufp_cookie_consent_v1');
                if (savedConsent === 'accepted' || savedConsent === 'essential') {
                  var state = savedConsent === 'accepted' ? 'granted' : 'denied';
                  gtag('consent', 'update', {
                    ad_storage: state,
                    ad_user_data: state,
                    ad_personalization: state,
                    analytics_storage: state
                  });
                }
              } catch (e) {}
            `,
          }}
        />

        {/* Google AdSense Script & Verification */}
        {adsenseId && !adsenseId.includes('0000000000') && (
          <>
            <meta name="google-adsense-account" content={adsenseId} />
            <script
              async
              src={`https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${adsenseId}`}
              crossOrigin="anonymous"
            />
          </>
        )}
        {/* Google Tag Manager Script */}
        {gtmId && !gtmId.includes('00000000') && (
          <Script id="google-tag-manager" strategy="afterInteractive">
            {`
              (function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':
              new Date().getTime(),event:'gtm.js'});var f=d.getElementsByTagName(s)[0],
              j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src=
              'https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);
              })(window,document,'script','dataLayer','${gtmId}');
            `}
          </Script>
        )}
      </head>
      <body className="min-h-screen flex flex-col bg-white">
        {/* Google Tag Manager (noscript) */}
        {gtmId && !gtmId.includes('00000000') && (
          <noscript>
            <iframe
              src={`https://www.googletagmanager.com/ns.html?id=${gtmId}`}
              height="0"
              width="0"
              style={{ display: 'none', visibility: 'hidden' }}
            />
          </noscript>
        )}
        {/* Google Analytics 4 (gerenciado via GTM; fallback caso GTM não esteja ativo) */}
        {!gtmId && gaId && !gaId.includes('0000000000') && (
          <>
            <Script
              src={`https://www.googletagmanager.com/gtag/js?id=${gaId}`}
              strategy="afterInteractive"
            />
            <Script id="google-analytics" strategy="afterInteractive">
              {`
                window.dataLayer = window.dataLayer || [];
                function gtag(){dataLayer.push(arguments);}
                gtag('js', new Date());
                gtag('config', '${gaId}');
              `}
            </Script>
          </>
        )}

        <Header />
        <main className="flex-1 max-w-7xl mx-auto w-full px-4 sm:px-8 py-8">
          {children}
        </main>
        <Footer />
        <CookieConsentBanner />
      </body>
    </html>
  );
}
