#!/usr/bin/env node
/**
 * Build-time OGP image generator.
 *
 * Emits one 1200x630 PNG per indexable article into public/og/<slug>.png so each
 * page can advertise its own og:image instead of the shared /og-default.png.
 *
 * Design constraints:
 * - Text is rasterized from a committed Japanese font (BIZ UDPGothic, SIL OFL),
 *   so the output does not depend on system fonts in the build image.
 * - Fails soft: any error is logged and the process exits 0. Pages whose image is
 *   missing fall back to /og-default.png at render time, so a broken painter can
 *   never take the site down.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '../..');
const ARTICLES_DIR = path.join(ROOT, 'src/content/articles');
const OUT_DIR = path.join(ROOT, 'public/og');
const FONT_BOLD = path.join(ROOT, 'assets/fonts/BIZUDPGothic-Bold.ttf');

const WIDTH = 1200;
const HEIGHT = 630;
const PAD_X = 80;
const PAD_Y = 60;
const CONTENT_W = WIDTH - PAD_X * 2;
// satori exposes no text measurement, so emWidth() is the only width model.
// Wrapping at 90% of the content box absorbs the estimation error and keeps every
// line inside the padding box (verified by measuring rendered pixels).
const WRAP_SAFETY = 0.9;
const lineStats = {};
const tooLong = [];

const CATEGORY_LABELS = {
  'laptop-pc': 'ノートPC',
  smartphone: 'スマートフォン',
  wearable: 'ウェアラブル',
  software: 'ソフトウェア',
  camera: 'カメラ',
  'audio-headphones': 'オーディオ',
  monitors: 'モニター',
  'diy-pc': 'DIY PC',
  'home-appliances': '生活家電',
  tablet: 'タブレット',
  others: 'ガジェット',
};

function parseFrontmatter(raw) {
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!match) return null;
  const fm = match[1];
  const pick = (key) => {
    const m = fm.match(new RegExp(`^${key}:\\s*(.+)$`, 'm'));
    if (!m) return null;
    let value = m[1].trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    return value;
  };
  return {
    title: pick('title') ?? '',
    category: pick('category') ?? 'others',
    draft: /^draft:\s*true\s*$/m.test(fm),
    noindex: /^noindex:\s*true\s*$/m.test(fm),
    isRedirect: /^articleType:\s*["']?redirect["']?\s*$/m.test(fm),
  };
}

/** Approximate advance width of a character, in em units. */
function emWidth(ch) {
  const code = ch.codePointAt(0);
  if (code <= 0x7f) {
    if (ch === ' ') return 0.3;
    if (ch >= 'A' && ch <= 'Z') return 0.70;
    if (ch >= '0' && ch <= '9') return 0.60;
    if (/[a-z]/.test(ch)) return 0.58;
    return 0.46;
  }
  if (code >= 0xff01 && code <= 0xff60) return 1.0; // full-width forms
  if (code >= 0xffe0 && code <= 0xffe6) return 1.0;
  return 1.0;
}

const NO_LINE_START = new Set('、。，．・：；？！ー」』）】〉》ゝゞぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮ…%'.split(''));

function wrapText(text, fontSize, maxWidthPx) {
  const lines = [];
  let current = '';
  let currentWidth = 0;
  const maxEm = maxWidthPx / fontSize;

  for (const ch of text) {
    const w = emWidth(ch) + 0.01; // letterSpacing: 0.01em per glyph
    if (ch === '\n') {
      lines.push(current);
      current = '';
      currentWidth = 0;
      continue;
    }
    if (currentWidth + w > maxEm && current.length > 0) {
      // Kinsoku: keep closing punctuation on the previous line.
      if (NO_LINE_START.has(ch)) {
        current += ch;
        lines.push(current);
        current = '';
        currentWidth = 0;
        continue;
      }
      lines.push(current);
      current = ch;
      currentWidth = w;
      continue;
    }
    current += ch;
    currentWidth += w;
  }
  if (current.length > 0) lines.push(current);
  return lines;
}

function fitTitle(title, maxLines = 3) {
  const usableWidth = CONTENT_W * WRAP_SAFETY;
  const sizes = [64, 58, 52, 46, 40, 36];
  for (const size of sizes) {
    const lines = wrapText(title, size, usableWidth);
    if (lines.length <= maxLines) return { lines, fontSize: size };
  }
  const size = sizes[sizes.length - 1];
  const lines = wrapText(title, size, usableWidth);
  const kept = lines.slice(0, maxLines);
  kept[kept.length - 1] = `${kept[kept.length - 1].replace(/[、。\s]+$/, '')}…`;
  tooLong.push(title);
  return { lines: kept, fontSize: size };
}

function textRow(text, style) {
  return { type: 'div', props: { style: { display: 'flex', ...style }, children: text } };
}

function buildElement({ title, categoryLabel }) {
  const { lines, fontSize } = fitTitle(title);
  lineStats[lines.length] = (lineStats[lines.length] ?? 0) + 1;
  const titleNodes = lines.map((line) => textRow(line, {
    fontSize: `${fontSize}px`,
    fontWeight: 700,
    color: '#f8fafc',
    lineHeight: '1.28',
    letterSpacing: '0.01em',
  }));

  return {
    type: 'div',
    props: {
      style: {
        width: `${WIDTH}px`,
        // satori treats the declared height as the content box, so padding must be
        // subtracted or the bottom row renders below the 630px canvas.
        height: `${HEIGHT - PAD_Y * 2}px`,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        padding: `${PAD_Y}px ${PAD_X}px`,
        backgroundColor: '#0b1220',
        backgroundImage: 'linear-gradient(135deg, #0b1220 0%, #152743 55%, #0b1220 100%)',
        fontFamily: 'BIZ UDPGothic',
        fontWeight: 400,
      },
      children: [
        {
          type: 'div',
          props: {
            style: {
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              width: `${CONTENT_W}px`,
            },
            children: [
              {
                type: 'div',
                props: {
                  style: { display: 'flex', alignItems: 'center', gap: '16px' },
                  children: [
                    {
                      type: 'div',
                      props: {
                        style: {
                          width: '34px',
                          height: '34px',
                          borderRadius: '9px',
                          backgroundImage: 'linear-gradient(135deg, #38bdf8, #6366f1)',
                          display: 'flex',
                        },
                        children: '',
                      },
                    },
                    textRow('AI共創レビュー研究所', { fontSize: '28px', fontWeight: 700, color: '#7dd3fc' }),
                  ],
                },
              },
              categoryLabel
                ? textRow(categoryLabel, {
                    fontSize: '26px',
                    color: '#bae6fd',
                    border: '1px solid rgba(125,211,252,0.45)',
                    borderRadius: '999px',
                    padding: '10px 26px',
                  })
                : textRow('', { fontSize: '1px' }),
            ],
          },
        },
        {
          type: 'div',
          props: {
            style: {
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'center',
              width: `${CONTENT_W}px`,
              gap: '24px',
            },
            children: [
              {
                type: 'div',
                props: {
                  style: {
                    width: '96px',
                    height: '8px',
                    borderRadius: '4px',
                    backgroundImage: 'linear-gradient(90deg, #38bdf8, #6366f1)',
                    display: 'flex',
                  },
                  children: '',
                },
              },
              {
                type: 'div',
                props: {
                  style: { display: 'flex', flexDirection: 'column', gap: '8px' },
                  children: titleNodes,
                },
              },
            ],
          },
        },
        {
          type: 'div',
          props: {
            style: {
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              width: `${CONTENT_W}px`,
              borderTop: '1px solid rgba(148,163,184,0.28)',
              paddingTop: '22px',
            },
            children: [
              textRow('toknet.info', { fontSize: '28px', fontWeight: 700, color: '#94a3b8' }),
              textRow('AI搭載ガジェットの比較・レビュー', { fontSize: '24px', color: '#64748b' }),
            ],
          },
        },
      ],
    },
  };
}

function listArticleFiles() {
  if (!fs.existsSync(ARTICLES_DIR)) return [];
  return fs
    .readdirSync(ARTICLES_DIR)
    .filter((file) => file.endsWith('.md'))
    .sort();
}

async function main() {
  const files = listArticleFiles();
  if (files.length === 0) {
    console.warn('[ogp] no articles found, skipping');
    return;
  }

  const targets = [];
  let skipped = 0;
  for (const file of files) {
    const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), 'utf8');
    const fm = parseFrontmatter(raw);
    if (!fm || fm.draft || fm.noindex || fm.isRedirect || !fm.title) {
      skipped += 1;
      continue;
    }
    targets.push({
      slug: file.slice(0, -3),
      title: fm.title,
      categoryLabel: CATEGORY_LABELS[fm.category] ?? CATEGORY_LABELS.others,
    });
  }

  if (targets.length === 0) {
    console.warn('[ogp] no indexable articles, skipping');
    return;
  }

  const [satori, resvg, fontData] = await Promise.all([
    import('satori').then((m) => m.default ?? m),
    import('@resvg/resvg-js').then((m) => m.Resvg),
    fs.promises.readFile(FONT_BOLD),
  ]);

  const fonts = [
    { name: 'BIZ UDPGothic', data: fontData, weight: 400, style: 'normal' },
    { name: 'BIZ UDPGothic', data: fontData, weight: 700, style: 'normal' },
  ];

  fs.mkdirSync(OUT_DIR, { recursive: true });

  let written = 0;
  let failed = 0;
  for (const target of targets) {
    const outPath = path.join(OUT_DIR, `${target.slug}.png`);
    try {
      const svg = await satori(buildElement(target), {
        width: WIDTH,
        height: HEIGHT,
        fonts,
      });
      const png = new resvg(svg, {
        fitTo: { mode: 'width', value: WIDTH },
        font: { loadSystemFonts: false },
      })
        .render()
        .asPng();
      const tmpPath = `${outPath}.tmp`;
      fs.writeFileSync(tmpPath, png);
      fs.renameSync(tmpPath, outPath);
      written += 1;
    } catch (error) {
      failed += 1;
      console.warn(`[ogp] failed for ${target.slug}: ${error.message}`);
    }
  }

  // Remove images for articles that are no longer indexable.
  const valid = new Set(targets.map((t) => `${t.slug}.png`));
  let pruned = 0;
  for (const file of fs.readdirSync(OUT_DIR)) {
    if (!file.endsWith('.png') || valid.has(file)) continue;
    fs.rmSync(path.join(OUT_DIR, file), { force: true });
    pruned += 1;
  }

  console.log(
    `[ogp] generated ${written}/${targets.length} images (skipped ${skipped} non-indexable, failed ${failed}, pruned ${pruned})`,
  );
  const lines = Object.entries(lineStats)
    .sort((a, b) => Number(a[0]) - Number(b[0]))
    .map(([n, c]) => `${n}行:${c}`)
    .join(' ');
  console.log(`[ogp] title layout ${lines}`);
  if (tooLong.length > 0) {
    console.warn(`[ogp] WARNING ${tooLong.length} title(s) exceeded 3 lines and were ellipsized:`);
    for (const t of tooLong.slice(0, 10)) console.warn(`   - ${t}`);
  }
}

main().catch((error) => {
  // Soft failure: pages fall back to /og-default.png.
  console.warn(`[ogp] generator disabled for this build: ${error.message}`);
  process.exitCode = 0;
});
