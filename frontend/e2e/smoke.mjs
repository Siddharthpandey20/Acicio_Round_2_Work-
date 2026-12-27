/**
 * One walk through the running app: the landing page, a demo chat to a booked re-attempt, the desk and one shipment.
 *
 *   BASE=http://localhost:8000 OPS_PASSCODE=… node frontend/e2e/smoke.mjs
 *
 * Needs the package `playwright` with its Chromium, from a global install or NODE_PATH. Exits with 1 on any failure.
 */
import { createRequire } from 'node:module'

const { chromium } = createRequire(import.meta.url)('playwright')
const base = (process.env.BASE ?? 'http://localhost:8000').replace(/\/$/, '')
const passcode = process.env.OPS_PASSCODE
if (!passcode) { console.error('Set OPS_PASSCODE'); process.exit(1) }
setTimeout(() => { console.error('FAIL took longer than 55 s'); process.exit(1) }, 55_000).unref()

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.setDefaultTimeout(15_000)
const errors = []
let signedIn = false
page.on('pageerror', (e) => errors.push(e.message))
page.on('console', (m) => {
  // Before the sign-in the desk asks who is there, and the browser logs the answer 401.
  if (m.type() === 'error' && !(!signedIn && m.text().includes('401'))) errors.push(m.text())
})
const step = async (name, run) => {
  try { await run() } catch (e) { throw new Error(`${name}: ${e.message.split('\n')[0]}`) }
  console.log(`ok   ${name}`)
}

try {
  await step('the landing page loads', async () => {
    await page.goto(base)
    await page.getByRole('heading', { level: 1 }).waitFor()
  })
  await step('a demo chat books a re-attempt', async () => {
    await page.goto(`${base}/demo`)
    await page.getByLabel('Your language').selectOption('en')
    await page.getByRole('button', { name: 'Start the chat' }).click()
    const box = page.getByRole('textbox', { name: 'Type a message' })
    const say = async (text) => { await box.fill(text); await box.press('Enter') }
    // The courier does not run on Sundays, so on a Saturday the customer asks for Monday.
    const tomorrow = new Date(Date.now() + 86_400_000).toLocaleDateString('en-GB', { timeZone: 'Asia/Kolkata', weekday: 'long' })
    await say(tomorrow === 'Sunday' ? 'Monday evening' : 'tomorrow evening')
    await page.getByRole('button', { name: 'Yes, correct' }).waitFor()
    await say('yes')
    await page.getByRole('tab', { name: /TMS receipts/ }).click()
    await page.getByText('Accepted by TMS').waitFor()
    await page.getByRole('heading', { name: /evening/ }).waitFor()
  })
  await step('the desk opens with the passcode', async () => {
    await page.goto(`${base}/queue?view=all&scope=all`)
    await page.locator('input[type=password]').fill(passcode)
    await page.getByRole('textbox', { name: /name/i }).fill('Smoke test')
    await page.locator('form button[type=submit]').click()
    await page.getByRole('heading', { name: 'Queue' }).waitFor()
    signedIn = true
  })
  await step('the queue lists shipments and one opens', async () => {
    const row = page.locator('tbody tr').first()
    await row.click()
    await page.getByRole('link', { name: 'Open workspace' }).click()
    await page.getByRole('log', { name: 'Messages' }).waitFor()
    await page.getByRole('list', { name: 'Progress' }).waitFor()
  })
  if (errors.length) throw new Error(`console errors:\n${errors.join('\n')}`)
  console.log('ok   no console errors')
} catch (e) {
  console.error(`FAIL ${e.message}`)
  process.exitCode = 1
} finally {
  await browser.close()
}
