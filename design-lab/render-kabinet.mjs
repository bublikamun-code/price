/*
 * Съёмка мокапов главной страницы (design-lab).
 *
 * Запуск: node design-lab/render-kabinet.mjs
 * Кладёт рядом с мокапами PNG: viewport (первый экран) и full-page.
 * Мокапы лежат рядом и тянут стили приложения напрямую из apps/web/assets/css,
 * поэтому снимается именно текущий дизайн, а не его перерисовка.
 */
import { createRequire } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'
import path from 'node:path'
import fs from 'node:fs'

const require = createRequire(import.meta.url)
const { chromium } = require('../apps/web/node_modules/playwright')

const here = path.dirname(fileURLToPath(import.meta.url))
const shots = [
  { file: 'landing-kabinet-a.html', name: 'landing-kabinet-a' },
  { file: 'landing-kabinet-b.html', name: 'landing-kabinet-b' },
]

// Playwright в репозитории может быть новее/старее установленных браузеров —
// берём любой найденный chromium из кэша ms-playwright.
function findChromium() {
  const base = path.join(process.env.HOME || '/root', '.cache', 'ms-playwright')
  if (!fs.existsSync(base)) return undefined
  const dirs = fs
    .readdirSync(base)
    .filter((d) => d.startsWith('chromium-'))
    .sort()
  for (const dir of dirs.reverse()) {
    for (const rel of ['chrome-linux64/chrome', 'chrome-linux/chrome']) {
      const bin = path.join(base, dir, rel)
      if (fs.existsSync(bin)) return bin
    }
  }
  return undefined
}

const browser = await chromium.launch({ executablePath: findChromium() })
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  deviceScaleFactor: 1,
})

for (const shot of shots) {
  const page = await context.newPage()
  const url = pathToFileURL(path.join(here, shot.file)).href
  await page.goto(url, { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(600)

  await page.screenshot({ path: path.join(here, `${shot.name}-viewport.png`) })
  await page.screenshot({ path: path.join(here, `${shot.name}-full.png`), fullPage: true })
  console.log(`ok: ${shot.name}`)
  await page.close()
}

await browser.close()
