import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import fs from 'node:fs';

// noindex / redirect / draft の記事はサイトマップから除外する（mixed signal 回避）。
// frontmatter をビルド時に走査して除外 slug 集合を作る（記事 .md は編集しない）。
const ARTICLES_DIR = new URL('./src/content/articles/', import.meta.url);
const EXCLUDED_SLUGS = new Set();

for (const file of fs.readdirSync(ARTICLES_DIR)) {
  if (!file.endsWith('.md')) continue;
  const raw = fs.readFileSync(new URL(file, ARTICLES_DIR), 'utf8');
  const fmMatch = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!fmMatch) continue;
  const fm = fmMatch[1];
  const isNoindex = /^noindex:\s*true\s*$/m.test(fm);
  const isRedirect = /^articleType:\s*["']?redirect["']?\s*$/m.test(fm);
  const isDraft = /^draft:\s*true\s*$/m.test(fm);
  if (isNoindex || isRedirect || isDraft) {
    EXCLUDED_SLUGS.add(file.slice(0, -3));
  }
}

export default defineConfig({
  site: 'https://toknet.info',
  base: '/',
  output: 'static',
  build: {
    format: 'directory',
  },
  integrations: [
    sitemap({
      filter: (page) => {
        let pathname;
        try {
          pathname = decodeURIComponent(new URL(page).pathname);
        } catch {
          return true;
        }
        const match = pathname.match(/^\/articles\/(.+?)\/?$/);
        if (!match) return true;
        return !EXCLUDED_SLUGS.has(match[1]);
      },
    }),
  ],
  vite: {
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            'vendor': ['astro'],
          },
        },
      },
    },
  },
});
