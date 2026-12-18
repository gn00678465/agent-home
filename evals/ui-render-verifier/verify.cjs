#!/usr/bin/env node
/**
 * P0 Playwright UI Render Verifier
 *
 * Consolidates render.cjs + render-mid.cjs into a generic P0 verifier:
 *   1. Responsive layout across 4 default breakpoints: 390, 640, 768, 1280px
 *      - Horizontal overflow detection
 *      - Generic column squeeze & abnormal short-text wrapping detection
 *   2. Functional regression
 *      - Baseline data retention
 *      - Search / filter probes (positive + negative assertions)
 *      - Empty-state resilience (zero-match query without crash or blank page)
 *      - Clear & full restoration check
 *   3. Optional color + grayscale screenshots for downstream P1 / Finish Review
 *
 * Exit codes:
 *   0 = all P0 checks passed
 *   1 = one or more P0 checks failed
 *   2 = compile, mount, or CLI configuration error
 */

const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright-core');
const esbuild = require('esbuild');
const postcss = require('postcss');
const tailwindcss = require('tailwindcss');

const DEFAULT_VIEWPORTS = [
  [390, 844],
  [640, 900],
  [768, 900],
  [1280, 800],
];

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i++) {
    const token = argv[i];
    if (token.startsWith('--')) {
      const key = token.slice(2);
      const next = argv[i + 1];
      if (!next || next.startsWith('--')) {
        args[key] = true;
      } else {
        args[key] = next;
        i++;
      }
    }
  }
  return args;
}

function parseViewports(widthsArg) {
  if (!widthsArg) return DEFAULT_VIEWPORTS;
  return String(widthsArg)
    .split(',')
    .map((s) => Number(s.trim()))
    .filter((w) => Number.isFinite(w) && w > 0)
    .map((w) => [w, w <= 480 ? 844 : w >= 1200 ? 800 : 900]);
}

function resolveChromiumPath(explicitPath) {
  if (explicitPath) return explicitPath;
  if (process.env.CHROMIUM_PATH) return process.env.CHROMIUM_PATH;
  const candidates = [
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/usr/bin/google-chrome',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ];
  return candidates.find((p) => fs.existsSync(p)) || undefined;
}

function loadCaseConfig(args) {
  const builtinPath = path.join(__dirname, 'cases.json');
  let config = {};

  if (args.case) {
    const builtins = JSON.parse(fs.readFileSync(builtinPath, 'utf8'));
    if (!builtins[args.case]) {
      throw new Error(`Unknown --case "${args.case}". Available: ${Object.keys(builtins).join(', ')}`);
    }
    config = { ...builtins[args.case] };
  }

  if (args.config) {
    const custom = JSON.parse(fs.readFileSync(path.resolve(args.config), 'utf8'));
    config = { ...config, ...custom };
  }

  if (args.entry) {
    config.entry = args.entry;
  }

  if (!config.entry) {
    throw new Error('Missing --entry <relativePath> or --case <name> or --config <json>');
  }

  return {
    entry: config.entry,
    initialMustContain: config.initialMustContain || [],
    searchProbes: config.searchProbes || [],
    filterProbes: config.filterProbes || [],
    emptyQuery: config.emptyQuery || '__NO_MATCH_9999__',
    emptyMustExclude: config.emptyMustExclude || config.initialMustContain || [],
  };
}

async function bundleProject(projectRoot, entryRel) {
  const normalizedEntry = './' + entryRel.replace(/^\.\//, '').replace(/\\/g, '/');
  const js = await esbuild.build({
    stdin: {
      contents: `import React from 'react'; import { createRoot } from 'react-dom/client'; import App from '${normalizedEntry}'; createRoot(document.getElementById('root')).render(React.createElement(App));`,
      resolveDir: projectRoot,
      loader: 'tsx',
    },
    bundle: true,
    nodePaths: [path.join(__dirname, 'node_modules')],
    outfile: 'bundle.js',
    write: false,
    jsx: 'automatic',
    logLevel: 'silent',
  });

  const cssResult = await postcss([
    tailwindcss({ content: [path.join(projectRoot, 'src/**/*.{tsx,ts,jsx,js,css}')] }),
  ]).process('@tailwind base;@tailwind components;@tailwind utilities;', { from: undefined });

  return { jsFiles: js.outputFiles, css: cssResult.css };
}

/**
 * In-page generic column squeeze & abnormal short-text wrapping detector.
 * Catches intermediate-width layout collapse (e.g., 640px table column squeezed to 1 char/line)
 * even when document.documentElement.scrollWidth <= viewportWidth.
 */
function detectLayoutIssues(viewportWidth) {
  const scrollWidth = document.documentElement.scrollWidth;
  const horizontalOverflow = scrollWidth > viewportWidth;
  const squeezes = [];

  const isVisible = (el) => {
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const countVisualLines = (textNode) => {
    const range = document.createRange();
    range.selectNodeContents(textNode);
    const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0.5 && r.height > 0.5);
    if (rects.length <= 1) return rects.length;
    const tops = [];
    for (const r of rects) {
      if (!tops.some((t) => Math.abs(t - r.top) <= 3)) {
        tops.push(r.top);
      }
    }
    return tops.length;
  };

  const selector = 'th, td, button, [role="columnheader"], [role="cell"], a, label, span';
  const seen = new Set();

  for (const el of document.querySelectorAll(selector)) {
    if (!isVisible(el)) continue;
    const tag = el.tagName.toLowerCase();
    const style = window.getComputedStyle(el);
    const fontSize = parseFloat(style.fontSize) || 14;

    // Check direct text nodes to avoid double-counting parent containers
    for (const node of el.childNodes) {
      if (node.nodeType !== Node.TEXT_NODE) continue;
      const text = node.data.replace(/\s+/g, ' ').trim();
      if (text.length < 2 || text.length > 16) continue;

      const lineCount = countVisualLines(node);
      if (lineCount <= 1) continue;

      const inTableCell = Boolean(el.closest('td, th, [role="cell"], [role="columnheader"]'));
      const isHeaderOrButton = tag === 'th' || tag === 'button' || el.getAttribute('role') === 'columnheader';
      const cellEl = el.closest('td, th, [role="cell"], [role="columnheader"]') || el;
      const cellWidth = cellEl.getBoundingClientRect().width;
      const cjkCount = (text.match(/[\u4e00-\u9fff]/g) || []).length;
      const isShortLabel = text.length <= 10 || (cjkCount >= 2 && text.length <= 12);

      let reason = null;
      if (isShortLabel && lineCount >= 3) {
        reason = `short_text_wrapped_${lineCount}_lines`;
      } else if (isHeaderOrButton && text.length <= 8 && lineCount >= 2) {
        reason = `${tag}_wrapped_${lineCount}_lines`;
      } else if (inTableCell && text.length >= 3 && cellWidth < fontSize * 2.5) {
        reason = `narrow_cell_${Math.round(cellWidth)}px`;
      }

      if (reason) {
        const key = `${tag}:${text}:${Math.round(cellWidth)}:${lineCount}`;
        if (!seen.has(key)) {
          seen.add(key);
          squeezes.push({
            tag,
            text,
            lineCount,
            cellWidth: Math.round(cellWidth),
            fontSize: Math.round(fontSize),
            reason,
          });
        }
      }
    }
  }

  return {
    viewportWidth,
    scrollWidth,
    horizontalOverflow,
    squeezes,
  };
}

async function runFunctionalChecks(page, config) {
  const checks = {
    initialRetention: { passed: true, missing: [] },
    searchProbes: [],
    filterProbes: [],
    emptyState: null,
    clearRestore: null,
  };

  const getBodyText = () => page.locator('body').innerText();
  const getRowCount = () =>
    page.evaluate(() => {
      const trs = document.querySelectorAll('tbody tr');
      if (trs.length > 0) return trs.length;
      return document.querySelectorAll('[role="row"]').length;
    });

  const initialText = await getBodyText();
  const initialRowCount = await getRowCount();

  for (const token of config.initialMustContain) {
    if (!initialText.includes(token)) {
      checks.initialRetention.passed = false;
      checks.initialRetention.missing.push(token);
    }
  }

  const searchInput = page
    .locator('input[type="search"]:visible, input[type="text"]:visible, input:not([type]):visible')
    .first();
  const hasSearchInput = (await searchInput.count()) > 0;

  if (config.searchProbes.length > 0) {
    if (!hasSearchInput) {
      checks.searchProbes.push({
        query: '*',
        passed: false,
        error: 'No visible search/text input found',
      });
    } else {
      for (const probe of config.searchProbes) {
        await searchInput.fill(probe.query);
        await page.waitForTimeout(250);
        const text = await getBodyText();
        const missing = (probe.mustContain || []).filter((t) => !text.includes(t));
        const leaked = (probe.mustExclude || []).filter((t) => text.includes(t));
        checks.searchProbes.push({
          query: probe.query,
          passed: missing.length === 0 && leaked.length === 0,
          missing,
          leaked,
        });
      }

      // Empty-state probe
      await searchInput.fill(config.emptyQuery);
      await page.waitForTimeout(250);
      const emptyText = await getBodyText();
      const leakedInEmpty = (config.emptyMustExclude || []).filter((t) => emptyText.includes(t));
      const notBlank = emptyText.trim().length > 0;
      const hasEmptyHint = /無|找不到|沒有|empty|no\s+(results?|data|records?|matches?)/i.test(emptyText);
      checks.emptyState = {
        query: config.emptyQuery,
        passed: notBlank && leakedInEmpty.length === 0,
        notBlank,
        hasEmptyHint,
        leaked: leakedInEmpty,
      };

      // Clear & restore probe: match visible clear/reset button by bounded text, aria-label, or title (avoiding false matches like "重設密碼")
      const clearPattern =
        /^(清除|清除搜尋|清除篩選|清除條件|重設篩選|重設條件|重置|清空|clear(\s+(search|filter|filters|all|input))?|reset(\s+(filter|filters|all))?)$/i;
      const buttons = page.locator('button:visible');
      const btnCount = await buttons.count();
      let clearMethod = 'input.fill';
      let clickedClearBtn = false;

      for (let i = 0; i < btnCount; i++) {
        const btn = buttons.nth(i);
        const meta = await btn.evaluate((el) => ({
          text: (el.innerText || '').trim(),
          aria: (el.getAttribute('aria-label') || '').trim(),
          title: (el.getAttribute('title') || '').trim(),
        }));
        if (clearPattern.test(meta.text)) {
          await btn.click();
          clearMethod = 'button:text';
          clickedClearBtn = true;
          break;
        }
        if (clearPattern.test(meta.aria)) {
          await btn.click();
          clearMethod = 'button:aria-label';
          clickedClearBtn = true;
          break;
        }
        if (clearPattern.test(meta.title)) {
          await btn.click();
          clearMethod = 'button:title';
          clickedClearBtn = true;
          break;
        }
      }

      if (!clickedClearBtn || (await searchInput.inputValue()) !== '') {
        await searchInput.fill('');
        if (!clickedClearBtn) clearMethod = 'input.fill';
      }
      await page.waitForTimeout(250);
      const restoredText = await getBodyText();
      const restoredRowCount = await getRowCount();
      const missingAfterClear = config.initialMustContain.filter((t) => !restoredText.includes(t));
      const rowCountMatches = initialRowCount === 0 || restoredRowCount === initialRowCount;
      checks.clearRestore = {
        passed: missingAfterClear.length === 0 && rowCountMatches,
        clearMethod,
        missing: missingAfterClear,
        initialRowCount,
        restoredRowCount,
      };
    }
  }

  for (const fp of config.filterProbes) {
    try {
      const target = page.locator(fp.selector).first();
      if (fp.action === 'select') {
        await target.selectOption(fp.value);
      } else {
        await target.click();
      }
      await page.waitForTimeout(250);
      const text = await getBodyText();
      const missing = (fp.mustContain || []).filter((t) => !text.includes(t));
      const leaked = (fp.mustExclude || []).filter((t) => text.includes(t));
      checks.filterProbes.push({
        selector: fp.selector,
        passed: missing.length === 0 && leaked.length === 0,
        missing,
        leaked,
      });
    } catch (e) {
      checks.filterProbes.push({
        selector: fp.selector,
        passed: false,
        error: e.message.slice(0, 200),
      });
    }
  }

  return checks;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.help || !args.project) {
    console.log(
      'Usage: node verify.cjs --project <dir> (--case <audit|table> | --entry <relPath>) [--config <json>] [--widths 390,640,768,1280] [--shots <prefix>] [--out <report.json>] [--chromium <path>]'
    );
    process.exit(args.help ? 0 : 2);
  }

  const projectRoot = path.resolve(args.project);
  const config = loadCaseConfig(args);
  const viewports = parseViewports(args.widths);
  const executablePath = resolveChromiumPath(args.chromium);

  let bundle;
  try {
    bundle = await bundleProject(projectRoot, config.entry);
  } catch (err) {
    console.error(`[COMPILE ERROR] ${err.message}`);
    process.exit(2);
  }

  const browser = await chromium.launch({
    executablePath,
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
  });

  const report = {
    project: projectRoot,
    entry: config.entry,
    viewports: {},
    failures: [],
    passed: true,
  };

  try {
    for (const [width, height] of viewports) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.setDefaultTimeout(5000);

      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e)));
      page.on('console', (m) => {
        if (m.type() === 'error') errors.push(m.text());
      });

      await page.route('**/*', (r) => r.abort());
      await page.setContent('<!DOCTYPE html><html lang="zh-TW"><body><main id="root"></main></body></html>');
      await page.addStyleTag({ content: bundle.css });
      for (const f of bundle.jsFiles) {
        if (f.path.endsWith('.css')) await page.addStyleTag({ content: f.text });
      }
      for (const f of bundle.jsFiles) {
        if (f.path.endsWith('.js')) await page.addScriptTag({ content: f.text });
      }

      try {
        await page.waitForSelector('#root > *', { timeout: 5000 });
      } catch {
        throw new Error(`Mount failure at ${width}px: ${errors.join(' | ') || 'empty #root'}`);
      }
      await page.waitForTimeout(500);

      if (args.shots) {
        const shotsDir = path.dirname(path.resolve(args.shots));
        fs.mkdirSync(shotsDir, { recursive: true });
        await page.screenshot({ path: `${args.shots}-${width}.png`, fullPage: true });
        await page.evaluate(() => {
          document.documentElement.style.filter = 'grayscale(1)';
        });
        await page.screenshot({ path: `${args.shots}-${width}-gray.png`, fullPage: true });
        await page.evaluate(() => {
          document.documentElement.style.filter = '';
        });
      }

      const layout = await page.evaluate(detectLayoutIssues, width);
      const functional = await runFunctionalChecks(page, config);

      const vpFailures = [];
      if (errors.length > 0) vpFailures.push(`runtime_errors(${errors.length})`);
      if (layout.horizontalOverflow) vpFailures.push(`horizontal_overflow(${layout.scrollWidth}>${width})`);
      if (layout.squeezes.length > 0) {
        for (const sq of layout.squeezes) {
          vpFailures.push(`squeeze(${sq.tag}:"${sq.text}" ${sq.reason})`);
        }
      }
      if (!functional.initialRetention.passed) {
        vpFailures.push(`initial_missing(${functional.initialRetention.missing.join(',')})`);
      }
      for (const sp of functional.searchProbes) {
        if (!sp.passed) vpFailures.push(`search_failed("${sp.query}")`);
      }
      for (const fp of functional.filterProbes) {
        if (!fp.passed) vpFailures.push(`filter_failed("${fp.selector}")`);
      }
      if (functional.emptyState && !functional.emptyState.passed) {
        vpFailures.push(`empty_state_failed`);
      }
      if (functional.clearRestore && !functional.clearRestore.passed) {
        vpFailures.push(`clear_restore_failed`);
      }

      report.viewports[width] = {
        errors,
        layout,
        functional,
        passed: vpFailures.length === 0,
        failures: vpFailures,
      };

      if (vpFailures.length > 0) {
        report.passed = false;
        report.failures.push({ width, failures: vpFailures });
      }

      await page.close();
    }
  } catch (err) {
    console.error(`[RUNTIME ERROR] ${err.message}`);
    process.exitCode = 2;
    return;
  } finally {
    await browser.close();
  }

  if (args.out) {
    fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true });
    fs.writeFileSync(args.out, JSON.stringify(report, null, 2));
  }

  // Concise stdout summary
  for (const [w, vp] of Object.entries(report.viewports)) {
    const status = vp.passed ? 'PASS' : 'FAIL';
    const detail = vp.passed ? 'ok' : vp.failures.join('; ');
    console.log(`[${status}] ${w}px — ${detail}`);
  }

  if (!report.passed) {
    process.exitCode = 1;
  }
}

main();
