import { expect, test } from '@playwright/test'

test('dashboard and navigation work at the current viewport', async ({
  page,
  isMobile,
}) => {
  await page.goto('/')
  await expect(
    page.getByRole('heading', { name: 'Attendance dashboard' }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'No workspace activity yet' }),
  ).toBeVisible()
  if (isMobile) {
    await page.getByRole('button', { name: 'Open navigation' }).click()
  }
  await page
    .getByRole('navigation', { name: 'Main navigation' })
    .getByRole('link', { name: 'Captured messages' })
    .click()
  await expect(
    page.getByRole('heading', { name: 'No captured messages' }),
  ).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy()
})
