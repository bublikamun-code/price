/*
 * Скриншот реализованной главной страницы.
 *
 * Запуск (нужен поднятый web-контейнер на 127.0.0.1:3199):
 *   node design-lab/render-landing-live.mjs
 *
 * API-запросы проксируются на прод через route interception: временный
 * контейнер живёт без nginx, а origin 127.0.0.1 не входит в CORS API.
 */
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = require('../apps/web/node_modules/playwright')

const here = path.dirname(fileURLToPath(import.meta.url))
const ORIGIN = process.env.LIVE_ORIGIN || 'http://127.0.0.1:3199'
const APP_BASE = process.env.LIVE_APP_BASE || '/price'
const PROD_API = process.env.PROD_API || 'https://bublik.tail4fd7f3.ts.net/price'

function findChromium() {
  const base = path.join(process.env.HOME || '/root', '.cache', 'ms-playwright')
  const { readdirSync, existsSync } = require('node:fs')
  if (!existsSync(base)) return undefined
  const dirs = readdirSync(base).filter((d) => d.startsWith('chromium-')).sort().reverse()
  for (const dir of dirs) {
    for (const rel of ['chrome-linux64/chrome', 'chrome-linux/chrome']) {
      const bin = path.join(base, dir, rel)
      if (existsSync(bin)) return bin
    }
  }
  return undefined
}

const browser = await chromium.launch({ executablePath: findChromium() })
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })

// Проксируем публичный API на прод (иначе контейнер без nginx отдаёт 404).
await context.route('**/api/**', async (route) => {
  const url = route.request().url()
  const target = url.replace(ORIGIN, PROD_API)
  try {
    const response = await fetch(target)
    const body = Buffer.from(await response.arrayBuffer())
    await route.fulfill({
      status: response.status,
      headers: {
        'content-type': response.headers.get('content-type') || 'application/octet-stream',
        'access-control-allow-origin': '*',
      },
      body,
    })
  } catch (error) {
    await route.abort()
  }
})

const page = await context.newPage()
const errors = []
page.on('pageerror', (error) => errors.push(String(error)))
page.on('console', (message) => {
  if (message.type() === 'error') errors.push(message.text())
})

await page.goto(`${ORIGIN}${APP_BASE}/`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)

await page.screenshot({ path: path.join(here, 'landing-live-viewport.png') })
await page.screenshot({ path: path.join(here, 'landing-live-full.png'), fullPage: true })

console.log('title:', await page.title())
console.log('h1:', await page.locator('h1').first().innerText())
console.log('portfolio cards:', await page.locator('.portfolio-card').count())
console.log('cab orders:', await page.locator('.cab-order').count())
console.log('errors:', errors.slice(0, 10))

await browser.close()
