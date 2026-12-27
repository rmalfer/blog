import { MetadataRoute } from 'next';
import { SITE_URL } from '@/lib/utils';

const siteUrl = SITE_URL;

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: '*',
        allow: '/',
        disallow: ['/futuroadmin/', '/admin/', '/api/', '/jogos/', '/auth/'],
      },
      {
        userAgent: 'Mediapartners-Google',
        allow: '/',
        disallow: ['/jogos/'],
      },
      {
        userAgent: 'Googlebot',
        allow: '/',
        disallow: ['/futuroadmin/', '/admin/', '/api/', '/jogos/', '/auth/'],
      },
      {
        userAgent: 'Bingbot',
        allow: '/',
        disallow: ['/futuroadmin/', '/admin/', '/api/', '/jogos/', '/auth/'],
      },
    ],
    sitemap: [`${siteUrl}/sitemap.xml`, `${siteUrl}/news-sitemap.xml`],
  };
}
